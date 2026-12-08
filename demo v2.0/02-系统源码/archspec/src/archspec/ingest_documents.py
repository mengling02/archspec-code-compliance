"""多格式资料导入：TXT / DOCX / PDF + 主题识别。

修复说明（对照核查表第 8 项）
--------------------------------
开题报告承诺「资料上传 TXT/DOCX/PDF 与主题识别」，但 api.py 的
/api/standards/import 直接拒绝非 PDF 后缀。本模块补齐：
  · TXT / DOCX 提取纯文本（按段落分页，每 N 段为一页）
  · PDF 走既有 extract_page_lines
  · 主题识别：从文本里识别规范编号、章节结构、所属专项，
    返回给界面让用户确认，而不是自动写错题录。

设计原则：识别结果只做「建议」，题录信息仍由用户确认后写入 ——
猜错的元信息比没有更糟，这与系统「可核对」的主张一致。
"""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from archspec.storage.ingest import extract_page_lines

ALLOWED_SUFFIXES = {".pdf", ".txt", ".docx"}

# 规范编号识别（GB / JGJ / CJJ / DBJ，可带 T 与年份）
_CODE = re.compile(r"((?:GB|JGJ|CJJ|DBJ)\s*/?\s*T?\s*\d{2,6}(?:\s*[-—一]\s*\d{2,4})?)")

# 专项主题关键词 -> 主题标签
_TOPIC_KEYWORDS = {
    "防火与疏散": ("防火", "疏散", "耐火", "消防", "安全出口", "防火分区"),
    "无障碍": ("无障碍", "轮椅", "盲道", "缘石坡道"),
    "采光与日照": ("采光", "日照", "窗地", "光气候"),
    "结构与材料": ("混凝土", "钢筋", "结构", "荷载", "抗震"),
    "建筑空间": ("层高", "净高", "楼梯", "走道", "建筑高度"),
    "热工与节能": ("保温", "隔热", "传热", "节能", "热工"),
    "声环境": ("隔声", "噪声", "撞击声"),
    "车库与停车": ("车库", "停车", "车位", "汽车库"),
}


def parse_document(path: str | Path, *, paragraphs_per_page: int = 40) -> dict:
    """把 TXT/DOCX/PDF 统一解析成按页组织的文本行。

    返回
    ----
    {
      "pages": [[line, ...], ...],   # 与 PDF 页语义一致
      "format": "pdf" | "txt" | "docx",
      "source": "原生文本" | "逐段分页",
    }
    """
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError(f"不支持的格式：{suffix}；允许 {sorted(ALLOWED_SUFFIXES)}")
    if not p.exists():
        raise FileNotFoundError(f"文件不存在：{p.name}")

    if suffix == ".pdf":
        return {"pages": extract_page_lines(p), "format": "pdf", "source": "原生文本"}

    if suffix == ".txt":
        text = p.read_text(encoding="utf-8", errors="replace")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    else:  # .docx
        from docx import Document
        doc = Document(str(p))
        lines = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
        # 表格内容也提取，避免规范附表的信息丢失
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))

    # 纯文本按固定段数分页。页码是虚拟的，仅用于统一数据结构；
    # 界面需标注「逐段分页」以免误以为是原件真实页码。
    size = max(1, paragraphs_per_page)
    pages = [lines[i:i + size] for i in range(0, len(lines), size)]
    return {"pages": pages, "format": suffix[1:], "source": "逐段分页"}


def detect_topics(pages: list[list[str]], limit: int = 3) -> list[dict]:
    """从文本里识别规范编号与主题，返回建议供用户确认。

    只扫前 3 页（标题、公告、总则通常在这里），避免正文里
    引用其他规范造成误判。
    """
    text = "\n".join(" ".join(p) for p in pages[:3])
    if not text.strip():
        return []

    codes = []
    for m in _CODE.finditer(text):
        c = re.sub(r"\s*[-—一]\s*", "-", m.group(1)).strip()
        c = re.sub(r"\s+", " ", c)
        if c not in codes:
            codes.append(c)

    topics = []
    for label, keywords in _TOPIC_KEYWORDS.items():
        score = sum(1 for k in keywords if k in text)
        if score:
            topics.append({"topic": label, "score": score})
    topics.sort(key=lambda t: -t["score"])

    out = []
    if codes:
        out.append({"kind": "规范编号", "value": codes[0], "confidence": "高"})
    for t in topics[:limit]:
        out.append({"kind": "主题", "value": t["topic"], "confidence": "参考"})
    return out