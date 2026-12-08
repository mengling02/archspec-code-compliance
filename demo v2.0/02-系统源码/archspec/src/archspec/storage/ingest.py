"""PDF 解析入库：从 PDF 到可检索条文的完整流水线。

流程
----
    打开 PDF -> 逐页提取文本行 -> 条文切块 -> 写入数据库
                                           -> 重建检索索引

页码溯源在这里落地：每一页的行列表按页顺序传给 chunk_pages，
chunker 记录每条条文来自第几页，最终写入 ClauseRow.page。
因此界面上的「第 N 页」不是估算，而是解析时确定的。
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import pymupdf  # PyMuPDF 2.x 推荐直接导入 pymupdf
import sqlalchemy as sa
from sqlalchemy.orm import Session

from archspec.clauses.chunker import ChunkResult, chunk_pages
from archspec.storage.models import ClauseRow, Standard

# 版式噪声：页眉页脚中的纯页码、分隔线
_PAGE_NOISE = re.compile(r"^\s*[-—–]?\s*\d{1,4}\s*[-—–]?\s*$")
# 常见页眉：书名 + 页码
_HEADER_LIKE = re.compile(r"^\s*(GB|JGJ|CJJ|DB)\s*[\d/T—\-\.]+\s*[-—–]?\s*\d*\s*$")


@dataclass
class IngestResult:
    """一次入库的结果。"""

    standard_id: str
    pages: int
    clauses: int
    needs_review: int
    skipped_lines: int
    warnings: list[str]


def extract_page_lines(pdf_path: str | Path) -> list[list[str]]:
    """逐页提取文本行，并做基础版式清洗。

    返回 pages[i] 为第 i+1 页的文本行列表。
    纯图片页（无文本层）会得到空列表，由调用方统计为「需 OCR」。
    """
    pages: list[list[str]] = []
    with pymupdf.open(str(pdf_path)) as doc:
        for page in doc:
            raw = page.get_text("text") or ""
            lines: list[str] = []
            for line in raw.splitlines():
                if _PAGE_NOISE.match(line) or _HEADER_LIKE.match(line):
                    continue
                lines.append(line)
            pages.append(lines)
    return pages


def _norm_code(raw: str) -> str:
    """规范编号归一：统一破折号、去多余空格。

    实测三种破折号写法都要处理：
        "GB 55037-2022"  半角连字符
        "GB 55019一2021" 中文「一」（OCR 把连字符识别成汉字）
        "GB 55031—2022"  全角破折号
    统一成半角连字符，否则与库内已存编号比对时永远不相等。
    """
    s = raw.strip()
    s = re.sub(r"\s*[/／]\s*", "/", s)
    s = re.sub(r"\s*[-—–‑一]\s*", "-", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def detect_title(pdf_path: str | Path) -> tuple[str, str]:
    """从 PDF 首页文本猜测规范名称与编号。

    返回 (name, code)。猜不出时返回空串，由调用方让用户补录 ——
    不做过度推断，避免把错误元信息写进库。

    首页版式通常是：
        中华人民共和国国家标准        <- 抬头，不是书名
        民用建筑设计统一标准          <- 真正的书名，在编号上一行
        GB 50352-2019                 <- 编号
    因此优先取「编号所在行的上一行」作为名称，而不是第一行长文本。
    """
    try:
        with pymupdf.open(str(pdf_path)) as doc:
            if doc.page_count == 0:
                return "", ""
            first = (doc[0].get_text("text") or "").strip()
    except Exception:
        return "", ""

    lines = [ln.strip() for ln in first.splitlines() if ln.strip()]
    code_re = re.compile(r"((?:GB|JGJ|CJJ)\s*/?\s*T?\s*\d{2,6}(?:\s*[-—一]\s*\d{2,4})?)")
    # 出版/抬头类行，不是书名
    boilerplate = ("中华人民共和国", "国家标准", "行业标准", "地方标准",
                   "课程设计", "节选", "条文说明")

    # 编号跨行重组
    #
    # 实测问题（BUG-01）：OCR 版 PDF 常把「GB 55019-2021」拆成两行：
    #     'GB 55019一2021'   -> 正常
    #     'GB 55019' + '一2021'  -> 拆行
    #     'GB 55031' + '一2022'  -> 拆行
    # 早期只在本行内匹配，于是 GB 55019-2021 被识别成「GB 55019」，
    # GB 55031-2022 被识别成「GB 55031」。这与 import_real_standards.py
    # 写入的带年份编号对不上，run.py 的 existing_codes 判为「未入库」，
    # 于是把同一份 PDF 又导了一遍 —— 库里出现两套规范、条文数翻倍。
    # 修法：把相邻两行拼起来再匹配一次，只在单行匹配不到年份时启用。
    def _join_code_lines(idx: int) -> str:
        """把第 idx 行与其后两行拼接，返回可匹配的编号串。"""
        parts = [lines[idx]]
        for j in (idx + 1, idx + 2):
            if j < len(lines):
                nxt = lines[j]
                # 只拼接「像编号续行」的：以破折号/数字开头且很短
                if re.match(r"^\s*[-—一]?\s*\d{1,4}\s*$", nxt):
                    parts.append(nxt)
                else:
                    break
        return "".join(p.strip() for p in parts)

    code = ""
    code_at = -1
    for i, line in enumerate(lines[:15]):
        m = code_re.search(line)
        if m:
            code = _norm_code(m.group(1))
            code_at = i
            # 单行没带年份时，尝试与后续行拼接补全
            if not re.search(r"-\d{2,4}$", code):
                joined = _join_code_lines(i)
                m2 = code_re.search(joined)
                if m2:
                    full = _norm_code(m2.group(1))
                    if re.search(r"-\d{2,4}$", full):
                        code = full
            break

    name = ""
    # 优先：编号行的上一行
    if code_at > 0:
        candidate = lines[code_at - 1]
        if (len(candidate) >= 4
                and not any(b in candidate for b in boilerplate)
                and re.search(r"[\u4e00-\u9fff]{4,}", candidate)):
            name = candidate[:120]

    # 退路：第一个不像抬头的长中文行
    if not name:
        for line in lines[:12]:
            if (len(line) >= 6
                    and re.search(r"[\u4e00-\u9fff]{4,}", line)
                    and not code_re.search(line)
                    and not any(b in line for b in boilerplate)):
                name = line[:120]
                break

    return name, code


def ingest_pdf(
    session: Session,
    pdf_path: str | Path,
    *,
    standard_id: str | None = None,
    name: str = "",
    code: str = "",
    level: str = "国家",
    replace: bool = True,
    pages: list[list[str]] | None = None,
    note: str = "",
) -> IngestResult:
    """把一个文档解析并入库。

    pages 非空时直接使用外部已解析的页（TXT/DOCX 逐段分页），
    不再从 PDF 提取 —— 这样多格式导入复用同一套切块与入库逻辑。

    参数
        session: 数据库会话
        pdf_path: PDF 路径
        standard_id: 指定规范标识；为空则新建
        name/code/level: 题录信息，为空时尝试从 PDF 首页推断
        replace: 同一 standard_id 已存在时是否清空旧条文重灌

    返回
        IngestResult，含条文数与需复核条目数。
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF 不存在：{pdf_path}")

    warnings: list[str] = []
    if pages is None:
        pages = extract_page_lines(pdf_path)
    if note:
        warnings.append(note)

    text_pages = sum(1 for p in pages if p)
    if text_pages == 0:
        raise ValueError(
            "该 PDF 没有可提取的文本层（可能是扫描件）。"
            "请先做 OCR，或换用带原生文字层的规范文件。"
        )
    if text_pages < len(pages):
        warnings.append(
            f"{len(pages) - text_pages} 页没有文本层，已跳过；这些页的条文无法检索"
        )

    if not name or not code:
        guess_name, guess_code = detect_title(pdf_path)
        name = name or guess_name
        code = code or guess_code
        if not name:
            name = pdf_path.stem
            warnings.append("未能从 PDF 识别规范名称，已用文件名代替，请手工核对")

    chunk: ChunkResult = chunk_pages(pages, document_id="")  # 先切块，standard_id 后补
    if not chunk.clauses:
        raise ValueError(
            "未识别到任何条文。该 PDF 可能不是按「第 X.X.X 条」组织，"
            "或版式异常导致条号无法识别。"
        )

    # ---- 题录：存在则更新，不存在则新建
    sid = standard_id or f"std-{uuid.uuid4().hex[:10]}"
    row = session.get(Standard, sid)
    if row is None:
        row = Standard(id=sid, code=code, name=name, level=level)
        session.add(row)
    else:
        if replace:
            session.execute(sa.delete(ClauseRow).where(ClauseRow.standard_id == sid))
        row.code = code or row.code
        row.name = name or row.name
        row.level = level or row.level

    row.content_status = "ready"
    row.clause_count = len(chunk.clauses)
    row.page_count = len(pages)
    row.source_path = str(pdf_path)

    # ---- 条文入库：补 document_id 与稳定 id
    review_count = 0
    for idx, clause in enumerate(chunk.clauses, start=1):
        clause.document_id = sid
        if clause.needs_review:
            review_count += 1
        session.add(ClauseRow(
            id=f"{sid}:{clause.clause_no}:{clause.page}:{idx}",
            standard_id=sid,
            clause_no=clause.clause_no,
            title=clause.title,
            text=clause.text,
            annex="\n".join(clause.annex),
            page=clause.page,
            needs_review=clause.needs_review,
            review_reason=clause.review_reason,
        ))

    session.flush()

    return IngestResult(
        standard_id=sid,
        pages=len(pages),
        clauses=len(chunk.clauses),
        needs_review=review_count,
        skipped_lines=chunk.skipped_lines,
        warnings=warnings,
    )


