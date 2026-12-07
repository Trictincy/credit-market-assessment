#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
credit-market-assessment / 计分

index.html 计分逻辑的镜像实现，只用于生成周报文案里的数字，
不参与看板渲染（看板自己在前端算）。

必须与 assets/index.html 中的 IND.band / DIMS.w 保持一致；
改了一边就要改另一边。可用 --self-check 验证镜像没跑偏。

用法
  python3 score.py --data data.js
  python3 score.py --data data.js --self-check
"""

import argparse
import json
import re
import sys

IND = {
    "sofr_iorb":    {"name": "SOFR − IORB",             "band": [[0, 0], [10, 60], [25, 100]],      "dir": 1,  "unit": "bp"},
    "cp_tbill":     {"name": "3M 票据 − 3M 国库券",      "band": [[10, 0], [50, 60], [100, 100]],   "dir": 1,  "unit": "bp"},
    "srf":          {"name": "常设回购取用",             "band": [[0, 0], [500, 60], [1000, 100]],  "dir": 1,  "unit": "亿"},
    "kre":          {"name": "区域银行 KRE",             "band": [[0, 0], [-10, 50], [-20, 100]],   "dir": -1, "unit": "%"},
    "bank_fail":    {"name": "年内银行倒闭家数",          "band": [[2, 0], [8, 50], [15, 100]],      "dir": 1,  "unit": "家"},
    "bdc_disc":     {"name": "BDC 中位折价（6 大）",      "band": [[-5, 0], [-20, 70], [-35, 100]],  "dir": -1, "unit": "%"},
    "bdc_disc_kbw": {"name": "BDC 中位折价（全样本）",    "band": [[-10, 0], [-30, 70], [-45, 100]], "dir": -1, "unit": "%"},
    "redeem_fill":  {"name": "赎回满足率（最低）",        "band": [[100, 0], [50, 50], [25, 100]],   "dir": -1, "unit": "%"},
    "nonaccrual":   {"name": "BDC 非应计率",             "band": [[1, 0], [5, 60], [10, 100]],      "dir": 1,  "unit": "%"},
    "bdc_lev":      {"name": "BDC 杠杆",                 "band": [[0.8, 0], [1.3, 60], [1.5, 100]], "dir": 1,  "unit": "x"},
    "aaa_clo":      {"name": "AAA CLO（JAAA）",          "band": [[0, 0], [-1, 50], [-2, 100]],     "dir": -1, "unit": "%"},
    "loans":        {"name": "杠杆贷款（BKLN）",          "band": [[0, 0], [-2, 50], [-4, 100]],     "dir": -1, "unit": "%"},
    "hy_oas":       {"name": "高收益 OAS",               "band": [[300, 0], [500, 50], [800, 100]], "dir": 1,  "unit": "bp"},
    "ccc_oas":      {"name": "CCC 及以下 OAS",           "band": [[600, 0], [1100, 50], [1800, 100]], "dir": 1, "unit": "bp"},
    "ig_oas":       {"name": "投资级 OAS",               "band": [[80, 0], [130, 50], [200, 100]],  "dir": 1,  "unit": "bp"},
    "dc_reit":      {"name": "数据中心 REIT（DLR）",      "band": [[0, 0], [-5, 50], [-12, 100]],    "dir": -1, "unit": "%"},
}

DIMS = [
    {"key": "funding", "name": "融资端",     "w": 0.25, "items": ["sofr_iorb", "cp_tbill", "srf"]},
    {"key": "bank",    "name": "银行体系",   "w": 0.15, "items": ["kre", "bank_fail"]},
    {"key": "private", "name": "私募信贷",   "w": 0.30, "items": ["bdc_disc", "bdc_disc_kbw", "redeem_fill", "nonaccrual", "bdc_lev"]},
    {"key": "struct",  "name": "结构化产品", "w": 0.15, "items": ["aaa_clo", "loans"]},
    {"key": "public",  "name": "公开信用",   "w": 0.15, "items": ["hy_oas", "ccc_oas", "ig_oas"]},
]


def norm(v, band):
    if v is None:
        return None
    xs = [p[0] for p in band]
    if xs[0] < xs[-1]:
        if v <= xs[0]:
            return band[0][1]
        if v >= xs[-1]:
            return band[-1][1]
    else:
        if v >= xs[0]:
            return band[0][1]
        if v <= xs[-1]:
            return band[-1][1]
    for i in range(len(band) - 1):
        x1, y1 = band[i]
        x2, y2 = band[i + 1]
        if (v - x1) * (v - x2) <= 0:
            return y1 + (y2 - y1) * (v - x1) / (x2 - x1)
    return None


def status(s):
    if s is None:
        return "无数据"
    return "正常" if s < 25 else "关注" if s < 45 else "警戒" if s < 70 else "危机"


def load(path):
    txt = open(path, encoding="utf-8").read()
    cols = re.search(r"cols:\s*\[(.*?)\]", txt, re.S).group(1)
    cols = re.findall(r'"([^"]+)"', cols)
    weeks = []
    for d, tail in re.findall(r'\[\s*"(\d{4}-\d{2}-\d{2})"\s*,(.*?)\]', txt, re.S):
        vals = []
        for x in tail.split(","):
            x = x.strip()
            try:
                vals.append(float(x) if x not in ("", "null") else None)
            except ValueError:
                vals.append(None)
        weeks.append((d, dict(zip(cols, vals))))
    return sorted(weeks, key=lambda r: r[0])


def week_score(row):
    s = {}
    for d in DIMS:
        vs = [norm(row.get(k), IND[k]["band"]) for k in d["items"]]
        vs = [v for v in vs if v is not None]
        s[d["key"]] = sum(vs) / len(vs) if vs else 0.0
    return s


def composite(s):
    return sum(s[d["key"]] * d["w"] for d in DIMS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--self-check", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    weeks = load(a.data)
    if not weeks:
        raise SystemExit("未解析到 weeks 数据")
    hist = [(d, week_score(r)) for d, r in weeks]
    d0, s0 = hist[-1]
    prev = hist[-2] if len(hist) > 1 else None
    four = hist[-5] if len(hist) >= 5 else None
    comp = composite(s0)

    if a.self_check:
        # 锚点：2026-12-04 那周的已知读数
        exp = {"funding": 22.7, "bank": 39.6, "private": 50.1, "struct": 0.0,
               "public": 31.0, "_composite": 31.28}
        bad = 0
        for d in DIMS:
            got = round(s0[d["key"]], 1)
            ok = abs(got - exp[d["key"]]) <= 0.15
            bad += 0 if ok else 1
            print(f"{'OK ' if ok else 'BAD'} {d['name']:<8} {got:>6} (期望 {exp[d['key']]})")
        ok = abs(comp - exp["_composite"]) <= 0.05
        bad += 0 if ok else 1
        print(f"{'OK ' if ok else 'BAD'} {'综合':<8} {comp:>6.2f} (期望 {exp['_composite']})")
        print("\n镜像一致" if not bad else f"\n{bad} 处不一致，需核对 IND/DIMS")
        return 0 if not bad else 1

    if a.json:
        print(json.dumps({"as_of": d0, "composite": round(comp, 2),
                          "dims": {d["key"]: round(s0[d["key"]], 1) for d in DIMS},
                          "prev": round(composite(prev[1]), 2) if prev else None,
                          "four_weeks_ago": round(composite(four[1]), 2) if four else None},
                         ensure_ascii=False, indent=2))
        return 0

    print(f"as_of {d0}    综合 {comp:.2f}  [{status(comp)}]")
    if prev:
        print(f"上期 {prev[0]}  综合 {composite(prev[1]):.2f}   "
              f"环比 {comp - composite(prev[1]):+.2f}")
    if four:
        print(f"四周前 {four[0]} 综合 {composite(four[1]):.2f}   "
              f"变化 {comp - composite(four[1]):+.2f}")
    print()
    print(f"{'维度':<8}{'得分':>7}{'权重':>7}{'状态':>7}   分项")
    for d in sorted(DIMS, key=lambda x: -s0[x["key"]]):
        s = s0[d["key"]]
        parts = "  ".join(f"{k}={norm(weeks[-1][1].get(k), IND[k]['band']):.0f}"
                          for k in d["items"] if norm(weeks[-1][1].get(k), IND[k]["band"]) is not None)
        print(f"{d['name']:<8}{s:>7.1f}{d['w']*100:>6.0f}%{status(s):>7}   {parts}")
    print()
    key = [d for d in DIMS if s0[d["key"]] >= 45]
    print("警戒及以上：" + ("、".join(f"{d['name']} {s0[d['key']]:.1f}" for d in key) or "无"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
