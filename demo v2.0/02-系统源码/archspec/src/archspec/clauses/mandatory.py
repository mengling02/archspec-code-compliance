"""从规范公告页解析强制性条文信息。

为什么不用字体识别
------------------
图片里的方案是「读 PDF 字体的 bold 标记来识别强条」。实测这批 PDF 不可行：

  GB 50352  主字体 HiddenHorzOCR(3436 段)，bold 标记 4375 个全部是 normal
  GB 55019  主字体 STSong-Light(1689 段)，全部 normal
  GB 55037  主字体 HiddenHorzOCR(1991 段)，全部 normal

这批 PDF 由 OCR 转制，排版信息（黑体）在图形层，文本层统一字体，
`span["font"]` 与 `flags` 拿不到任何信号。改用公告文本 —— 它反而是
最权威的来源：住建部发布的公告本身就写明哪些条文强制。

三类公告表述
------------
实测三种，都能从公告页文本里解析：

  1. 全文强制（GB 55019 / 55031 / 55037）
       「本规范为强制性工程建设规范，全部条文必须严格执行。」

  2. 指定条号（GB 50352）
       「其中，第4.3.1、6.7.4、6.8.6、6.8.9条为强制性条文，必须严格执行。」

  3. 废止其他标准的强条（GB 55037 / 55031 公告里另有此段）
       「同时废止下列工程建设标准相关强制性条文：
         一、《建筑设计防火规范》GB50016 第3.2.2、3.2.3…条」

必须区分第 2 类与第 3 类：前者是「本书的强条」，后者是「别人被废掉的条」。
两者的文本里都有「条号 + 条」，靠位置与引导词区分（见 parse_mandatory）。
把废止清单误当成本书强条，会让系统标错几百条 —— 这是本模块最需要防的错误。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# 条号：2.1.1 形式，可带空格（OCR 常见）
_CLAUSE_NO = r"\d{1,2}(?:\s*\.\s*\d{1,3}){1,2}[A-Z]?"
_CLAUSE_LIST = re.compile(rf"((?:{_CLAUSE_NO}\s*[、，,]?\s*)+)条?")

# 全文强制的表述
_FULL_MARKERS = (
    "全部条文必须严格执行",
    "全部条文强制执行",
    "本规范为强制性工程建设规范",
)

# 「其中，第 X 条为强制性条文」—— 指定条号
_SPECIFIC = re.compile(
    r"其中[，,]?\s*第?\s*(" + _CLAUSE_LIST.pattern + r")\s*为强制性条文"
)

# 「同时废止…」之后是别人的清单，遇到就停
_ABOLISH_MARKERS = ("同时废止", "废止下列", "废止的现行")

# 前 10 页内找公告
MAX_SCAN_PAGES = 10


@dataclass
class MandatoryInfo:
    """一份规范的强制性条文信息。"""

    kind: str = "none"      # full / listed / none
    clause_nos: list[str] = field(default_factory=list)
    source_page: int = 0    # 在第几页找到公告（0=未找到）
    reason: str = ""        # 判定依据，写入数据库供核查

    @property
    def is_full(self) -> bool:
        return self.kind == "full"

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "clause_nos": list(self.clause_nos),
            "source_page": self.source_page,
            "reason": self.reason,
        }


def _normalize_no(raw: str) -> str:
    """`4 . 3 . 1` -> `4.3.1`"""
    return re.sub(r"\s*\.\s*", ".", raw.strip())


def _extract_nos(blob: str) -> list[str]:
    """从一段文本里抽出全部条号。"""
    nos = re.findall(_CLAUSE_NO, blob)
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for n in nos:
        k = _normalize_no(n)
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def parse_mandatory(announcement_text: str) -> MandatoryInfo:
    """从公告文本解析强制性条文信息。

    参数
        announcement_text: 公告页文本（建议先去空白后传入）

    返回
        MandatoryInfo，kind 为 full / listed / none 之一。
    """
    if not announcement_text:
        return MandatoryInfo(kind="none", reason="公告页无文本")

    flat = re.sub(r"\s+", "", announcement_text)

    # ---- 优先级 1：指定条号（最精确）
    #
    # 必须先于「全文强制」判断：「其中，第 X 条为强制性条文」这种表述
    # 也可能出现在全文强制规范的公告里（历史上少数规范这么写过），
    # 此时具体条号比「全文」更可信。
    m = _SPECIFIC.search(flat)
    if m:
        nos = _extract_nos(m.group(1))
        if nos:
            return MandatoryInfo(
                kind="listed",
                clause_nos=nos,
                reason=f"公告：「其中，第 {'、'.join(nos)} 条为强制性条文」",
            )

    # ---- 优先级 2：全文强制
    #
    # 注意：必须排除「废止其他标准强条」那一段的干扰。
    # GB 55037 的公告里同时有「本规范全部条文必须严格执行」和
    # 「同时废止…GB50016 第3.2.2…条」。这里只看「全文强制」标记，
    # 不提取任何条号，所以不会被废止清单污染。
    for marker in _FULL_MARKERS:
        if marker in flat:
            return MandatoryInfo(
                kind="full",
                reason=f"公告：「{marker}」",
            )

    # ---- 优先级 3：无强条信息
    return MandatoryInfo(kind="none", reason="公告中未识别到强制性条文表述")


def parse_pdf(pdf_path: str) -> MandatoryInfo:
    """扫描 PDF 前若干页，解析强制性条文信息。

    只扫前 10 页：公告页固定在前置页，正文里不会再有「公告」二字。
    扫全本既慢又可能误抓正文中引用的其他规范公告。
    """
    import pymupdf

    with pymupdf.open(str(pdf_path)) as doc:
        for pi in range(min(MAX_SCAN_PAGES, doc.page_count)):
            text = doc[pi].get_text("text")
            # 只处理像公告页的：含「公告」且含规范编号或「强制性」
            flat = re.sub(r"\s+", "", text)
            if "公告" not in flat:
                continue
            if "强制性" not in flat and "必须严格执行" not in flat:
                continue
            info = parse_mandatory(text)
            if info.kind != "none":
                info.source_page = pi + 1
                return info
    return MandatoryInfo(kind="none", reason="前 10 页未找到含强条表述的公告")