def _load_table_json(raw) -> list[dict]:
    """把数据库里的 table_data 文本还原成结构化列表。

    存的是 JSON 字符串；解析失败返回空列表而不是抛异常 ——
    一条条文的表格数据坏了不该让整个索引建不起来。
    """
    if not raw:
        return []
    if isinstance(raw, list):
        return raw
    try:
        import json
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def load_clauses(session: Session, standard_ids: list[str] | None = None):
    """从数据库读出条文，转成 chunker.Clause 以便建索引。

    只加载 content_status=ready 的规范，避免把仅有题录的书参与检索。
    """
    from archspec.clauses.chunker import Clause

    stmt = (
        sa.select(ClauseRow, Standard)
        .join(Standard, ClauseRow.standard_id == Standard.id)
        .where(Standard.content_status == "ready")
    )
    if standard_ids:
        stmt = stmt.where(ClauseRow.standard_id.in_(standard_ids))

    out: list[Clause] = []
    for clause, standard in session.execute(stmt):
        out.append(Clause(
            clause_no=clause.clause_no,
            text=clause.text,
            page=clause.page,
            document_id=clause.standard_id,
            title=clause.title,
            annex=clause.annex.splitlines() if clause.annex else [],
            needs_review=clause.needs_review,
            review_reason=clause.review_reason,
            is_mandatory=bool(getattr(clause, "is_mandatory", False)),
            needs_table=bool(getattr(clause, "needs_table", False)),
            annex_refs=getattr(clause, "annex_refs", "") or "",
            table_data=_load_table_json(getattr(clause, "table_data", "")),
        ))
    return out
