"""从公开来源抓取规范条文原文，结构化保存。

为什么需要这个脚本
------------------
原先的演示数据（make_demo_pdfs.py）是「依据公开条文改写整理」的，实测对照
真实原文后发现条号与内容对不上 —— 例如我写的 2.1.1「坡道坡度 1/12」，
真实原文是「应提供连贯的无障碍通行流线」，讲的根本不是坡度。

对一套以「结论可核对」为卖点的系统，条文本身不能是编的。
本脚本改为抓取真实原文，输出结构化 JSON，再由 build_pdfs_from_json.py
生成 PDF 供入库。

数据来源
--------
soujianzhu.cn（搜建筑网）的规范正文页，含条文说明。
该站有基础反爬（真人验证），需带 Referer 头访问详情页。

合规说明
--------
· 抓取的是公开可读的规范正文，仅用于课程设计演示
· 不打包分发原始抓取页，只保留结构化条文
· 正式使用应导入住房和城乡建设部发布的规范原件
"""

from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

BASE = "https://www.soujianzhu.cn"
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": BASE + "/",
}

# 已知可用的规范页面（id 来自站内链接，非猜测）
SOURCES = {
    "GB 55019-2021": {
        "id": 508,
        "name": "建筑与市政工程无障碍通用规范",
        "level": "国家",
    },
    "GB 50352-2019": {
        "id": 386,
        "name": "民用建筑设计统一标准",
        "level": "国家",
    },
}

# 条号：x.y 或 x.y.z，后接空格与正文
_CLAUSE = re.compile(r"^(\d+\.\d+(?:\.\d+)?)\s+(\S.{0,2000}?)$", re.S)
# 条文说明标记
_EXPLAIN_MARK = "展开条文说明"


@dataclass
class Clause:
    """一条条文。"""

    no: str
    text: str
    explanation: str = ""      # 条文说明（原文里的「展开条文说明」内容）
    chapter: str = ""          # 所属章标题


@dataclass
class Standard:
    code: str
    name: str
    level: str
    source_url: str
    clauses: list[Clause] = field(default_factory=list)
    chapter_count: int = 0
    with_explanation: int = 0

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "level": self.level,
            "source_url": self.source_url,
            "chapter_count": self.chapter_count,
            "with_explanation": self.with_explanation,
            "clause_count": len(self.clauses),
            "clauses": [asdict(c) for c in self.clauses],
        }


def fetch_page(client: httpx.Client, sid: int) -> tuple[str, str]:
    """取规范页，返回 (标题, 正文文本)。

    先访问首页建立会话与 Referer，再取详情页 —— 否则会落到真人验证页。
    """
    client.get(BASE + "/")
    r = client.get(f"{BASE}/NormAndRules/NormContent.aspx?id={sid}")
    r.raise_for_status()
    html = r.content.decode(r.charset_encoding or "utf-8", errors="replace")
    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""
    if "真人验证" in title:
        raise RuntimeError(
            f"被反爬拦截（id={sid}）。确认请求头带有 Referer 且先访问过首页。"
        )
    return title, soup.get_text("\n", strip=True)


