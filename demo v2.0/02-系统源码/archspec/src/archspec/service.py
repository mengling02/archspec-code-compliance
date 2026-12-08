"""应用服务：编排检索、判定与闭环回流。

这一层是业务闭环的实现载体，把三个回流点落到实处：
  · 判定结论 -> CheckItem（回挂项目）
  · 条件集合 -> ConditionPreset（可复用）
  · 检索不到 -> Gap（驱动补全正文）
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.orm import Session

from archspec.clauses.table_quality import annotate_tables
from archspec.qa.coverage import Coverage, describe, suggest_standards
from archspec.qa.relevance import sort_by_relevance
from archspec.qa.sufficiency import (
    ConditionDomain,
    Judgment,
    autofill_conditions,
    domain_dicts,
    find_domain,
    judge,
)
from archspec.search.engine import SearchEngine
from archspec.search.keywords import (
    expand_query,
    extract,
    extract_by_llm,
    extract_offline,
    llm_configured,
)
from archspec.storage.ingest import ingest_pdf, load_clauses
from archspec.storage.models import (
    CheckItem,
    ClauseRow,
    ConditionPreset,
    Gap,
    Project,
    SearchLog,
    Standard,
)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


@dataclass
class AskResult:
    """一次问答的完整结果，供接口直接序列化。"""

    question: str
    conditions: dict
    judgment: Judgment
    hits: list[dict]
    domain: dict | None = None       # 条件域定义，便于前端直接渲染条件区
    missing: list[dict] | None = None  # 缺失条件项（含可选项）
    coverage: dict | None = None     # 缺口时：该问题应由哪些规范规定

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "conditions": self.conditions,
            "judgment": self.judgment.to_dict(),
            "hits": self.hits,
            "domain": self.domain,
            "missing": self.missing or [],
            "coverage": self.coverage,
        }



def _code_stem(code: str) -> str:
    """取规范编号主干，去掉年份后缀与空格。

        "GB 50352-2019" -> "GB50352"
        "GB 50352"      -> "GB50352"

    规范正文引用其他标准时常不写年份（「《建筑采光设计标准》GB 50033」），
    而库内题录带年份（GB 50033-2013）。用主干匹配才能对上。
    """
    if not code:
        return ""
    s = re.sub(r"\s+", "", code.strip().upper())
    s = re.sub(r"[-—]\d{2,4}$", "", s)
    return s

def _load_tables(raw) -> list[dict]:
    """把 table_data 统一成 list[dict]。

    table_data 有两种来源，形态不同：
      · 直接查 ClauseRow       -> JSON 字符串
      · 经 load_clauses 转换   -> 已经是 list[dict]

    早期版本只处理字符串，于是走检索路径时（拿到的是 list）
    json.loads 失败、返回空列表，表格在界面上永远看不到。
    表格是增强信息，解析失败也只返回空列表，不该让整条条文取不出来。
    """
    if not raw:
        return []
    if isinstance(raw, list):
        return raw
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return data if isinstance(data, list) else []


class AppService:
    """面向接口的服务门面。

    索引常驻内存：条文入库后调用 rebuild_index()，
    之后所有检索走内存索引，避免每次查询重扫数据库。
    """

    def __init__(self, session_factory, db_path: str | Path = "",
                 semantic_encoder: str = "") -> None:
        self._session_factory = session_factory
        # 语义编码器默认 n-gram（零依赖、可复现）。
        # semantic_encoder="bge" 时启用 BGE ONNX 真模型，
        # 首次建索引约 65 秒，结果缓存到 data/vector-cache。
        self._semantic_encoder = semantic_encoder
        vector = None
        cache_dir = None
        if semantic_encoder == "bge":
            try:
                from archspec.search.bge_encoder import BgeOnnxEncoder
                from archspec.search.semantic import VectorIndex
                vector = VectorIndex(encoder=BgeOnnxEncoder())
                cache_dir = Path(db_path).parent / "vector-cache" if db_path else None
            except Exception:
                vector = None   # 模型缺失时安静退回 n-gram
        self._vector_cache_dir = cache_dir
        self._engine = SearchEngine(vector_index=vector)
        self._db_path = str(db_path)
        self._indexed = False
        self._index_stats: dict = {}

    # ---------------------------------------------------------------- 索引
    def rebuild_index(self) -> dict:
        """从数据库重建检索索引。"""
        with self._session_factory() as session:
            clauses = load_clauses(session)
            # BGE 真模型的向量缓存目录，重启后直接加载不再重算
            if self._vector_cache_dir is not None:
                self._engine.vector.cache_dir = self._vector_cache_dir
            count = self._engine.index(clauses)
            ready = session.scalar(
                sa.select(sa.func.count()).select_from(Standard)
                .where(Standard.content_status == "ready")
            ) or 0
        self._indexed = True
        self._index_stats = {
            "clauses": count,
            "standards_ready": int(ready),
            "built_at": datetime.now().isoformat(timespec="seconds"),
        }
        return self._index_stats

    @property
    def index_stats(self) -> dict:
        return dict(self._index_stats)

    def _registered_codes(self) -> set[str]:
        """库里登记过的全部编号，含仅题录的。

        缺口提示要区分「有题录等正文」和「连题录都没有」，
        两者的下一步动作不一样。
        """
        with self._session_factory() as session:
            return {c for c in session.scalars(sa.select(Standard.code)).all() if c}

    def _ready_codes(self) -> set[str]:
        """已入库（content_status=ready）的规范编号集合。

        缺口建议需要区分「缺正文」与「有正文但没命中」，
        所以要把库里现有情况传给推荐逻辑。
        """
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(Standard.code).where(Standard.content_status == "ready")
            ).all()
            return {c for c in rows if c}

    def _standard_index(self) -> dict[str, dict]:
        """规范 id -> {code, name}。

        界面与报告要显示「GB 50352《民用建筑设计统一标准》」，
        而不是内部主键 std-xxxx —— 后者对人没有意义，
        也无法拿去核对原件。
        """
        with self._session_factory() as session:
            rows = session.scalars(sa.select(Standard)).all()
            return {r.id: {"code": r.code, "name": r.name, "level": r.level}
                    for r in rows}

    # ---------------------------------------------------------------- 引用链
    def resolve_references(
        self,
        clause_no: str,
        standard_id: str,
        text: str,
    ) -> dict:
        """解析一条条文里的引用，并标出每个引用能否跳转。

        为什么要把「能否跳转」算出来
        ----------------------------
        界面上做成可点链接却点了没反应，比不做链接更糟 ——
        用户会以为系统坏了。所以每个引用都带 resolved 标记：
          内部引用：目标条号在本书里存在 -> 可跳
          外部规范：该书已入库 -> 可跳；未入库 -> 提示去补

        参数
            clause_no: 当前条文的条号（用于排除自引用）
            standard_id: 当前条文所属规范
            text: 条文正文
        """
        from archspec.clauses.references import extract

        refs = extract(text)
        if refs.is_empty():
            return {"count": 0, "internal": [], "external": [],
                    "tables": [], "appendix": []}

        labels = self._standard_index()
        codes = {v["code"]: k for k, v in labels.items()}   # 编号 -> 规范 id

        # 编号主干索引：忽略年份后缀。
        #
        # 实测问题：库里存的是「GB 50352-2019」，而条文里引用写作「GB 50352」
        # （规范正文引用其他标准时通常不写年份）。直接字符串比较永远不相等，
        # 结果是所有外部引用都被标成「尚未入库」—— 即使那本书就在库里。
        # 这里按编号主干建索引，让同一本标准的两种写法都能匹配上。
        code_by_stem: dict[str, str] = {}
        for sid, meta in labels.items():
            stem = _code_stem(meta.get("code", ""))
            if stem:
                code_by_stem.setdefault(stem, sid)

        def resolve_standard(ref_code: str) -> str | None:
            """按编号找规范 id，先精确匹配，再按主干匹配。"""
            sid = codes.get(ref_code)
            if sid:
                return sid
            return code_by_stem.get(_code_stem(ref_code))

        # 本书已有的条号集合（用于判断内部引用能否跳）
        with self._session_factory() as session:
            book_nos = {
                r[0] for r in session.execute(
                    sa.select(ClauseRow.clause_no)
                    .where(ClauseRow.standard_id == standard_id)
                )
            }

        internal = []
        for r in refs.internal:
            if r.target == clause_no:
                continue      # 自引用不入链
            internal.append({
                "target": r.target,
                "label": r.label,
                "raw": r.raw,
                # start/end 是前端把引用替换成链接所必需的锚点。
                # 早期版本漏了这两个字段，前端拿不到位置，
                # 结果引用永远渲染成纯文本（实测 DOM 里 0 个链接）。
                "start": r.start,
                "end": r.end,
                "resolved": r.target in book_nos,
                "reason": "" if r.target in book_nos else "本书中未收录该条",
            })

        external = []
        for r in refs.external:
            sid = resolve_standard(r.target)
            external.append({
                "target": r.target,
                "label": r.label,
                "raw": r.raw,
                "start": r.start,
                "end": r.end,
                "resolved": sid is not None,
                "standard_id": sid or "",
                "reason": "" if sid else "该规范尚未入库",
            })

        return {
            "count": refs.to_dict()["count"],
            "internal": internal,
            "external": external,
            "tables": [{"target": r.target, "raw": r.raw} for r in refs.by_kind("table")],
            "appendix": [{"target": r.target, "raw": r.raw} for r in refs.by_kind("appendix")],
        }

    def clause_by_no(self, standard_id: str, clause_no: str) -> dict | None:
        """按「规范 + 条号」直接取条文 —— 引用跳转的落地接口。"""
        with self._session_factory() as session:
            row = session.scalars(
                sa.select(ClauseRow).where(
                    ClauseRow.standard_id == standard_id,
                    ClauseRow.clause_no == clause_no,
                )
            ).first()
            if row is None:
                return None
            label = self._standard_index().get(standard_id, {})
            return {
                "doc_id": row.id,
                "clause_no": row.clause_no,
                "title": row.title,
                "text": row.text,
                "annex": row.annex,
                "tables": annotate_tables(_load_tables(row.table_data)),
                "page": row.page,
                "standard_id": row.standard_id,
                "standard_code": label.get("code", ""),
                "standard_name": label.get("name", ""),
                # 下面 5 个字段原先只出现在 search / ask 的返回里，
                # 导致「从检索结果点引用跳转」后，「强条」红标与
                # 「需查附表」标签全部消失 —— 用户会以为跳到了普通条文。
                "is_mandatory": bool(getattr(row, "is_mandatory", False)),
                "needs_table": bool(getattr(row, "needs_table", False)),
                "annex_refs": getattr(row, "annex_refs", "") or "",
                "level": label.get("level", "国家"),
                "references": self.resolve_references(
                    row.clause_no, row.standard_id, row.text
                ),
            }

    def suggest_standards_for(self, question: str, limit: int = 3) -> dict:
        """该问题应由哪些规范规定（区分已入库与缺失）。"""
        return self._coverage(question, limit=limit).to_dict()

    def _coverage(
        self,
        question: str,
        terms: list[str] | None = None,
        limit: int = 3,
    ) -> Coverage:
        """缺口推荐。先离线查表，查不到书名才请模型翻译一次。

        为什么不是模型优先
        ------------------
        实测九条真实问法：模型给的词更宽，五条被带出多余书名，
        其中「卫生间没有窗怎么办」被它译成「自然通风 / 采光窗」，
        推荐直接跑偏到防烟排烟标准与无障碍规范 —— 首条就错。
        反过来「两层楼之间高度多少合适」离线查不到，模型救回来了。
        所以自动路径按「离线命中即止」，模型只补词典覆盖不到的说法；
        顺带也少一次调用，避开限流。

        界面按钮那条路径仍然模型优先，但那里有人在环：词条摆在眼前，
        用户可以删掉不认的再检索。自动路径没有这个环节，只能保守。
        """
        library = self._ready_codes()
        registered = self._registered_codes()

        def lookup(term_list: list[str], source: str) -> Coverage:
            cov = suggest_standards(
                expand_query(question, term_list), library, limit=limit,
                registered_codes=registered,
            )
            # 只记真正起作用的补充词：原文本来就有的词不算翻译的功劳
            cov.matched_by = [t for t in term_list if t not in question]
            cov.term_source = source
            return cov

        if terms:                       # 用户在界面上确认过的提取词
            return lookup([t.strip() for t in terms if t.strip()], "confirmed")

        cov = lookup([t.term for t in extract_offline(question)], "offline")
        if cov.has_suggestion or not llm_configured():
            return cov

        try:
            return lookup(extract_by_llm(question), "llm")
        except RuntimeError:
            return cov                  # 调用失败就用离线结果，不空手而归

    def ensure_index(self) -> None:
        if not self._indexed:
            self.rebuild_index()

    # ---------------------------------------------------------------- 规范
    def list_standards(self) -> list[dict]:
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(Standard).order_by(Standard.level, Standard.code)
            ).all()
            return [
                {
                    "id": r.id,
                    "code": r.code,
                    "name": r.name,
                    "level": r.level,
                    "content_status": r.content_status,
                    "clause_count": r.clause_count,
                    "page_count": r.page_count,
                    "note": r.note,
                    "mandatory_kind": r.mandatory_kind or "none",
                    "mandatory_count": r.mandatory_count or 0,
                    # 原件的相对路径（相对项目根）。带上它，接收方才能
                    # 直接找到 PDF 核对条文；不返回就只能干看文字。
                    "source_path": r.source_path or "",
                }
                for r in rows
            ]

    def get_standard(self, standard_id: str) -> dict | None:
        """按 id 取单部规范的题录（含原件路径）。

        原页渲染需要 source_path 才能打开 PDF；界面也需要 code/name
        显示「这是哪本书的哪一页」。
        """
        with self._session_factory() as session:
            r = session.get(Standard, standard_id)
            if r is None:
                return None
            return {
                "id": r.id,
                "code": r.code,
                "name": r.name,
                "level": r.level,
                "content_status": r.content_status,
                "clause_count": r.clause_count,
                "page_count": r.page_count,
                "note": r.note,
                "mandatory_kind": r.mandatory_kind or "none",
                "mandatory_count": r.mandatory_count or 0,
                "source_path": r.source_path or "",
            }

    def register_standard(self, code: str, name: str, level: str = "国家", note: str = "") -> dict:
        """登记题录但暂无正文 —— 合法状态，会进入缺口提示。"""
        sid = _new_id("std")
        with self._session_factory() as session:
            row = Standard(
                id=sid, code=code, name=name, level=level,
                content_status="missing", note=note,
            )
            session.add(row)
            session.commit()
        return {"id": sid, "code": code, "name": name, "level": level,
                "content_status": "missing", "clause_count": 0, "page_count": 0, "note": note}

    def import_pdf(self, pdf_path: str | Path, **kwargs) -> dict:
        """导入 PDF 并自动重建索引。"""
        with self._session_factory() as session:
            result = ingest_pdf(session, pdf_path, **kwargs)
            session.commit()
            # 取出题录信息回填，供调用方判断是否已存在（避免重复导入）
            row = session.get(Standard, result.standard_id)
            code = row.code if row else ""
            name = row.name if row else ""
        self.rebuild_index()
        return {
            "standard_id": result.standard_id,
            "code": code,
            "name": name,
            "pages": result.pages,
            "clauses": result.clauses,
            "needs_review": result.needs_review,
            "skipped_lines": result.skipped_lines,
            "warnings": result.warnings,
        }

    def delete_standard(self, standard_id: str) -> bool:
        with self._session_factory() as session:
            row = session.get(Standard, standard_id)
            if row is None:
                return False
            session.delete(row)   # 级联删除条文
            session.commit()
        self.rebuild_index()
        return True

    # ---------------------------------------------------------------- 检索
    def search(
        self,
        query: str,
        top_k: int = 10,
        standard_ids: list[str] | None = None,
        extra_terms: list[str] | None = None,
        project_id: str | None = None,
    ) -> dict:
        """检索。extra_terms 是查询理解提取出的规范术语，用于补字面召回。

        原文与提取词一起送进引擎：原文保证「问的就是这个」，
        提取词负责换一种说法时也能命中。
        """
        self.ensure_index()
        text = expand_query(query, extra_terms)
        result = self._engine.retrieve(text, top_k=top_k)
        labels = self._standard_index()

        hits = []
        for hit in result.hits:
            clause = self._engine.get_clause(hit.doc_id)
            if clause is None:
                continue
            if standard_ids and clause.document_id not in standard_ids:
                continue
            label = labels.get(clause.document_id, {})
            hits.append({
                "doc_id": hit.doc_id,
                "clause_no": clause.clause_no,
                "title": clause.title,
                "text": clause.text,
                "annex": clause.annex,
                "tables": annotate_tables(_load_tables(clause.table_data)),
                "page": clause.page,
                "standard_id": clause.document_id,
                "standard_code": label.get("code", ""),
                "standard_name": label.get("name", ""),
                "score": hit.score,
                "explain": hit.explain(),
                "needs_review": clause.needs_review,
                # 强制性条文：来自公告解析（clauses/mandatory.py）
                "is_mandatory": getattr(clause, "is_mandatory", False),
                "needs_table": getattr(clause, "needs_table", False),
                "annex_refs": getattr(clause, "annex_refs", ""),
                "level": label.get("level", "国家"),
                # 条文里的引用（第X条/表X/《XX》GB），界面据此做跳转
                "references": self.resolve_references(
                    clause.clause_no, clause.document_id, clause.text
                ),
            })

        with self._session_factory() as session:
            session.add(SearchLog(query=query[:500], hit_count=len(hits)))
            session.commit()

        # 按项目建筑类型重排：把「提及本项目类型」的条文提到前面，
        # 并给每条打上相关度标签。用户看的是「哪条跟我有关」，
        # 而不是「哪条出现过查询词」。
        if project_id:
            project = self.get_project(project_id)
            bt = (project or {}).get("building_type", "")
            if bt:
                hits = sort_by_relevance(hits, bt)

        return {
            "query": query,
            "count": len(hits),
            "hits": hits,
            "terms_used": [t for t in (extra_terms or []) if t.strip()],
        }

    # ---------------------------------------------------------------- 问答判定
    def ask(
        self,
        question: str,
        conditions: dict | None = None,
        top_k: int = 5,
        project_id: str | None = None,
        persist: bool = True,
        extra_terms: list[str] | None = None,
    ) -> AskResult:
        """检索 + 证据充分性判定，并按需落库回流。

        参数
            project_id: 有值时判定结论会回挂到项目（闭环回流点之一）
            persist: 为 False 时只做判定不写库。
                     界面上的「查一查」不应往核查清单塞条目，
                     否则用户每搜一次清单就多一条，最后无法分辨
                     哪些是自己确认过的。写入只发生在显式「加入清单」。
            extra_terms: 查询理解提取的规范术语。只影响「怎么检索、归哪个域」，
                     落库与展示仍用用户原话 —— 清单要能还原用户当时问了什么。
        """
        self.ensure_index()
        understood = expand_query(question, extra_terms)
        supplied = dict(conditions or {})   # 用户显式传入的条件（原样保留）
        conditions = dict(supplied)

        # 先算出「项目能带入哪些」，用于后续区分值的来源。
        domain_for_fill = find_domain(understood)
        auto_filled: dict[str, str] = {}
        auto_sources: dict[str, str] = {}
        if domain_for_fill is not None and project_id:
            project = self.get_project(project_id)
            auto_filled, auto_sources = autofill_conditions(domain_for_fill, project)

        # 合并项目能自动带入的条件。
        #
        # 实测缺陷：自动带入的值只用于界面显示，判定时并不算数 ——
        # 界面把「建筑用途=办公建筑」显示成已填，判定却仍报缺少该项。
        #
        # 另一个更隐蔽的坑：前端第二次请求会把界面上显示的值原样回传，
        # 于是「来自项目」的值混进了 supplied，来源判断失效，
        # 界面上的「来自项目」标记随之消失。因此这里额外判断：
        # 若传入值恰好等于项目能带入的值，仍视为自动带入。
        for key, value in auto_filled.items():
            conditions.setdefault(key, value)
        merged_conditions = conditions

        # 用户真正手填的键：排除掉「与项目带入值相同」的项
        user_supplied = {
            k: v for k, v in supplied.items()
            if not (k in auto_filled and auto_filled[k] == v)
        }

        result = self._engine.retrieve(understood, top_k=top_k)
        labels = self._standard_index()
        hits = []
        for hit in result.hits:
            clause = self._engine.get_clause(hit.doc_id)
            if clause is None:
                continue
            label = labels.get(clause.document_id, {})
            hits.append({
                "doc_id": hit.doc_id,
                "clause_no": clause.clause_no,
                "title": clause.title,
                "text": clause.text,
                "annex": clause.annex,
                "tables": annotate_tables(_load_tables(clause.table_data)),
                "page": clause.page,
                "standard_id": clause.document_id,
                "standard_code": label.get("code", ""),
                "standard_name": label.get("name", ""),
                "score": hit.score,
                "explain": hit.explain(),
                "is_mandatory": getattr(clause, "is_mandatory", False),
                "needs_table": getattr(clause, "needs_table", False),
                "annex_refs": getattr(clause, "annex_refs", ""),
                "level": label.get("level", "国家"),
            })

        # 与 search 一致：命中条文按项目建筑类型重排并打标签，
        # 让「判定」与「搜索」两条路径给出同样的顺序与标签。
        project_for_rel = self.get_project(project_id) if project_id else None
        bt = (project_for_rel or {}).get("building_type", "")
        if bt:
            hits = sort_by_relevance(hits, bt)

        judgment = judge(understood, merged_conditions, len(hits))

        # 缺口时给出「该查哪本」的具体建议。
        # 实测反馈：原来只说「相关规范正文尚未入库」，用户不知道该补哪本，
        # 缺口机制的价值全在具体 —— 说「缺规范」等于没说。
        coverage_payload = None
        if judgment.verdict.value == "gap":
            # 只在缺口时补做翻译：正常检索不付这次延迟与调用费用
            cov = self._coverage(question, extra_terms)
            coverage_payload = cov.to_dict()
            judgment.next_actions = describe(cov)

        # 把条件域与缺失项一并返回：前端据此渲染条件区，
        # 不必再单独猜一次「这个问题的条件在哪」。
        domain_payload = None
        missing_payload: list[dict] = []
        if judgment.domain is not None:
            d = judgment.domain
            domain_payload = {
                "key": d.key,
                "name": d.name,
                "description": d.description,
                "fields": [
                    {
                        "key": f.key, "label": f.label, "hint": f.hint,
                        "options": list(f.options),
                        # 显示实际参与判定的值（含自动带入）
                        "value": merged_conditions.get(f.key, ""),
                        # 该值来自项目而非用户手填。
                        # 用 user_supplied 判断：前端回传的「项目带入值」
                        # 不算用户手填，否则标记会莫名其妙消失。
                        "auto": f.key in auto_filled and f.key not in user_supplied,
                        "note": auto_sources.get(f.key, ""),
                    }
                    for f in d.fields
                ],
            }
            missing_payload = [
                {"key": f.key, "label": f.label, "hint": f.hint,
                 "options": list(f.options)}
                for f in judgment.missing_fields
            ]

        with self._session_factory() as session:
            session.add(SearchLog(
                query=question[:500], hit_count=len(hits),
                verdict=judgment.verdict.value,
            ))
            # 回流点之三：缺口落库，成为可执行待办
            if judgment.verdict.value == "gap":
                session.add(Gap(
                    id=_new_id("gap"),
                    question=question[:500],
                    domain_key=judgment.domain.key if judgment.domain else "",
                    hint="；".join(judgment.next_actions)[:500],
                ))
            # 回流点之一：有项目时，结论回挂项目
            #
            # 去重：同一项目下「同一问题 + 同一条文」只保留一条。
            # 否则每次判定都会新增一条，实测出现同一问题重复 3 条的情况，
            # 清单会被自动写入撑爆，用户无法区分哪些是自己确认过的。
            # 已存在的条目不再重复插入，交由用户在清单中主动管理。
            if project_id and hits and persist:
                top = hits[0]
                exists = session.scalar(
                    sa.select(sa.func.count()).select_from(CheckItem).where(
                        CheckItem.project_id == project_id,
                        CheckItem.question == question[:500],
                        CheckItem.clause_no == top["clause_no"],
                    )
                ) or 0
                if not exists:
                    session.add(CheckItem(
                        id=_new_id("item"),
                        project_id=project_id,
                        question=question[:500],
                        domain_key=judgment.domain.key if judgment.domain else "",
                        verdict=judgment.verdict.value,
                        clause_id=top["doc_id"],
                        clause_no=top["clause_no"],
                        # 存人看得懂的名称而不是内部主键：清单要导出成报告，
                        # 「std-cc0a18875c」对审查者毫无意义。
                        standard_name=top.get("standard_name") or top["standard_id"],
                        page=top["page"],
                        snippet=(top["text"] or "")[:300],
                    ))
            session.commit()

        return AskResult(
            question=question, conditions=merged_conditions,
            judgment=judgment, hits=hits,
            domain=domain_payload, missing=missing_payload,
            coverage=coverage_payload,
        )

    # ---------------------------------------------------------------- 条件域
    def domains(self) -> list[dict]:
        return domain_dicts()

    def extract_keywords(self, query: str) -> dict:
        """查询理解：把口语问法转成规范术语，供前端确认后用于检索。"""
        return extract(query).to_dict()

    def detect_domain(self, question: str) -> ConditionDomain | None:
        return find_domain(question)

    def suggest_conditions(
        self,
        question: str,
        project_id: str | None,
        extra_terms: list[str] | None = None,
    ) -> dict:
        """根据问题与项目信息，建议可自动带入的条件。

        前端拿到这个结果后，把能带出的项直接填好并标注来源，
        用户只需要补真正缺失的部分 —— 而不是把项目里已有的信息再填一遍。
        """
        domain = find_domain(expand_query(question, extra_terms))
        if domain is None:
            return {"domain": None, "filled": {}, "sources": {}, "missing": []}

        project = self.get_project(project_id) if project_id else None
        filled, sources = autofill_conditions(domain, project)

        # 缺失项 = 域内必填 - 自动带出的
        missing = [
            {"key": f.key, "label": f.label, "hint": f.hint,
             "options": list(f.options)}
            for f in domain.fields if f.key not in filled
        ]

        return {
            "domain": domain.key,
            "domain_name": domain.name,
            "description": domain.description,
            "fields": [
                {"key": f.key, "label": f.label, "hint": f.hint,
                 "options": list(f.options), "source": f.source,
                 "value": filled.get(f.key, ""),
                 "auto": f.key in filled,
                 "note": sources.get(f.key, "")}
                for f in domain.fields
            ],
            "filled": filled,
            "sources": sources,
            "missing": missing,
        }

    # ---------------------------------------------------------------- 项目
    def create_project(self, payload: dict) -> dict:
        pid = _new_id("proj")
        with self._session_factory() as session:
            row = Project(
                id=pid,
                name=payload.get("name", "").strip() or "未命名项目",
                code=payload.get("code", ""),
                city=payload.get("city", ""),
                building_type=payload.get("building_type", ""),
                design_stage=payload.get("design_stage", ""),
                height_m=payload.get("height_m"),
                floors=payload.get("floors"),
                fire_rating=payload.get("fire_rating", ""),
                sprinkler=payload.get("sprinkler", ""),
                conditions=payload.get("conditions", {}),
            )
            session.add(row)
            session.commit()
            return self._project_dict(row, item_count=0)

    @staticmethod
    def _project_dict(row: Project, item_count: int) -> dict:
        return {
            "id": row.id,
            "name": row.name,
            "code": row.code,
            "city": row.city,
            "building_type": row.building_type,
            "design_stage": row.design_stage,
            "height_m": row.height_m,
            "floors": row.floors,
            "fire_rating": row.fire_rating or "",
            "sprinkler": row.sprinkler or "",
            "conditions": row.conditions or {},
            "item_count": item_count,
        }

    def update_project(self, project_id: str, payload: dict) -> dict | None:
        """更新项目基本信息。

        允许补录耐火等级、自动灭火系统等后来才确定的属性 —— 设计阶段
        这些信息往往后补，不该要求重建项目。
        """
        with self._session_factory() as session:
            row = session.get(Project, project_id)
            if row is None:
                return None
            for field in ("name", "code", "city", "building_type", "design_stage",
                          "fire_rating", "sprinkler"):
                if field in payload and payload[field] is not None:
                    setattr(row, field, payload[field])
            for field in ("height_m", "floors"):
                if field in payload:
                    setattr(row, field, payload[field])
            session.commit()
            count = session.scalar(
                sa.select(sa.func.count()).select_from(CheckItem)
                .where(CheckItem.project_id == project_id)
            ) or 0
            return self._project_dict(row, int(count))

    def list_projects(self) -> list[dict]:
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(Project).order_by(Project.created_at.desc())
            ).all()
            counts = dict(session.execute(
                sa.select(CheckItem.project_id, sa.func.count())
                .group_by(CheckItem.project_id)
            ).all())
            return [self._project_dict(r, counts.get(r.id, 0)) for r in rows]

    def get_project(self, project_id: str) -> dict | None:
        with self._session_factory() as session:
            row = session.get(Project, project_id)
            if row is None:
                return None
            count = session.scalar(
                sa.select(sa.func.count()).select_from(CheckItem)
                .where(CheckItem.project_id == project_id)
            ) or 0
            return self._project_dict(row, int(count))

    def update_project_conditions(self, project_id: str, conditions: dict) -> bool:
        with self._session_factory() as session:
            row = session.get(Project, project_id)
            if row is None:
                return False
            merged = dict(row.conditions or {})
            merged.update(conditions)
            row.conditions = merged
            session.commit()
            return True

    def delete_project(self, project_id: str) -> bool:
        with self._session_factory() as session:
            row = session.get(Project, project_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    # ---------------------------------------------------------------- 核查清单
    def build_check_report(self, project_id: str) -> dict | None:
        """组装核查清单的报告数据（Word / PDF 导出共用）。

        历史数据里 standard_name 存的是内部主键，新数据存规范名称，
        所以这里两种都试：先按 id 查，再按名称查，最后退回条文 id 前缀。
        目标是报告里永远不出现 std-xxxx 这种对人无意义的字符串。
        """
        project = self.get_project(project_id)
        if project is None:
            return None

        by_id = self._standard_index()
        by_name = {v["name"]: v for v in by_id.values() if v.get("name")}

        items = []
        counts = {"answered": 0, "partial": 0, "gap": 0}
        for i, it in enumerate(self.list_check_items(project_id), start=1):
            label = by_id.get(it["standard_name"]) or by_name.get(it["standard_name"])
            if label is None and it.get("clause_id"):
                label = by_id.get(str(it["clause_id"]).split(":", 1)[0])
            label = label or {"code": "", "name": it.get("standard_name") or ""}
            verdict = it.get("verdict") or ""
            if verdict in counts:
                counts[verdict] += 1
            items.append({
                "index": i,
                "question": it["question"],
                "verdict": verdict,
                "clause_no": it["clause_no"],
                "page": it["page"],
                "standard_code": label["code"],
                "standard_name": label["name"],
                "snippet": it["snippet"],
                "note": it.get("note") or "",
            })

        return {
            "title": "设计合规核查清单",
            "project": project,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "summary": {"total": len(items), **counts},
            "items": items,
        }

    def list_check_items(self, project_id: str) -> list[dict]:
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(CheckItem)
                .where(CheckItem.project_id == project_id)
                .order_by(CheckItem.created_at.desc())
            ).all()
            return [
                {
                    "id": r.id,
                    "question": r.question,
                    "domain_key": r.domain_key,
                    "verdict": r.verdict,
                    "clause_id": r.clause_id,
                    "clause_no": r.clause_no,
                    "standard_name": r.standard_name,
                    "page": r.page,
                    "snippet": r.snippet,
                    "note": r.note,
                }
                for r in rows
            ]

    def add_check_item(self, project_id: str, payload: dict) -> dict | None:
        """加入核查清单。同一问题 + 同一条文只保留一条。

        为什么必须去重
        --------------
        实测问题：对同一问题连点「逐条判定」三次，清单里出现三条一模一样的
        「电梯 / 第 5.4.1 条」。用户无法分辨哪些是自己确认过的，
        清单也就失去了「已核对结论」的含义。

        ask() 里原先有去重，但前端逐条判定走的是这个接口，绕过了它 ——
        去重规则放在两个入口各写一遍必然会漏，所以统一放在这里。

        判重键：(项目, 问题, 条号)
          · 同一问题针对不同条文，应当各保留一条（都是有效结论）
          · 同一条文被不同问题命中，也应当各保留（问题的语境不同）
        重复时不新增，而是更新判定状态与摘要 —— 用户重新判定一次，
        可能是补充了条件让结论从「待补」变成「可给出结论」。
        """
        with self._session_factory() as session:
            if session.get(Project, project_id) is None:
                return None

            question = payload.get("question", "")[:500]
            clause_no = payload.get("clause_no", "")

            existing = session.scalars(
                sa.select(CheckItem).where(
                    CheckItem.project_id == project_id,
                    CheckItem.question == question,
                    CheckItem.clause_no == clause_no,
                )
            ).first()

            if existing is not None:
                # 更新为最新判定结果，不新增行
                existing.verdict = payload.get("verdict", existing.verdict)
                existing.domain_key = payload.get("domain_key", existing.domain_key)
                existing.clause_id = payload.get("clause_id", existing.clause_id)
                existing.standard_name = payload.get("standard_name",
                                                     existing.standard_name)
                existing.page = payload.get("page", existing.page)
                existing.snippet = payload.get("snippet", existing.snippet)
                if payload.get("note"):
                    existing.note = payload["note"]
                session.commit()
                return {"id": existing.id, "updated": True}

            row = CheckItem(
                id=_new_id("item"),
                project_id=project_id,
                question=question,
                domain_key=payload.get("domain_key", ""),
                verdict=payload.get("verdict", "answered"),
                clause_id=payload.get("clause_id", ""),
                clause_no=clause_no,
                standard_name=payload.get("standard_name", ""),
                page=payload.get("page"),
                snippet=payload.get("snippet", ""),
                note=payload.get("note", ""),
            )
            session.add(row)
            session.commit()
            return {"id": row.id, "updated": False}

    def delete_check_item(self, item_id: str) -> bool:
        with self._session_factory() as session:
            row = session.get(CheckItem, item_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    # ---------------------------------------------------------------- 条件预设
    def save_preset(self, name: str, domain_key: str, conditions: dict) -> dict:
        """保存条件预设。

        同名同域视为「更新」而非「新增」：否则用户多点几次保存按钮，
        界面上就会堆出一串同名预设，无法分辨哪条是最新的。
        """
        with self._session_factory() as session:
            existing = session.scalars(
                sa.select(ConditionPreset).where(
                    ConditionPreset.name == name,
                    ConditionPreset.domain_key == domain_key,
                )
            ).first()
            if existing is not None:
                existing.conditions = conditions
                session.commit()
                return {
                    "id": existing.id, "name": existing.name,
                    "domain_key": existing.domain_key,
                    "conditions": existing.conditions or {},
                    "updated": True,
                }

            pid = _new_id("preset")
            row = ConditionPreset(
                id=pid, name=name, domain_key=domain_key, conditions=conditions,
            )
            session.add(row)
            session.commit()
            return {"id": pid, "name": name, "domain_key": domain_key,
                    "conditions": conditions, "updated": False}

    def list_presets(self, domain_key: str | None = None) -> list[dict]:
        with self._session_factory() as session:
            stmt = sa.select(ConditionPreset).order_by(ConditionPreset.created_at.desc())
            if domain_key:
                stmt = stmt.where(ConditionPreset.domain_key == domain_key)
            rows = session.scalars(stmt).all()
            return [
                {"id": r.id, "name": r.name, "domain_key": r.domain_key,
                 "conditions": r.conditions or {}}
                for r in rows
            ]

    def delete_preset(self, preset_id: str) -> bool:
        with self._session_factory() as session:
            row = session.get(ConditionPreset, preset_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    # ---------------------------------------------------------------- 缺口
    def list_gaps(self, include_resolved: bool = False) -> list[dict]:
        with self._session_factory() as session:
            stmt = sa.select(Gap).order_by(Gap.created_at.desc())
            if not include_resolved:
                stmt = stmt.where(Gap.resolved.is_(False))
            rows = session.scalars(stmt).all()
            return [
                {"id": r.id, "question": r.question, "domain_key": r.domain_key,
                 "hint": r.hint, "resolved": r.resolved}
                for r in rows
            ]

    def resolve_gap(self, gap_id: str) -> bool:
        with self._session_factory() as session:
            row = session.get(Gap, gap_id)
            if row is None:
                return False
            row.resolved = True
            session.commit()
            return True

    # ---------------------------------------------------------------- 概览
    def overview(self) -> dict:
        with self._session_factory() as session:
            standards = session.scalar(sa.select(sa.func.count()).select_from(Standard)) or 0
            ready = session.scalar(
                sa.select(sa.func.count()).select_from(Standard)
                .where(Standard.content_status == "ready")
            ) or 0
            projects = session.scalar(sa.select(sa.func.count()).select_from(Project)) or 0
            items = session.scalar(sa.select(sa.func.count()).select_from(CheckItem)) or 0
            gaps = session.scalar(
                sa.select(sa.func.count()).select_from(Gap)
                .where(Gap.resolved.is_(False))
            ) or 0
        return {
            "standards": int(standards),
            "standards_ready": int(ready),
            "projects": int(projects),
            "check_items": int(items),
            "open_gaps": int(gaps),
            "index": self.index_stats,
        }