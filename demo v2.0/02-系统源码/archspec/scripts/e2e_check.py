"""端到端验收脚本：按业务闭环顺序验证一遍。

不依赖浏览器，直接打 HTTP 接口 —— 这样测试结果可复现，
也能在答辩现场用一条命令证明系统真的能跑通闭环。
"""

from __future__ import annotations

import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8010"

# 导出接口返回的是二进制，需要单独记录 Content-Type 供断言使用
last_ctype = [""]


def req(method: str, path: str, body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(r) as resp:
        return json.loads(resp.read().decode())


def raw_report(project_id: str, fmt: str) -> bytes:
    r = urllib.request.Request(f"{BASE}/api/projects/{project_id}/report?format={fmt}")
    with urllib.request.urlopen(r) as resp:
        last_ctype[0] = resp.headers.get("Content-Type", "")
        return resp.read()


def extract_text(fmt: str, data: bytes) -> str:
    """把导出的文件读回纯文本，这样才能核对内容真的进去了而不是只有个空壳。"""
    if fmt == "pdf":
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as d:
            return "".join(p.get_text() for p in d)

    import io

    import docx

    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.extend(c.text for c in row.cells)
    return "\n".join(parts)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    failures: list[str] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        mark = "PASS" if cond else "FAIL"
        print(f"  [{mark}] {name}" + (f"  {detail}" if detail else ""))
        if not cond:
            failures.append(name)

    # ---- 1. 新建项目
    print("=== 1. 项目条件录入 ===")
    project = req("POST", "/api/projects", {
        "name": "某办公楼方案设计", "code": "PRJ-2026-001", "city": "贵阳",
        "building_type": "办公建筑", "design_stage": "方案设计",
        "height_m": 45.5, "floors": 12,
    })
    pid = project["id"]
    check("项目创建成功", bool(pid), f"id={pid}")

    # ---- 2. 检索
    print("\n=== 2. 混合检索定位 ===")
    result = req("POST", "/api/search", {"query": "疏散楼梯净宽", "top_k": 3})
    check("检索命中条文", result["count"] > 0, f"{result['count']} 条")
    top = result["hits"][0]
    check("首条为 5.5.2", top["clause_no"] == "5.5.2", f"第{top['clause_no']}条")
    check("带页码可溯源", top["page"] >= 1, f"原页 {top['page']}")
    check("给出排序依据", "位" in top["explain"], top["explain"])
    print(f"       条文：{top['text'][:46]}...")

    # ---- 3. 原页核对（条文含出处）
    print("\n=== 3. 原页核对 ===")
    check("结果含规范标识", bool(top["standard_id"]), top["standard_id"])
    printed = {h["clause_no"] for h in result["hits"]}
    check("无假条号", "0.85" not in printed, f"条号集合={sorted(printed)}")

    # ---- 4. 条件化判定：partial
    print("\n=== 4. 条件化判定（条件不全）===")
    ask1 = req("POST", "/api/ask", {
        "question": "疏散楼梯的最小净宽是多少", "conditions": {},
        "top_k": 1, "project_id": pid,
    })
    j1 = ask1["judgment"]
    check("判定为 partial", j1["verdict"] == "partial", j1["verdict"])
    check("识别条件域", j1["domain"] == "evacuation", str(j1["domain_name"]))
    # 域内需 4 项条件，项目已录「建筑类型」的那 1 项由自动带入补齐，故缺失只剩 3 项
    missing_labels = [f["label"] for f in j1["missing_fields"]]
    check("列出缺失条件", len(missing_labels) == 3 and "建筑类型" not in missing_labels,
          str(missing_labels))
    check("缺失项转为待办", len(j1["next_actions"]) >= 2)

    # ---- 5. 条件化判定：answered
    print("\n=== 5. 条件化判定（条件齐备）===")
    full = {"building_use": "办公建筑", "fire_rating": "一级",
            "position": "地上", "sprinkler": "设有"}
    ask2 = req("POST", "/api/ask", {
        "question": "疏散楼梯的最小净宽是多少", "conditions": full,
        "top_k": 1, "project_id": pid,
    })
    j2 = ask2["judgment"]
    check("判定为 answered", j2["verdict"] == "answered", j2["verdict"])
    check("允许给出结论", j2["can_conclude"] is True)
    print(f"       {j2['message']}")

    # ---- 6. 拒答：gap
    print("\n=== 6. 证据缺口（拒答）===")
    ask3 = req("POST", "/api/ask", {
        "question": "窗地面积比是多少", "conditions": {},
        "top_k": 1, "project_id": pid,
    })
    j3 = ask3["judgment"]
    check("判定为 gap", j3["verdict"] == "gap", j3["verdict"])
    check("不给出结论", j3["can_conclude"] is False)
    check("命中数为零", len(ask3["hits"]) == 0)
    print(f"       {j3['message'][:60]}...")

    # ---- 7. 无关问题也拒答
    ask4 = req("POST", "/api/ask", {
        "question": "今天天气怎么样", "conditions": {}, "top_k": 1,
    })
    check("无关问题也拒答", ask4["judgment"]["verdict"] == "gap")

    # ---- 8. 闭环回流
    print("\n=== 8. 闭环回流 ===")
    items = req("GET", f"/api/projects/{pid}/items")["items"]
    check("核查清单回流项目", len(items) > 0, f"{len(items)} 条")
    if items:
        it = items[0]
        check("条目带回条号与页码", bool(it["clause_no"]) and it["page"] >= 1,
              f"第{it['clause_no']}条 p{it['page']}")

    gaps = req("GET", "/api/gaps")["items"]
    check("缺口已记录", len(gaps) > 0, f"{len(gaps)} 条")

    preset = req("POST", "/api/presets", {
        "name": "办公楼标准条件", "domain_key": "evacuation", "conditions": full,
    })
    presets = req("GET", "/api/presets?domain_key=evacuation")["items"]
    check("条件预设可复用", len(presets) > 0, preset["name"])

    # ---- 9. 条号精确匹配
    print("\n=== 9. 条号精确匹配 ===")
    exact = req("POST", "/api/search", {"query": "第 5.5.2 条", "top_k": 3})
    check("精确命中排首位", exact["hits"][0]["clause_no"] == "5.5.2",
          exact["hits"][0]["explain"])
    check("精确匹配不混入假条号",
          all(h["clause_no"].count(".") >= 2 for h in exact["hits"]),
          str([h["clause_no"] for h in exact["hits"]]))

    # ---- 10. 自然语言检索（查询理解）
    print("\n=== 10. 自然语言检索（关键词提取） ===")
    nl = "坐轮椅上不去台阶怎么办"
    plan = req("POST", "/api/keywords", {"query": nl})
    terms = [t["term"] for t in plan["terms"]]
    check("提取到规范术语", "无障碍坡道" in terms, str(terms))
    check("术语带来源标注", all(t["source"] for t in plan["terms"]),
          plan["terms"][0]["source"])

    raw = req("POST", "/api/search", {"query": nl, "top_k": 5})
    check("原文问法确实召不回", raw["count"] == 0, f"{raw['count']} 条")

    exp = req("POST", "/api/search", {"query": nl, "top_k": 5, "extra_terms": terms})
    check("换规范术语后召回", exp["count"] > 0, f"{exp['count']} 条")
    check("命中的是无障碍条文", "无障碍" in exp["hits"][0]["text"],
          f"第{exp['hits'][0]['clause_no']}条")

    ask_nl = req("POST", "/api/ask", {
        "question": nl, "conditions": {}, "top_k": 3, "persist": False,
        "extra_terms": terms,
    })
    check("归入无障碍条件域", ask_nl["judgment"]["domain"] == "barrier_free",
          str(ask_nl["judgment"]["domain_name"]))
    check("不再误判为缺口", ask_nl["judgment"]["verdict"] != "gap",
          ask_nl["judgment"]["verdict"])

    # 拒答底线：提取到术语不等于有正文，库里没有采光条文就该继续落缺口
    dark_plan = req("POST", "/api/keywords", {"query": "房间太暗"})
    dark_terms = [t["term"] for t in dark_plan["terms"]]
    dark = req("POST", "/api/ask", {
        "question": "房间太暗", "conditions": {}, "persist": False,
        "extra_terms": dark_terms,
    })
    check("提取不削弱拒答", dark["judgment"]["verdict"] == "gap",
          f"{dark['judgment']['verdict']} / {dark_terms}")

    # ---- 12. 报告导出（交付物形态）
    print("\n=== 12. 核查清单导出 Word / PDF ===")
    for fmt, magic, mime in (("docx", b"PK", "wordprocessingml"),
                             ("pdf", b"%PDF", "application/pdf")):
        raw = raw_report(pid, fmt)
        check(f"{fmt} 返回可打开的文件", raw[:len(magic)] == magic,
              f"{len(raw)} bytes")
        ctype = last_ctype[0]
        check(f"{fmt} Content-Type 正确", mime in ctype, ctype)
        text = extract_text(fmt, raw)
        check(f"{fmt} 含项目信息头", "某办公楼方案设计" in text, "项目名称")
        check(f"{fmt} 含判定状态", "可给出结论" in text)
        check(f"{fmt} 含条号与页码", "第 5.5.2 条" in text and "原页 2" in text)
        check(f"{fmt} 含规范编号而非内部 id",
              "GB 50352-2019" in text and "std-" not in text)

    # ---- 13. 概览
    print("\n=== 13. 系统概览 ===")
    ov = req("GET", "/api/overview")
    print("       " + json.dumps(ov, ensure_ascii=False))
    check("索引有条文", ov["index"]["clauses"] >= 18, str(ov["index"]["clauses"]))

    # ---- 汇总
    print("\n" + "=" * 56)
    if failures:
        print(f"失败 {len(failures)} 项：")
        for f in failures:
            print("  -", f)
        return 1
    print("全部通过 —— 业务闭环端到端可用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