def parse_clauses(text: str) -> tuple[list[Clause], int]:
    """把整页文本解析成条文列表。

    页面结构大致是：
        1.0.1 为保障…制定本规范。
        ▼ 展开条文说明
        1.0.1 本条为本规范的编制目的。
        1.0.2 新建、改建…

    即「条号 + 正文」与「条号 + 说明」交替出现。
    判断依据：同一条号第二次出现时视为条文说明。
    """
    lines = [ln.strip() for ln in text.splitlines()]
    clauses: list[Clause] = []
    by_no: dict[str, Clause] = {}
    current: Clause | None = None
    last_chapter = ""
    chapters: set[str] = set()

    i = 0
    while i < len(lines):
        line = lines[i]
        if not line:
            i += 1
            continue

        # 章标题：形如「2 基本规定」或「2.1 一般规定」
        m_ch = re.match(r"^(\d+(?:\.\d+)?)\s+([\u4e00-\u9fff][^\n]{2,30})$", line)
        if m_ch and "." not in m_ch.group(1):
            last_chapter = line[:40]
            chapters.add(m_ch.group(1))
            i += 1
            continue

        # 条文说明标记：下一行的同条号内容归入说明
        if line.startswith(_EXPLAIN_MARK):
            i += 1
            continue

        m = _CLAUSE.match(line)
        if m:
            no, body = m.group(1), m.group(2).strip()
            # 说明标记紧随其后
            is_explanation = (
                i > 0 and _EXPLAIN_MARK in lines[i - 1]
            ) or (no in by_no and len(body) > 0)

            if is_explanation and no in by_no:
                existing = by_no[no]
                if existing.explanation:
                    existing.explanation += " " + body
                else:
                    existing.explanation = body
            else:
                clause = Clause(no=no, text=body, chapter=last_chapter)
                clauses.append(clause)
                by_no.setdefault(no, clause)
            i += 1
            continue

        # 续行：并入当前条（说明或正文）
        if current is not None and len(line) > 4:
            current.text += line
        i += 1

    return clauses, len(chapters)


def clean(text: str) -> str:
    """清理网页噪声：多余空白、版权声明、导航文字。"""
    text = re.sub(r"[ \t]+", " ", text)
    noise = (
        "搜建筑", "版权所有", "冀ICP备", "冀公网安备", "扫码", "微信",
        "上一篇", "下一篇", "相关阅读", "热门推荐", "免责声明",
    )
    lines = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if any(n in s for n in noise):
            continue
        lines.append(s)
    return "\n".join(lines)


def scrape_one(client: httpx.Client, code: str, meta: dict) -> Standard:
    sid = meta["id"]
    url = f"{BASE}/NormAndRules/NormContent.aspx?id={sid}"
    title, text = fetch_page(client, sid)
    print(f"  抓取 {code}: {title[:50]}  ({len(text)} 字)")

    text = clean(text)
    # 去掉页首的书名与编号行，避免被当成条文
    clauses, chapters = parse_clauses(text)

    # 过滤明显不是条文的（如表格里的 0.130 这类数字）
    def looks_real(c: Clause) -> bool:
        if len(c.text) < 8:
            return False
        # 条号首段应为 1-9
        head = c.no.split(".")[0]
        return head.isdigit() and 1 <= int(head) <= 20

    before = len(clauses)
    clauses = [c for c in clauses if looks_real(c)]

    std = Standard(
        code=code,
        name=meta["name"],
        level=meta.get("level", "国家"),
        source_url=url,
        clauses=clauses,
        chapter_count=chapters,
        with_explanation=sum(1 for c in clauses if c.explanation),
    )
    print(
        f"    解析条文 {len(clauses)} 条（过滤 {before - len(clauses)} 条噪声），"
        f"含说明 {std.with_explanation} 条，章 {chapters} 个"
    )
    return std


def main(out_path: str = "data/standards/real_clauses.json") -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    results = []
    with httpx.Client(headers=UA, timeout=45, follow_redirects=True) as client:
        for code, meta in SOURCES.items():
            try:
                std = scrape_one(client, code, meta)
                results.append(std)
            except Exception as exc:
                print(f"  [失败] {code}: {exc}")
            time.sleep(1.5)   # 站点友好

    if not results:
        print("没有任何规范抓取成功")
        return 1

    payload = {
        "source": "soujianzhu.cn",
        "note": "公开可读的规范正文，仅用于课程设计演示；正式使用应导入官方原件",
        "standards": [s.to_dict() for s in results],
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    total = sum(len(s.clauses) for s in results)
    print(f"\n已写入 {target}：{len(results)} 部规范，共 {total} 条条文")
    return 0


if __name__ == "__main__":
    sys.exit(main())
