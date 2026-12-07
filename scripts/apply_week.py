#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
credit-market-assessment / 写入一行

把 fetch_weekly.py 产出的 row 合并进 data.js：按日期去重、按日期升序，
并同步 as_of / updated / next_update / window_label。

用法
  python3 apply_week.py --data data.js --row /tmp/week.json
  python3 apply_week.py --data data.js --row /tmp/week.json --out data.new.js --dry-run
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta

COLS = ["sofr_iorb", "cp_tbill", "srf", "kre", "bank_fail", "bdc_disc",
        "bdc_disc_kbw", "redeem_fill", "nonaccrual", "bdc_lev", "aaa_clo",
        "loans", "hy_oas", "ccc_oas", "ig_oas", "dc_reit"]


def fmt(v):
    if v is None:
        return "null"
    if isinstance(v, str):
        return v
    if float(v) == int(float(v)):
        return str(int(float(v)))
    return repr(round(float(v), 4)).rstrip("0").rstrip(".")


def parse_rows(text):
    """抽取 weeks: [ ... ] 中的每一行 -> [(date, [values])]"""
    m = re.search(r"weeks:\s*\[(.*?)\n\s*\]", text, re.S)
    if not m:
        raise SystemExit("data.js 里找不到 weeks 数组")
    rows = []
    for d, tail in re.findall(r'\[\s*"(\d{4}-\d{2}-\d{2})"\s*,(.*?)\]\s*,?', m.group(1), re.S):
        vals = []
        for x in tail.split(","):
            x = x.strip()
            if x in ("", "null"):
                vals.append(None)
            else:
                try:
                    vals.append(float(x))
                except ValueError:
                    vals.append(None)
        rows.append((d, vals))
    return rows, m


def build_block(rows):
    """按列对齐输出，保持与原文件一致的阅读性"""
    cells = [[fmt(v) for v in vs] for _, vs in rows]
    ncol = len(cells[0])
    widths = [max(len(c[i]) for c in cells) for i in range(ncol)]
    out = []
    for (d, _), cs in zip(rows, cells):
        body = ", ".join(c.rjust(widths[i]) for i, c in enumerate(cs))
        out.append(f'    ["{d}", {body}],')
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--row", required=True, help="fetch_weekly.py 的 --out 文件")
    ap.add_argument("--out", help="默认原地覆盖 --data")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    text = open(a.data, encoding="utf-8").read()
    payload = json.load(open(a.row, encoding="utf-8"))
    asof, new = payload["as_of"], payload["row"]

    if len(new) != len(COLS) + 1:
        raise SystemExit(f"row 长度 {len(new)} 与列数 {len(COLS)}+1 不符")

    rows, m = parse_rows(text)
    replaced = None
    for i, (d, _) in enumerate(rows):
        if d == asof:
            replaced = i
            rows[i] = (asof, new[1:])
            break
    if replaced is None:
        rows.append((asof, new[1:]))
        rows.sort(key=lambda r: r[0])

    block = build_block(rows)
    text = text[: m.start(1)] + "\n" + block + "\n  " + text[m.end(1):]

    now = datetime.now().astimezone()
    nxt = (datetime.strptime(asof, "%Y-%m-%d").date() + timedelta(days=7)).isoformat()
    start = (datetime.strptime(asof, "%Y-%m-%d").date() - timedelta(days=28)).isoformat()
    label = f"近一月（{start[5:7]}/{start[8:10]} → {asof[5:7]}/{asof[8:10]}）"

    text = re.sub(r'as_of:\s*"[^"]*"', f'as_of: "{asof}"', text, count=1)
    text = re.sub(r'updated:\s*"[^"]*"',
                  f'updated: "{now.isoformat(timespec="seconds")}"', text, count=1)
    text = re.sub(r'next_update:\s*"[^"]*"', f'next_update: "{nxt}"', text, count=1)
    text = re.sub(r'window_label:\s*"[^"]*"', f'window_label: "{label}"', text, count=1)

    prev = rows[-2] if len(rows) > 1 and rows[-1][0] == asof else None
    print(f"as_of   {asof}   （{'替换' if replaced is not None else '追加'}，共 {len(rows)} 周）")
    print(f"next    {nxt}")
    print(f"窗口    {label}")
    if prev:
        print(f"\n{'指标':<14}{'上期':>9}{'本期':>9}{'变化':>9}")
        for c, old_v, new_v in zip(COLS, prev[1], new[1:]):
            if old_v is None or new_v is None:
                continue
            print(f"{c:<14}{fmt(old_v):>9}{fmt(new_v):>9}{fmt(new_v - old_v):>9}")

    if a.dry_run:
        print("\n[dry-run] 未写盘")
        return 0
    out = a.out or a.data
    open(out, "w", encoding="utf-8").write(text)
    print(f"\n已写入 {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
