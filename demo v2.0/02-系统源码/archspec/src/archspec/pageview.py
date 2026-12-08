"""条文原页渲染：把「第几页」变成「看得见的原页」。

为什么必须有这一层
------------------
系统的主张是「每一条结论都能指到哪本规范、第几条、第几页」。
在补齐本模块之前，这句话只兑现了三分之二：系统能给出页码数字，
但用户要核对原文仍得自己去翻 PDF。

这在答辩与审查场景是硬伤 —— 老师问「你演示一下怎么核对原页」，
只能指着屏幕上的「p45」说「您去翻第 45 页」。页码是索引，
不是证据；能看到的原页才是证据。

本模块把指定条文所在页渲染成图片，并标出该条文在页面上的位置，
使「原页核对」从一句设计口号变成一次点击。

实现要点
--------
1. 渲染用 PyMuPDF，不引入新依赖。
2. 高亮框来自 PDF 的文本搜索：按条号在页内定位，取所有匹配片段的
   外接矩形。找不到时退回整页无高亮 —— 不猜位置，猜错比不标更糟。
3. 输出 PNG，150 dpi。更高 dpi 对屏幕核对无增益，只让响应变慢。
4. 页面缓存：同一页反复查看是常态（对照、复核），
   按 (规范, 页码) 缓存渲染结果，命中即返回，避免重复渲染。
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pymupdf

# 渲染分辨率。150 dpi 在 1080p 屏幕上足以看清小五号字，
# 再高只会让单页 PNG 从 ~200KB 涨到 ~800KB，对核对没有帮助。
RENDER_DPI = 150

# 高亮样式：半透明黄色，压在原文上仍能读清字
HIGHLIGHT_FILL = (1.0, 0.92, 0.35)
HIGHLIGHT_STROKE = (0.85, 0.55, 0.0)
HIGHLIGHT_OPACITY = 0.35

# 页码缓存上限。一本规范正文最多百余页，5 本也就几百页；
# 设 512 页足够，超出按最旧淘汰（简单 FIFO，不必上 LRU）。
_CACHE_MAX = 512
_cache: dict[str, bytes] = {}
_cache_order: list[str] = []


class PageRenderError(RuntimeError):
    """原页渲染失败。调用方应转成 4xx 而不是 500。"""


def _cache_key(pdf_path: str, page: int, clause_no: str) -> str:
    raw = f"{pdf_path}|{page}|{clause_no}|{RENDER_DPI}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _remember(key: str, data: bytes) -> None:
    if key in _cache:
        return
    _cache[key] = data
    _cache_order.append(key)
    while len(_cache_order) > _CACHE_MAX:
        old = _cache_order.pop(0)
        _cache.pop(old, None)


def clear_cache() -> None:
    """清空渲染缓存。规范重新入库后调用，避免显示旧版原页。"""
    _cache.clear()
    _cache_order.clear()


def _locate_clause(page: pymupdf.Page, clause_no: str) -> list[pymupdf.Rect]:
    """在页内定位条文，返回其矩形区域列表。

    先按完整条号找（「5.3.2」），找不到再按宽松写法找（「5 . 3 . 2」）——
    OCR 版 PDF 的条号常带空格，直接按原样搜会漏。

    只取第一个匹配及其后续连续块：一条条文可能跨多行，
    但同一页里通常只有一处出现该条号。找到多处时全部标注，
    因为那多半是条文正文里引用了同号（少见），标出来让人自己判断。
    """
    if not clause_no:
        return []

    import re

    hits: list[pymupdf.Rect] = []

    # ① 原样搜索。规范 PDF 的条号常写成「7. 1. 4」（数字间带空格），
    #    原样搜「7.1.4」必然落空 —— 这是本模块最初高亮不生效的原因。
    hits = list(page.search_for(clause_no))
    if hits:
        return hits

    # ② 按字符逐个定位。
    #
    # PyMuPDF 的 search_for 只做字面匹配，不认「同一视觉文本被拆成多个 span」。
    # 「7. 1. 4」在 PDF 里是 '7.' + '1.' + '4' 三个 span，任何整体字符串都搜不到。
    # 可靠做法：把条号拆成「数字 + 分隔符」，在页内按 span 顺序拼接后匹配，
    # 命中则用这些 span 的并集矩形作为高亮区域。
    parts = [p for p in clause_no.split(".") if p]
    if len(parts) < 2:
        return hits

    # 收集页内所有 span（按阅读顺序）
    spans: list[tuple[str, pymupdf.Rect]] = []
    data = page.get_text("dict")
    for blk in data.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            for sp in ln.get("spans", []):
                txt = sp.get("text", "")
                if txt.strip():
                    spans.append((txt, pymupdf.Rect(sp["bbox"])))

    # 把整页 span 文本拼起来，同时记录每个字符归属的 span 序号，
    # 以便匹配成功后反查矩形。
    flat = ""
    owner: list[int] = []
    for idx, (txt, _r) in enumerate(spans):
        flat += txt
        owner.extend([idx] * len(txt))

    # 构造宽松模式：数字之间允许任意空格/点号/逗号
    pat = re.compile(
        r"\s*[.．,，。]\s*".join(re.escape(p) for p in parts)
    )
    m = pat.search(flat)
    if not m:
        return hits

    # 取匹配区间覆盖的 span 矩形并集
    used = sorted({owner[i] for i in range(m.start(), m.end()) if i < len(owner)})
    if not used:
        return hits

    rect = spans[used[0]][1]
    for i in used[1:]:
        rect |= spans[i][1]

    # 高亮只标条号本身太窄，向下扩展到该条首行正文，
    # 让用户一眼看到「这条是从这里开始的」。
    rect.y1 = max(rect.y1, rect.y0 + 14)
    hits = [rect]
    return hits


def render_clause_page(
    pdf_path: str | Path,
    page: int,
    clause_no: str = "",
    *,
    dpi: int = RENDER_DPI,
) -> bytes:
    """把指定页渲染成 PNG，并高亮该条文。

    参数
        pdf_path: 规范 PDF 路径
        page: 页码（1 起，与数据库 ClauseRow.page 一致）
        clause_no: 条文编号，用于在页内定位高亮；为空则整页渲染
        dpi: 渲染分辨率

    返回
        PNG 字节流

    异常
        PageRenderError: 文件不存在、页码越界、PDF 无法解析
    """
    path = Path(pdf_path)
    if not path.exists():
        raise PageRenderError(f"规范原件不存在：{path.name}")

    key = _cache_key(str(path), page, clause_no)
    cached = _cache.get(key)
    if cached is not None:
        return cached

    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:  # 损坏的 PDF
        raise PageRenderError(f"无法打开规范原件：{exc}") from exc

    try:
        if page < 1 or page > doc.page_count:
            raise PageRenderError(
                f"页码超出范围：第 {page} 页（该文件共 {doc.page_count} 页）"
            )
        pg = doc[page - 1]

        # 先标高亮，再渲染 —— 顺序反了标注不会出现在图上
        rects = _locate_clause(pg, clause_no)
        for rect in rects:
            annot = pg.add_highlight_annot(rect)
            annot.set_colors(stroke=HIGHLIGHT_FILL)
            annot.set_opacity(HIGHLIGHT_OPACITY)
            annot.update()

        zoom = dpi / 72.0
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        data = pix.tobytes("png")
    finally:
        doc.close()

    _remember(key, data)
    return data


def page_count(pdf_path: str | Path) -> int:
    """返回 PDF 总页数。文件不可读时返回 0，由调用方决定如何提示。"""
    path = Path(pdf_path)
    if not path.exists():
        return 0
    try:
        with pymupdf.open(str(path)) as doc:
            return doc.page_count
    except Exception:
        return 0
