"""FastAPI 应用：把服务层暴露为 REST 接口。

分层：router（本文件）-> service（业务）-> storage / search / qa（算法与数据）
路由只做参数校验与序列化，不含业务逻辑，便于测试与替换。
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.orm import sessionmaker

from archspec import pageview, report as report_module
from archspec.service import AppService
from archspec.storage.models import create_engine, init_schema

WEB_DIR = Path(__file__).parent / "web"


# ---------------------------------------------------------------- 请求模型
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str = ""
    city: str = ""
    building_type: str = ""
    design_stage: str = ""
    height_m: float | None = None
    floors: int | None = None
    fire_rating: str = ""
    sprinkler: str = ""
    conditions: dict = Field(default_factory=dict)


class ProjectPatch(BaseModel):
    """部分更新：只传要改的字段。"""

    name: str | None = None
    code: str | None = None
    city: str | None = None
    building_type: str | None = None
    design_stage: str | None = None
    height_m: float | None = None
    floors: int | None = None
    fire_rating: str | None = None
    sprinkler: str | None = None


class ConditionsIn(BaseModel):
    conditions: dict = Field(default_factory=dict)


class SearchIn(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=10, ge=1, le=50)
    standard_ids: list[str] | None = None
    # 查询理解提取的规范术语；用户确认后才传，空则等价于原文检索
    extra_terms: list[str] | None = None
    # 传项目 id 时，命中条文按「与项目建筑类型的相关度」重排并打标签
    project_id: str | None = None


class KeywordsIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)


class AskIn(BaseModel):
    question: str = Field(min_length=1)
    conditions: dict = Field(default_factory=dict)
    top_k: int = Field(default=5, ge=1, le=20)
    project_id: str | None = None
    # 为 False 时只判定不写库：界面「查一查」不应污染核查清单
    persist: bool = True
    extra_terms: list[str] | None = None


class StandardIn(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    level: str = "国家"
    note: str = ""


class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    domain_key: str = Field(min_length=1)
    conditions: dict = Field(default_factory=dict)


class CheckItemIn(BaseModel):
    question: str = ""
    domain_key: str = ""
    verdict: str = "answered"
    clause_id: str = ""
    clause_no: str = ""
    standard_name: str = ""
    page: int | None = None
    snippet: str = ""
    note: str = ""


# ---------------------------------------------------------------- 应用工厂
def create_app(db_path: str | None = None) -> FastAPI:
    """构造应用。db_path 为空时用环境变量或临时目录。

    允许注入 db_path 是为了测试可以给每个用例一个独立数据库。
    """
    db_path = db_path or os.getenv(
        "ARCHSPEC_DB",
        str(Path(tempfile.gettempdir()) / "archspec" / "archspec.db"),
    )
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(db_path)
    init_schema(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    service = AppService(session_factory, db_path=db_path)

    app = FastAPI(
        title="建筑规范检索与合规辅助系统",
        version="1.0.0",
        description="条文级检索、原页溯源与条件化合规判定",
    )
    app.state.service = service
    app.state.db_path = db_path

    # ---- 静态资源与首页
    if WEB_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

        @app.middleware("http")
        async def no_cache_static(request, call_next):
            """静态资源禁止缓存。

            实测问题：改动 app.js 后浏览器仍执行旧版本，界面看不出变化，
            误以为功能没生效，浪费大量排查时间。开发与演示阶段
            正确性优先于传输优化，直接禁用缓存。
            """
            response = await call_next(request)
            if request.url.path.startswith("/static/"):
                response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
                response.headers["Pragma"] = "no-cache"
                response.headers["Expires"] = "0"
            return response

    @app.get("/", include_in_schema=False)
    def index():
        index_file = WEB_DIR / "index.html"
        if not index_file.exists():
            return JSONResponse({"detail": "前端未就绪，请访问 /docs"}, status_code=503)
        # 给静态资源加版本参数，避免浏览器缓存旧版本。
        # 实测问题：改动 app.js 后浏览器仍加载缓存副本，界面看不出变化，
        # 让人误以为功能没生效。用文件的 mtime 作版本号即可。
        import time

        def _v(name: str) -> str:
            p = WEB_DIR / name
            try:
                return str(int(p.stat().st_mtime))
            except OSError:
                return "0"

        html = index_file.read_text(encoding="utf-8")
        html = html.replace(
            'href="/static/app.css"', f'href="/static/app.css?v={_v("app.css")}"'
        ).replace(
            'src="/static/app.js"', f'src="/static/app.js?v={_v("app.js")}"'
        )
        from fastapi.responses import HTMLResponse

        return HTMLResponse(
            content=html,
            headers={"Cache-Control": "no-store"},
        )

    # ---- 概览
    @app.get("/api/overview")
    def overview():
        return service.overview()

    # ---- 规范库
    @app.get("/api/standards")
    def list_standards():
        return {"items": service.list_standards()}

    @app.post("/api/standards", status_code=201)
    def register_standard(payload: StandardIn):
        """登记题录但暂无正文。"""
        return service.register_standard(
            code=payload.code, name=payload.name,
            level=payload.level, note=payload.note,
        )

    @app.delete("/api/standards/{standard_id}")
    def delete_standard(standard_id: str):
        if not service.delete_standard(standard_id):
            raise HTTPException(404, "规范不存在")
        return {"deleted": standard_id}

    @app.post("/api/standards/import", status_code=201)
    async def import_pdf(
        file: UploadFile = File(...),
        code: str = Form(default=""),
        name: str = Form(default=""),
        level: str = Form(default="国家"),
    ):
        """上传 TXT / DOCX / PDF 并解析入库，附主题识别建议。

        多格式支持与主题识别见 ingest_documents.py。
        识别结果只作建议返回，题录信息以用户填写/确认为准。
        """
        from archspec.ingest_documents import (
            ALLOWED_SUFFIXES,
            detect_topics,
            parse_document,
        )

        suffix = Path(file.filename or "upload.pdf").suffix or ".pdf"
        if suffix.lower() not in ALLOWED_SUFFIXES:
            raise HTTPException(
                400,
                f"不支持的格式：{suffix}；允许 {', '.join(sorted(ALLOWED_SUFFIXES))}",
            )
        # 上传临时文件放到项目 data 目录下，而不是系统 TEMP。
        # 沙箱环境下系统 TEMP 可能不可写；项目目录一定可写，
        # 且便于失败时排查残留文件。
        upload_dir = Path(os.getenv("ARCHSPEC_DB", "")).parent if os.getenv("ARCHSPEC_DB") else None
        if upload_dir is None or not upload_dir.exists():
            upload_dir = Path(__file__).resolve().parents[2] / "data"
        upload_dir.mkdir(parents=True, exist_ok=True)
        tmp = upload_dir / f"upload-{os.getpid()}{suffix}"
        try:
            tmp.write_bytes(await file.read())
        except PermissionError:
            # 兜底：项目目录也不可写时才退回系统临时目录
            tmp = Path(tempfile.mkdtemp()) / f"upload{suffix}"
            tmp.write_bytes(await file.read())
        try:
            parsed = parse_document(tmp)
            detected = detect_topics(parsed["pages"])
            result = service.import_pdf(
                tmp,
                name=name or "",
                code=code or (detected[0]["value"] if detected
                              and detected[0]["kind"] == "规范编号" else ""),
                level=level or "国家",
                pages=parsed["pages"],
                note=(f"来源格式：{parsed['format']}（{parsed['source']}）"
                      if suffix.lower() != ".pdf" else ""),
            )
            result["detected"] = detected
            result["source_format"] = parsed["format"]
            result["paging"] = parsed["source"]
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            tmp.unlink(missing_ok=True)
        return result

    # ---- 检索
    @app.post("/api/keywords")
    def keywords(payload: KeywordsIn):
        """查询理解：自然语言 -> 规范术语。只改写查询，不生成答案。"""
        return service.extract_keywords(payload.query)

    @app.post("/api/search")
    def search(payload: SearchIn):
        return service.search(payload.query, top_k=payload.top_k,
                              standard_ids=payload.standard_ids,
                              extra_terms=payload.extra_terms,
                              project_id=payload.project_id)

    # ---- 问答判定
    @app.post("/api/ask")
    def ask(payload: AskIn):
        result = service.ask(
            payload.question, payload.conditions,
            top_k=payload.top_k, project_id=payload.project_id,
            persist=payload.persist, extra_terms=payload.extra_terms,
        )
        return result.to_dict()

    # ---- 条件域
    @app.get("/api/domains")
    def domains():
        return {"items": service.domains()}

    @app.get("/api/domains/detect")
    def detect_domain(question: str = Query(min_length=1)):
        domain = service.detect_domain(question)
        if domain is None:
            return {"domain": None}
        return {
            "domain": domain.key,
            "name": domain.name,
            "description": domain.description,
            "fields": [
                {"key": f.key, "label": f.label, "hint": f.hint,
                 "options": list(f.options), "source": f.source}
                for f in domain.fields
            ],
        }

    @app.get("/api/domains/suggest")
    def suggest_conditions(
        question: str = Query(min_length=1),
        project_id: str | None = None,
        extra_terms: str | None = Query(default=None, description="逗号分隔的提取词"),
    ):
        """按问题与项目信息返回条件项，已能从项目带入的直接填好。"""
        terms = [t.strip() for t in (extra_terms or "").split(",") if t.strip()]
        return service.suggest_conditions(question, project_id, terms or None)

    @app.get("/api/standards/suggest")
    def suggest_standards(question: str = Query(min_length=1), limit: int = 3):
        """该问题应由哪些规范规定，区分已入库与缺失。"""
        return service.suggest_standards_for(question, limit=limit)

    # ---- 引用链
    @app.get("/api/clause")
    def get_clause(standard_id: str, clause_no: str):
        """按「规范 + 条号」取条文 —— 引用跳转的落地接口。

        用查询参数而非路径参数：条号形如 2.6.1 含点号，
        放进路径会被部分客户端当作文件扩展名截断。
        """
        row = service.clause_by_no(standard_id, clause_no)
        if row is None:
            raise HTTPException(404, f"未收录第 {clause_no} 条")
        return row

    @app.get("/api/clause/references")
    def get_references(standard_id: str, clause_no: str):
        """单独查询某条条文的引用。"""
        row = service.clause_by_no(standard_id, clause_no)
        if row is None:
            raise HTTPException(404, f"未收录第 {clause_no} 条")
        return service.resolve_references(clause_no, standard_id, row["text"])

    # ---- 项目
    @app.get("/api/projects")
    def list_projects():
        return {"items": service.list_projects()}

    @app.post("/api/projects", status_code=201)
    def create_project(payload: ProjectIn):
        return service.create_project(payload.model_dump())

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str):
        project = service.get_project(project_id)
        if project is None:
            raise HTTPException(404, "项目不存在")
        return project

    @app.patch("/api/projects/{project_id}")
    def update_project(project_id: str, payload: ProjectPatch):
        """更新项目基本信息（含耐火等级、自动灭火系统等后补属性）。"""
        updated = service.update_project(
            project_id, payload.model_dump(exclude_unset=True)
        )
        if updated is None:
            raise HTTPException(404, "项目不存在")
        return updated

    @app.patch("/api/projects/{project_id}/conditions")
    def update_conditions(project_id: str, payload: ConditionsIn):
        if not service.update_project_conditions(project_id, payload.conditions):
            raise HTTPException(404, "项目不存在")
        return {"updated": project_id}

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str):
        if not service.delete_project(project_id):
            raise HTTPException(404, "项目不存在")
        return {"deleted": project_id}

    # ---- 核查清单
    @app.get("/api/projects/{project_id}/items")
    def list_items(project_id: str):
        return {"items": service.list_check_items(project_id)}

    @app.post("/api/projects/{project_id}/items", status_code=201)
    def add_item(project_id: str, payload: CheckItemIn):
        created = service.add_check_item(project_id, payload.model_dump())
        if created is None:
            raise HTTPException(404, "项目不存在")
        return created

    @app.delete("/api/items/{item_id}")
    def delete_item(item_id: str):
        if not service.delete_check_item(item_id):
            raise HTTPException(404, "条目不存在")
        return {"deleted": item_id}

    # ---- 原页核对
    @app.get("/api/clause/page-image")
    def clause_page_image(
        standard_id: str = Query(min_length=1),
        clause_no: str = Query(default=""),
        page: int | None = Query(default=None, ge=1),
    ):
        """把条文所在的原页渲染成 PNG，并高亮该条。

        这是「可核对」承诺的物理兑现：用户点一下就能看到原件，
        而不是拿到一个页码自己去翻 PDF。

        参数
            standard_id: 规范标识
            clause_no: 条号，用于页内定位高亮
            page: 页码；不传时按条号自动查
        """
        std = service.get_standard(standard_id)
        if std is None:
            raise HTTPException(404, "规范不存在")
        if not std.get("source_path"):
            raise HTTPException(
                404, "该规范未记录原件路径，无法渲染原页（仅题录状态）"
            )

        target_page = page
        if target_page is None:
            row = service.clause_by_no(standard_id, clause_no) if clause_no else None
            if row is None:
                raise HTTPException(404, f"未收录第 {clause_no} 条，无法定位页码")
            target_page = row["page"]

        try:
            data = pageview.render_clause_page(
                std["source_path"], target_page, clause_no
            )
        except pageview.PageRenderError as exc:
            raise HTTPException(404, str(exc)) from exc

        return Response(
            content=data,
            media_type="image/png",
            headers={
                # 原页内容不会变，允许缓存；规范重导后由 rebuild 清缓存
                "Cache-Control": "public, max-age=3600",
                "X-Page": str(target_page),
                "X-Standard": std.get("code", ""),
            },
        )

    @app.get("/api/clause/page-info")
    def clause_page_info(standard_id: str = Query(min_length=1)):
        """该规范原件的总页数，供前端做页码边界提示。"""
        std = service.get_standard(standard_id)
        if std is None:
            raise HTTPException(404, "规范不存在")
        return {
            "standard_id": standard_id,
            "code": std.get("code", ""),
            "name": std.get("name", ""),
            "pages": pageview.page_count(std.get("source_path") or ""),
            "has_source": bool(std.get("source_path")),
        }

    @app.get("/api/projects/{project_id}/report")
    def check_report(
        project_id: str,
        format: str = Query(default="docx", pattern="^(docx|pdf)$"),
    ):
        """导出核查清单为 Word / PDF。

        交付物形态很重要：设计院的工作流是出报告，不是交换 Markdown 文本。
        """
        report = service.build_check_report(project_id)
        if report is None:
            raise HTTPException(404, "项目不存在")
        if not report["items"]:
            raise HTTPException(400, "核查清单为空，没有可导出的内容")

        if format == "pdf":
            content, mime, ext = report_module.to_pdf(report), report_module.PDF_MIME, "pdf"
        else:
            content, mime, ext = (
                report_module.to_docx(report), report_module.DOCX_MIME, "docx",
            )

        filename = f"核查清单-{report['project'].get('name') or '项目'}.{ext}"
        # 中文文件名要走 RFC 5987；同时给一个 ASCII 回退名，兼容老客户端
        disposition = (
            f'attachment; filename="checklist.{ext}"; '
            f"filename*=UTF-8''{quote(filename)}"
        )
        return Response(
            content=content,
            media_type=mime,
            headers={"Content-Disposition": disposition},
        )

    # ---- 条件预设
    @app.get("/api/presets")
    def list_presets(domain_key: str | None = None):
        return {"items": service.list_presets(domain_key)}

    @app.post("/api/presets", status_code=201)
    def save_preset(payload: PresetIn):
        return service.save_preset(payload.name, payload.domain_key, payload.conditions)

    @app.delete("/api/presets/{preset_id}")
    def delete_preset(preset_id: str):
        if not service.delete_preset(preset_id):
            raise HTTPException(404, "预设不存在")
        return {"deleted": preset_id}

    # ---- 缺口
    @app.get("/api/gaps")
    def list_gaps(include_resolved: bool = False):
        return {"items": service.list_gaps(include_resolved)}

    @app.post("/api/gaps/{gap_id}/resolve")
    def resolve_gap(gap_id: str):
        if not service.resolve_gap(gap_id):
            raise HTTPException(404, "缺口不存在")
        return {"resolved": gap_id}

    # ---- 索引
    @app.post("/api/index/rebuild")
    def rebuild_index():
        return service.rebuild_index()

    return app


# 供 uvicorn 直接引用
app = create_app()
