"""表格质量判定：区分「可放心渲染」与「须人工查表」。

结论先行（基于对 12 条真实表格的逐格人工核验）
==============================================
这批 PDF 是 OCR 转制版，**12 条表格里 11 条含 OCR 错误**，唯一"干净"的
第 6.14.2 条其实只是一句正文，根本不是表格结构。

典型错误（均为实测样本）：

  · 数字 0 被识别成字母 o/O
        'o. 260'  'O. 150'  '0165'（应 0.165）
  · 数字里混进大写 I
        '0.9OXI.20'（应 0.90X1.20）
  · 数值被塞进说明文字列（列错位）
        '面积大于100000时的其他公共建筑1.0'（1.0 该在第二列）
  · 正文串进表格
        '差不应大于0.01m，且踏步面应采取防滑措施。..'
  · 表头整体识别失败
        header= '类如l' | '设ìt侦川"I:ôl lj.!({Tl'

为什么不自动修正
----------------
把 'o.' 改成 '0.' 是猜。'lOOm' 到底是 100m 还是 10 0m？'0165' 是 0.165
还是 165？猜错就是**伪造数据**，比不显示更危险。
所以这些格子只判不修。

降级策略
--------
任何一处关键错误即整表不可信，界面显示「需人工查表 + 页码」，
而不是把错误数据当结果渲染。这与系统一贯的取舍一致：
读不到就说读不到，不假装读到了。
"""

from __future__ import annotations

import re

# OCR 异体符号 —— 规范正文不会出现
_WEIRD = set("ìôýλþðµ§¶¨©®±÷ŒœŠšŸŽž")

# 明确的乱码标点
_ODD = set("|~`{}<>\\^")

_CJK = re.compile(r"[\u4e00-\u9fff]")

# ---- 关键数字错误（任一命中即整表不可信）----

# 字母 o/O 当数字 0：'o. 260'、'O. 150'、'0.9OXI.20'
_O_AS_ZERO = re.compile(r"(?:^|[\s(Xx×（])[oO]\s*[.．]\s*\d")

# 数字里混进大写 I 或小写 l：'XI.20'、'l0'
_I_AS_ONE = re.compile(r"[Xx×]\s*[lI]\s*[.．]\s*\d|\b[lI]\s*0")

# 说明文字里混进孤立小数：'...其他公共建筑1.0'
_GLUED_NUM = re.compile(r"[\u4e00-\u9fff]\d+[.．]\d+[\u4e00-\u9fff]")

# 纯数字缺小数点：'0165'（连续 4 位且以 0 开头）
_MISSING_DOT = re.compile(r"^0\d{3}$")

# 正文里的量词串进表格：'差不应大于0.01m，且'
_BODY_IN_TABLE = re.compile(r"不应(?:大于|小于|少于|低于|超过).{0,12}\d.{0,4}[，,；;][\u4e00-\u9fff]")

# 数字与单位后紧跟分号 —— 正文串进表格
_NUM_UNIT_GLUE = re.compile(r"\d{2,}[a-zA-Z]{1,2}[；;，,]")


def cell_has_critical_error(cell: str) -> bool:
    """单元格是否含「关键数字错误」—— 有任何一处就整表不可信。"""
    s = (cell or "").strip()
    if not s:
        return False
    for pat in (_O_AS_ZERO, _I_AS_ONE, _GLUED_NUM, _MISSING_DOT,
                _BODY_IN_TABLE, _NUM_UNIT_GLUE):
        if pat.search(s):
            return True
    return False


def cell_has_noise(cell: str) -> bool:
    """单元格是否有 OCR 噪声（异体符号、乱标点、字母夹汉字）。"""
    s = (cell or "").strip()
    if not s:
        return False
    if any(ch in _WEIRD or ch in _ODD for ch in s):
        return True
    # 孤立拉丁字母夹在汉字之间：'类如l'、'设ìt'
    for i, ch in enumerate(s):
        if ch.isascii() and ch.isalpha():
            prev_ch = s[i - 1] if i > 0 else ""
            next_ch = s[i + 1] if i + 1 < len(s) else ""
            if _CJK.match(prev_ch) and _CJK.match(next_ch):
                return True

    # 感叹号/半角括号/竖线在规范表格里不该出现，
    # 出现 2 个以上基本可判 OCR 噪声：'!!(!jJ[、! !创立均匀皮'
    odd_count = sum(1 for ch in s if ch in "![]{}")
    if odd_count >= 2:
        return True

    return False


def row_looks_collapsed(row: list) -> bool:
    """一行里数值全挤在第一列 —— 列结构崩了。

    例：['其他宿舍楼梯O. 270 O. 165宿舍楼梯', '', '']
    """
    cells = [str(c).strip() for c in row]
    filled = [c for c in cells if c]
    if len(filled) != 1 or len(cells) < 2:
        return False
    first = filled[0]
    nums = re.findall(r"\d+(?:[.．]\d+)?", first)
    return len(nums) >= 2 and len(first) > 12


def table_quality(table: dict) -> dict:
    """判断一张表能不能放心展示。

    判定为不可信的条件（任一成立）：
      · 任一单元格含关键数字错误（o/0 混淆、小数点丢失、列错位）
      · 表头半数以上格子有 OCR 噪声
      · 1/3 以上行出现列结构崩塌
      · 噪声格占比 >= 30%
    """
    header_cells = [str(c) for c in (table.get("header") or []) if str(c).strip()]
    body_cells: list[str] = []
    collapsed_rows = 0
    critical_cells = 0

    for row in table.get("rows") or []:
        if row_looks_collapsed(row):
            collapsed_rows += 1
        for c in row:
            if str(c).strip():
                body_cells.append(str(c))

    cells = header_cells + body_cells
    if not cells:
        return {"cells": 0, "garbled": True, "reason": "无内容",
                "bad_ratio": 0.0, "critical_cells": 0, "collapsed_rows": 0}

    # 关键数字错误
    critical_cells = sum(1 for c in cells if cell_has_critical_error(c))

    # 噪声格
    noisy = sum(1 for c in cells if cell_has_noise(c))
    noise_ratio = noisy / len(cells)

    header_bad = bool(header_cells) and (
        sum(1 for c in header_cells if cell_has_noise(c) or cell_has_critical_error(c))
        / len(header_cells) >= 0.5
    )

    total_rows = len(table.get("rows") or [])
    collapsed = total_rows > 0 and collapsed_rows / total_rows >= 1 / 3

    reasons = []
    if critical_cells:
        reasons.append(f"{critical_cells} 处数字识别错误")
    if header_bad:
        reasons.append("表头识别失败")
    if collapsed:
        reasons.append("列结构错位")
    if noise_ratio >= 0.30:
        reasons.append(f"{noisy}/{len(cells)} 格含乱码")

    garbled = bool(reasons)

    return {
        "cells": len(cells),
        "garbled": garbled,
        "bad_ratio": round(noise_ratio, 2),
        "critical_cells": critical_cells,
        "collapsed_rows": collapsed_rows,
        "reason": "；".join(reasons),
    }


def annotate_tables(tables: list[dict]) -> list[dict]:
    """给每张表打质量标记，前端据此决定渲染还是提示人工查表。"""
    out = []
    for t in tables:
        q = table_quality(t)
        out.append({
            **t,
            "garbled": q["garbled"],
            "bad_ratio": q["bad_ratio"],
            "bad_reason": q["reason"],
            "usable": (not q["garbled"]) and q["cells"] >= 2,
        })
    return out
