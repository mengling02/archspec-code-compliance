"""条文引用识别：把条文里的「第 X.X.X 条」「表 X.X.X」「《XX》GB XXXX」识别出来。

为什么要做这个
--------------
真实规范的条文大量互相引用，例如：

    建筑中主要功能房间的采光计算应符合现行国家标准
    《建筑采光设计标准》GB 50033 的规定。

    ……呼叫控制按钮的高度应符合本规范第 2.6.1 条的有关规定。

设计人读到这些必须再翻一次书。纸质规范要来回翻页，做到第三四次就烦了。
把引用做成可点击的链接，「顺藤摸瓜」看完整条链路，是查规范最实在的省力。

本模块只做识别，不做跳转 —— 跳转由前端处理（知道引用指向哪里即可）。

三类引用
--------
1. 内部引用：「本规范第 2.6.1 条」「第 3.2.1 条」-> 指向同一本规范的另一条
2. 外部规范：「《建筑采光设计标准》GB 50033」-> 指向库里另一本书（可能未入库）
3. 引用图表：「表 3.2.1」「附录 A」-> 指向表格/附录（本系统暂不切表格，只标记）

识别不等于能跳
--------------
内部引用能否跳转，取决于目标条文是否在库里（有的规范节选未含全部条文）；
外部规范能否跳转，取决于该书是否已入库。两者都做「能跳就跳、不能跳给提示」，
而不是假装能跳、点了没反应。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---- 内部条号引用
# 覆盖：「本规范第 2.6.1 条」「应符合第 3.2.1 条」「按 2.6.1 条」
_INTERNAL = re.compile(
    r"(?:本规范)?\s*第\s*(\d{1,2}\s*\.\s*\d{1,3}\s*\.\s*\d{1,3})\s*条"
)
# 不带「第」「条」的裸条号，仅在明确语境（符合/按/见）后识别，避免误伤数据
_BARE = re.compile(
    r"(?:符合|按|见|依据|参见)\s*(\d{1,2}\s*\.\s*\d{1,3}\s*\.\s*\d{1,3})\s*条"
)

# ---- 表与附录
_TABLE = re.compile(r"表\s*(\d{1,2}\s*\.\s*\d{1,3}(?:\s*\.\s*\d{1,3})?)")
_APPENDIX = re.compile(r"附录\s*([A-Z])")

# ---- 外部规范：《名称》GB 50033 / GB/T 50002
#
# 容错说明
# --------
# OCR 转制版 PDF 里《》经常被识别错：
#     《建筑采光设计标准)) GB 50033     <- 》变成 ))
#     《民用建筑设计统一标准}GB 50352    <- 》变成 }
# 实测 GB 50352 第 7.1.1 条就是这种情况。若只认标准书名号，
# 这条最重要的交叉引用会漏掉。
# 因此右书名号接受 》 ) } 以及连续右括号。
# ---- 外部规范：《名称》GB 50033 / GB/T 50002
#
# 容错说明
# --------
# OCR 转制版 PDF 有三类识别噪声，实测都遇到过：
#   1. 右书名号识别错：《建筑采光设计标准)) GB 50033   （》变 )）
#   2. 编号带括号：    《建筑设计防火规范》（GB 50016）
#   3. 数字之间插空格： 《建筑设计防火规范)) GB500 1 6   （50016 被拆开）
# 第 3 类最隐蔽：只抓到 GB500，年份与后两位丢失，
# 结果引用指向一个不存在的编号，永远显示「未入库」。
# 因此编号内部允许空白，抽取后再统一去掉。
_EXTERNAL = re.compile(
    r"《([^》]{3,40}?)\s*[》\)）}]{1,3}\s*"
    r"[（(]?\s*"
    r"((?:GB|JGJ|CJJ)\s*/?\s*T?\s*(?:\d\s*){2,6}(?:[-—]\s*(?:\d\s*){2,4})?)"
    r"\s*[）)]?"
)


@dataclass
class Reference:
    """一处引用。"""

    kind: str          # internal / external / table / appendix
    raw: str           # 原文片段（用于前端高亮）
    target: str        # 归一化目标：条号 / 规范编号 / 表号 / 附录字母
    label: str         # 展示文本
    start: int = 0     # 在原文中的起止位置
    end: int = 0


@dataclass
class ReferenceSet:
    """一条条文里的全部引用，按位置排序。"""

    refs: list[Reference] = field(default_factory=list)

    def by_kind(self, kind: str) -> list[Reference]:
        return [r for r in self.refs if r.kind == kind]

    @property
    def internal(self) -> list[Reference]:
        return self.by_kind("internal")

    @property
    def external(self) -> list[Reference]:
        return self.by_kind("external")

    def is_empty(self) -> bool:
        return not self.refs

    def to_dict(self) -> dict:
        return {
            "count": len(self.refs),
            "internal": [
                {"target": r.target, "raw": r.raw, "start": r.start, "end": r.end}
                for r in self.internal
            ],
            "external": [
                {"target": r.target, "label": r.label, "raw": r.raw,
                 "start": r.start, "end": r.end}
                for r in self.external
            ],
            "tables": [
                {"target": r.target, "raw": r.raw}
                for r in self.by_kind("table")
            ],
            "appendix": [
                {"target": r.target, "raw": r.raw}
                for r in self.by_kind("appendix")
            ],
        }


def _norm_no(raw: str) -> str:
    """「2 . 6 . 1」-> 「2.6.1」"""
    return re.sub(r"\s*\.\s*", ".", raw.strip())


def _norm_code(raw: str) -> str:
    """规范编号归一。

        "GB/ T 50002" -> "GB/T 50002"
        "GB500 1 6"   -> "GB50016"      （OCR 在数字间插了空格）
        "GB 50016-2014" -> "GB 50016-2014"
    """
    s = raw.strip().upper()
    # 前缀与数字之间保留一个空格（GB 50016 而非 GB50016，便于阅读）
    m = re.match(r"^((?:GB|JGJ|CJJ)\s*/?\s*T?)\s*(.*)$", s)
    if m:
        prefix = re.sub(r"\s+", "", m.group(1))       # GB / GB/T / JGJT 等
        rest = m.group(2)
        # 去掉数字之间所有空格
        rest = re.sub(r"\s+", "", rest)
        # 年份连接符统一
        rest = re.sub(r"^(\d+)[-—](\d+)$", r"\1-\2", rest)
        return f"{prefix} {rest}".strip() if rest else prefix
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s*[-—]\s*", "-", s)
    return re.sub(r"\s+", " ", s).strip()


def extract(text: str) -> ReferenceSet:
    """从条文正文里提取全部引用。

    去重规则：同一位置只保留一个引用；跳转优先级 internal > external > table。
    """
    if not text:
        return ReferenceSet()

    refs: list[Reference] = []
    taken: list[tuple[int, int]] = []

    def overlaps(s: int, e: int) -> bool:
        return any(not (e <= ts or s >= te) for ts, te in taken)

    # 1. 内部条号（「第 X.X.X 条」形式，含「本规范」前缀）
    for m in _INTERNAL.finditer(text):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        no = _norm_no(m.group(1))
        refs.append(Reference(
            kind="internal", raw=m.group(0), target=no,
            label=f"第 {no} 条", start=s, end=e,
        ))
        taken.append((s, e))

    # 2. 裸条号（符合/按/见 之后的）
    for m in _BARE.finditer(text):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        no = _norm_no(m.group(1))
        refs.append(Reference(
            kind="internal", raw=m.group(0), target=no,
            label=f"第 {no} 条", start=s, end=e,
        ))
        taken.append((s, e))

    # 3. 外部规范
    for m in _EXTERNAL.finditer(text):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        name = m.group(1).strip()
        # 清洗 OCR 噪声：右括号残留、首尾标点
        name = re.sub(r"[》\)）}]+$", "", name).strip()
        name = re.sub(r"^[《\(（{]+", "", name).strip()
        code = _norm_code(m.group(2))
        refs.append(Reference(
            kind="external", raw=m.group(0), target=code,
            label=f"《{name}》{code}", start=s, end=e,
        ))
        taken.append((s, e))

    # 4. 表
    for m in _TABLE.finditer(text):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        no = _norm_no(m.group(1))
        refs.append(Reference(
            kind="table", raw=m.group(0), target=no,
            label=f"表 {no}", start=s, end=e,
        ))
        taken.append((s, e))

    # 5. 附录
    for m in _APPENDIX.finditer(text):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        refs.append(Reference(
            kind="appendix", raw=m.group(0), target=m.group(1),
            label=f"附录 {m.group(1)}", start=s, end=e,
        ))
        taken.append((s, e))

    refs.sort(key=lambda r: r.start)
    return ReferenceSet(refs=refs)


def self_reference(text: str, own_no: str) -> bool:
    """判断条文是否引用了自己（少数条文会写「应符合本条」）。

    避免界面上出现「第 2.6.1 条 -> 第 2.6.1 条」自己指自己。
    """
    if not text or not own_no:
        return False
    for r in extract(text).internal:
        if r.target == _norm_no(own_no):
            return True
    return False
