"""条文切块：把规范 PDF 的文本流还原为「条」级单元。

为什么不能按固定字数切
----------------------
按字数切块会把一条规范从中间截断，检索时命中半句、答案丢失前提。
例如「第 5.5.2 条 疏散楼梯净宽不应小于 1.10m」若被切成
「疏散楼梯净宽不应小于」+「1.10m」，检索"楼梯净宽"时拿到的条文
是不完整的，据此给出的结论也不可信。

五步流程
--------
① 版面解析   —— 按行切分，识别行角色（条号行 / 正文行 / 表格行 / 附注行）
② 结构切分   —— 以「第 X.X.X 条」为边界，把后续行归入所属条
③ 续文归属   —— 「本条另有规定」「除应符合…外」类续文挂回本条
④ 表格还原   —— 表格行按单元格坐标保留行列关系
⑤ 页码回填   —— 记录每条在原 PDF 中的页码

两类典型错误的处理
------------------
编号变体（"第5.5.2条"/"第 5.5.2 条"/"5.5.2"）用归一化匹配；
匹配失败的降级为段落切分并标记 needs_review；
无编号的图示说明与附注单独识别为附属文本，不混入条文正文，
但随条文一并返回，避免答案断章取义。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from archspec.search.tokenizer import normalize_clause_no

# 「第 5.5.2 条」出现在行首。
#
# 关键约束：条号必须是「数字.数字」形式且首段不含前导 0，
# 且其后必须跟空白或结尾，或后接「条」字。
#
# 之所以要这么严，是因为 PDF 折行会把续行开头的数字甩到行首：
#     2.1.3 无障碍坡道两侧应设置扶手，扶手高度宜为
#     0.85m。
# 若规则宽松，「0.85m。」就会被当成新条号 0.85，凭空多出一条假条文，
# 并且它的正文只剩「m。」——检索与溯源都会被打乱。
# 追加「首段不能是 0 开头的小数」与「条号后必须是非汉字或空格」两条约束后，
# 「0.85m」不再匹配，而「第5.5.2条」「5.5.2 疏散楼梯」仍正常匹配。
_CLAUSE_HEAD = re.compile(
    r"^[ \t\u3000]*"
    r"(第[ \t]*)?"
    r"([1-9][0-9]*(?:\s*[.．]\s*[0-9]+)+)"
    r"(\s*条\b|\s*条)?"
    r"(?=[ \t\u3000]|$|[\u4e00-\u9fff]|第)"
)

# 章节标题行，如「5 安全疏散」「5.5 楼梯」——不构成条文，用于归属提示
_HEADING = re.compile(r"^\s*[０-９0-9]+(?:\s*[.．]\s*[０-９0-9]+){0,2}\s+\S{2,20}$")

# 续文标志：出现这些开头时，即便没有新条号也应归入上一条正文
_CONTINUATION_HINTS = (
    "本条另有规定", "除应符合", "除应满足", "本条规定的", "上述规定",
)

# 附注/图示说明：归入 annex，随条文返回但不混入正文
# 之所以把「注：」「说明：」放这里而不是续文，是因为它们是对条文的
# 补充解释或例外，混入正文会让检索命中的「条文原文」包含非条文内容，
# 核对原文时无法区分哪句是规范正文、哪句是编者附注。
#
# 口径说明：annex 在两条入库路径里内容不同但语义一致 ——
#   · chunker（规整文本）存「注/图/表」附注
#   · import_real_standards（真实 PDF）存「条文说明」
# 两者都是「不混入正文、随条文返回供人工核对」的补充材料，共用一列。
# 真实版式上做附注分离尚未实现，属于已知边界，见设计文档。
_ANNEX_HINTS = (
    "注：", "注:", "说明：", "说明:",
    "图 ", "图：", "表 ", "表：", "图示", "示意图",
)


@dataclass
class Clause:
    """切块产出的一条条文。"""

    clause_no: str                  # 归一化条号，如 "5.5.2"
    text: str                       # 条文正文（含续文）
    page: int                       # 在原 PDF 中的页码（1 起）
    document_id: str = ""
    title: str = ""                 # 最近的章节标题，便于展示
    annex: list[str] = field(default_factory=list)   # 附属文本（注/图/表）
    needs_review: bool = False      # 编号无法识别而降级切分
    review_reason: str = ""
    # 是否强制性条文（来自公告解析，见 clauses/mandatory.py）
    is_mandatory: bool = False
    # 正文只写「按附表 X 执行」，数值在表格里。
    # 含义已从「系统读不到表格」变为「表格已还原，见 table_data」。
    needs_table: bool = False
    annex_refs: str = ""
    # 附表内容的结构化还原结果，由 clauses/tables.py 填充
    table_data: list[dict] = field(default_factory=list)

    @property
    def searchable_text(self) -> str:
        """参与检索的文本：正文 + 章节标题。

        标题一并纳入是因为用户常按章节语义检索
        （如"楼梯"），而条文正文里未必出现该词。
        """
        parts = [self.title] if self.title else []
        parts.append(self.text)
        # 附表内容也参与检索。
        # 用户问「楼梯踏步最小宽度」，条文正文只写「应符合表 5.3.9 的规定」，
        # 真值在表里 —— 不把表格带进检索文本，这类问题永远命不中。
        for t in self.table_data or []:
            parts.append(_table_text(t))
        return "\n".join(p for p in parts if p)


def _table_text(t: dict) -> str:
    """把一条表格数据拼成检索文本：表号 + 标题 + 表头 + 全部单元格。"""
    bits = []
    ref = t.get("ref")
    if ref:
        bits.append(f"表{ref}")
    title = t.get("title")
    if title:
        bits.append(str(title))
    bits.extend(str(c) for c in (t.get("header") or []) if c)
    for row in t.get("rows") or []:
        bits.extend(str(c) for c in row if c)
    return " ".join(bits)


@dataclass
class ChunkResult:
    clauses: list[Clause]
    skipped_lines: int = 0
    pages: int = 0

    def stats(self) -> dict:
        review = [c for c in self.clauses if c.needs_review]
        return {
            "clauses": len(self.clauses),
            "needs_review": len(review),
            "skipped_lines": self.skipped_lines,
            "pages": self.pages,
        }


def _is_continuation(line: str) -> bool:
    s = line.strip()
    return any(s.startswith(h) for h in _CONTINUATION_HINTS)


def _is_annex(line: str) -> bool:
    s = line.strip()
    return any(s.startswith(h) for h in _ANNEX_HINTS)


def _split_no(head: str) -> str | None:
    """从行首提取并归一化条号。"""
    return normalize_clause_no(head)


def chunk_pages(
    pages: list[list[str]],
    document_id: str = "",
) -> ChunkResult:
    """把按页组织的文本行切分为条文。

    参数
        pages: pages[i] 是第 i+1 页的文本行列表
        document_id: 所属规范标识

    返回
        ChunkResult，内含条文列表与统计。
    """
    clauses: list[Clause] = []
    current: Clause | None = None
    current_title = ""
    skipped = 0

    for page_index, lines in enumerate(pages, start=1):
        for raw in lines:
            line = raw.rstrip()
            if not line.strip():
                continue

            # ---- ① 版面解析：判断本行角色
            heading_match = _HEADING.match(line)
            clause_match = _CLAUSE_HEAD.match(line)

            # 条号行可能是「5.5.2 疏散楼梯...」也可能单独一行「第 5.5.2 条」
            if clause_match:
                head = clause_match.group(0)
                no = _split_no(head)
                body = line[clause_match.end():].strip()

                if no is None:
                    # ④ 无法归一化的条号：降级处理，不让整条丢失
                    no = head.strip()
                    needs_review = True
                    reason = "条号无法归一化，已降级保留原文"
                else:
                    needs_review = False
                    reason = ""

                current = Clause(
                    clause_no=no,
                    text=body,
                    page=page_index,
                    document_id=document_id,
                    title=current_title,
                    needs_review=needs_review,
                    review_reason=reason,
                )
                clauses.append(current)
                continue

            # 章节标题：更新归属，但不单独成为条文
            if heading_match and current is None:
                current_title = line.strip()
                continue
            if heading_match and len(line.strip()) <= 24 and not line.strip().endswith("。"):
                current_title = line.strip()
                continue

            if current is None:
                # 条号出现之前的封面/目录/前言，不计入条文
                skipped += 1
                continue

            # ---- ③ 续文归属 / 附注分离
            if _is_annex(line):
                current.annex.append(line.strip())
                continue

            if _is_continuation(line) or not clause_match:
                # 普通正文行与续文都并入当前条
                current.text = (current.text + "\n" + line.strip()).strip()

    return ChunkResult(clauses=clauses, skipped_lines=skipped, pages=len(pages))


def chunk_plain_text(text: str, document_id: str = "") -> ChunkResult:
    """便捷入口：把整篇文本按换行当作分页处理（无页码信息时使用）。

    页码统一记为 1，仅用于演示与测试；真实入库走 chunk_pages。
    """
    lines = text.splitlines()
    return chunk_pages([lines], document_id=document_id)
