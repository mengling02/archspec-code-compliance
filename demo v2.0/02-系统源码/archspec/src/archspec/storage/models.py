"""数据模型：项目条件、规范题录、条文、核查清单、查阅记录。

设计要点
--------
1. 条文表存页码与文档标识，保证每条结果都能回溯到原 PDF 页 —— 这是
   「可核对」的物理基础，不是展示层拼出来的。
2. 核查清单（check_item）外键指向项目与条文：判定结论回挂项目，
   形成可复用资产，这是业务闭环的回流点之一。
3. 条件预设（condition_preset）独立成表：同类项目可复用一套条件，
   第二个回流点。
4. 缺口（gap）单独记录：检索不到条文时落库，驱动后续补全正文，
   第三个回流点。
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _now() -> dt.datetime:
    return dt.datetime.now()


# ---------------------------------------------------------------- 规范题录
class Standard(Base):
    """规范题录：一本书的元信息。

    正文是否存在用 content_status 表达，使「题录已登记但正文未入库」
    成为一种合法状态 —— 这正是缺口机制要处理的情形。
    """

    __tablename__ = "standard"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    code: Mapped[str] = mapped_column(sa.String(64), index=True)      # 如 GB 50352-2019
    name: Mapped[str] = mapped_column(sa.String(255))
    level: Mapped[str] = mapped_column(sa.String(32), default="国家")  # 国家/行业/地方
    # 正文状态：ready 已切块可检索 / missing 仅题录 / processing 处理中
    content_status: Mapped[str] = mapped_column(sa.String(32), default="missing")
    clause_count: Mapped[int] = mapped_column(sa.Integer, default=0)
    page_count: Mapped[int] = mapped_column(sa.Integer, default=0)
    source_path: Mapped[str] = mapped_column(sa.String(512), default="")
    note: Mapped[str] = mapped_column(sa.Text, default="")
    # 强制性条文情况（来自公告解析）：
    #   mandatory_kind: full 全文强制 / listed 指定条号 / none 无强条信息
    mandatory_kind: Mapped[str] = mapped_column(sa.String(16), default="none")
    mandatory_count: Mapped[int] = mapped_column(sa.Integer, default=0)
    mandatory_note: Mapped[str] = mapped_column(sa.Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(default=_now)

    clauses: Mapped[list["ClauseRow"]] = relationship(
        back_populates="standard", cascade="all, delete-orphan"
    )


class ClauseRow(Base):
    """条文：以「条」为最小检索单元，带页码。"""

    __tablename__ = "clause"

    id: Mapped[str] = mapped_column(sa.String(128), primary_key=True)
    standard_id: Mapped[str] = mapped_column(
        sa.ForeignKey("standard.id", ondelete="CASCADE"), index=True
    )
    clause_no: Mapped[str] = mapped_column(sa.String(64), index=True)
    title: Mapped[str] = mapped_column(sa.String(255), default="")   # 章节标题
    text: Mapped[str] = mapped_column(sa.Text)
    # 附属文本。真实入库路径（import_real_standards）存的是「条文说明」，
    # 规整文本路径（chunker）存的是「注/图/表」附注。两者都是「不混入正文、
    # 但随条文返回供核对」的补充材料，共用一列。
    annex: Mapped[str] = mapped_column(sa.Text, default="")
    page: Mapped[int] = mapped_column(sa.Integer)
    # 是否强制性条文。由公告解析得出（见 clauses/mandatory.py），
    # 不依赖 PDF 字体信息 —— 实测这批 OCR 版 PDF 的文本层全是同一字体，
    # 读 span["flags"] 拿不到 bold 标记。
    is_mandatory: Mapped[bool] = mapped_column(sa.Boolean, default=False, index=True)
    # 正文只写「按附表 X 执行」，真正数值在表格里。
    # 系统不解析表格，因此标记出来让界面提示「需人工查表」，
    # 并给出附表编号 —— 比返回一句「按附表 4 执行」有用。
    needs_table: Mapped[bool] = mapped_column(sa.Boolean, default=False, index=True)
    annex_refs: Mapped[str] = mapped_column(sa.String(255), default="")  # 附表编号，逗号分隔
    # 附表内容的结构化还原（JSON）。开题报告承诺的「表格还原」落在这一列：
    # [{page, ref, title, header:[...], rows:[[...]], row_count, col_count}]
    # 存 JSON 而不是拆表，因为表格结构随规范而异，拆成固定表反而存不下。
    table_data: Mapped[str] = mapped_column(sa.Text, default="")
    needs_review: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    review_reason: Mapped[str] = mapped_column(sa.String(255), default="")

    standard: Mapped[Standard] = relationship(back_populates="clauses")


# ---------------------------------------------------------------- 项目
class Project(Base):
    """设计项目：闭环的起点，条件常驻可见。"""

    __tablename__ = "project"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(255))
    code: Mapped[str] = mapped_column(sa.String(64), default="")
    city: Mapped[str] = mapped_column(sa.String(64), default="")
    building_type: Mapped[str] = mapped_column(sa.String(64), default="")
    design_stage: Mapped[str] = mapped_column(sa.String(64), default="")
    height_m: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    floors: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    # 以下两项原本只在条件区手填，导致每个疏散类问题都要重选一遍。
    # 它们属于项目的固有属性（同一栋楼不会变），应当录在项目上。
    fire_rating: Mapped[str] = mapped_column(sa.String(32), default="")
    sprinkler: Mapped[str] = mapped_column(sa.String(32), default="")
    # 条件以 JSON 存放：条件域可扩展，不必改表结构
    conditions: Mapped[dict] = mapped_column(sa.JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(default=_now)

    items: Mapped[list["CheckItem"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ConditionPreset(Base):
    """条件预设：同类项目复用一套条件（闭环回流点之二）。"""

    __tablename__ = "condition_preset"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(128))
    domain_key: Mapped[str] = mapped_column(sa.String(64), index=True)
    conditions: Mapped[dict] = mapped_column(sa.JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(default=_now)


class CheckItem(Base):
    """核查清单条目：判定结论回挂项目（闭环回流点之一）。"""

    __tablename__ = "check_item"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        sa.ForeignKey("project.id", ondelete="CASCADE"), index=True
    )
    question: Mapped[str] = mapped_column(sa.Text)
    domain_key: Mapped[str] = mapped_column(sa.String(64), default="")
    verdict: Mapped[str] = mapped_column(sa.String(32))       # answered/partial/gap
    clause_id: Mapped[str] = mapped_column(sa.String(128), default="")
    clause_no: Mapped[str] = mapped_column(sa.String(64), default="")
    standard_name: Mapped[str] = mapped_column(sa.String(255), default="")
    page: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    snippet: Mapped[str] = mapped_column(sa.Text, default="")
    note: Mapped[str] = mapped_column(sa.Text, default="")
    created_at: Mapped[dt.datetime] = mapped_column(default=_now)

    project: Mapped[Project] = relationship(back_populates="items")


class Gap(Base):
    """缺口记录：检索不到条文时落库（闭环回流点之三）。

    有了这张表，「查不到」不再是死路：它会变成一条待办，
    提示去补哪本规范的正文，补完后同一问题即可回答。
    """

    __tablename__ = "gap"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    question: Mapped[str] = mapped_column(sa.Text)
    domain_key: Mapped[str] = mapped_column(sa.String(64), default="")
    hint: Mapped[str] = mapped_column(sa.Text, default="")
    resolved: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(default=_now)


class SearchLog(Base):
    """检索记录：用于「最近查询」与评测回溯。"""

    __tablename__ = "search_log"

    id: Mapped[int] = mapped_column(sa.Integer, primary_key=True, autoincrement=True)
    query: Mapped[str] = mapped_column(sa.String(512))
    hit_count: Mapped[int] = mapped_column(sa.Integer, default=0)
    verdict: Mapped[str] = mapped_column(sa.String(32), default="")
    created_at: Mapped[dt.datetime] = mapped_column(default=_now, index=True)


# ---------------------------------------------------------------- 引擎与会话
def create_engine(db_path: str | "sa.engine.URL") -> sa.Engine:
    """创建 SQLite 引擎并开启外键约束。"""
    url = f"sqlite+pysqlite:///{db_path}" if isinstance(db_path, str) else db_path
    engine = sa.create_engine(url, future=True)
    # SQLite 默认不启用外键，级联删除不会生效，必须显式打开
    @sa.event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    return engine


def init_schema(engine: sa.Engine) -> None:
    Base.metadata.create_all(engine)
