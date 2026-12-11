#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
credit-market-assessment / 周度取数

把 9 个公开数据源拉成看板需要的 16 个指标，输出一行可直接追加进 data.js 的 weeks 记录。

用法
  python3 fetch_weekly.py                        # 默认取最近一个周五
  python3 fetch_weekly.py --as-of 2026-12-04
  python3 fetch_weekly.py --as-of 2026-12-04 --prev-data ./data.js --out /tmp/week.json
  python3 fetch_weekly.py --as-of 2026-12-04 --prev-data ./data.js --bank-fail 7

设计要点
  1. 所有原始值都进 diag，出错时能一眼看出是哪个源挂了，不要静默 fallback。
  2. 人工/季度更新字段（bank_fail / redeem_fill / nonaccrual / bdc_lev）从上期行沿用，
     显式标注 carried，避免"看起来更新了其实没动"。
  3. 任何一路取数失败都 carry 上一周同列的值，并写进 warnings —— 宁可标注，不要 NaN。
"""

import argparse
import csv
import io
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

# ---------------------------------------------------------------- 常量

# FRED 的 CDN 会拦截完整浏览器 UA（返回 200 但 body 为空），必须用 curl UA
FRED_UA = "curl/8.7"
GEN_UA = "curl/8.7"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"
NYFED_URL = "https://markets.newyorkfed.org/api/rp/all/all/results/last/{n}.json"
STOCK_URL = ("https://stockanalysis.com/api/symbol/s/{t}/history"
             "?range=1Y&period=Daily")
TREAS_URL = ("https://home.treasury.gov/resource-center/data-chart-center/"
             "interest-rates/daily-treasury-rates.csv/{y}/all"
             "?type=daily_treasury_bill_rates&field_tdr_date_value={y}"
             "&page&_format=csv")

# BDC 折价的校准锚点：2026-12-04 收盘，对应 9/30 已披露 NAV
BIZD_ANCHOR = 12.27
DISC6_FACTOR = 0.896      # 6 大 BDC 中位折价系数（锚点日 = -10.4%）
DISC_KBW_FACTOR = 0.71    # KBW 全样本中位折价系数（锚点日 = -29%）

COLS = ["sofr_iorb", "cp_tbill", "srf", "kre", "bank_fail", "bdc_disc",
        "bdc_disc_kbw", "redeem_fill", "nonaccrual", "bdc_lev", "aaa_clo",
        "loans", "hy_oas", "ccc_oas", "ig_oas", "dc_reit"]

CARRY_COLS = ["bank_fail", "redeem_fill", "nonaccrual", "bdc_lev"]
TICKERS = {"kre": "kre", "aaa_clo": "jaaa", "loans": "bkln", "bizd": "bizd",
           "dc_reit": "dlr"}

TIMEOUT = 25
RETRIES = 3


# ---------------------------------------------------------------- HTTP

def http_get(url, ua=GEN_UA, binary=False):
    """带重试的 GET。返回 str 或 bytes，失败抛 RuntimeError。"""
    last = None
    for i in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": ua,
                "Accept": "application/json, text/csv, */*",
                "Accept-Language": "en-US,en;q=0.9",
                "Connection": "close",
            })
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                raw = r.read()
            if not raw:
                raise RuntimeError("空响应（FRED 拦 UA 的典型症状）")
            return raw if binary else raw.decode("utf-8", "replace")
        except Exception as e:                       # noqa: BLE001
            last = e
            if i < RETRIES - 1:
                time.sleep(1.2 * (i + 1))
    raise RuntimeError(f"{url} -> {last}")


# ---------------------------------------------------------------- 数据源

def fred(sid):
    """FRED 日频/月频序列 -> {date_str: float}"""
    txt = http_get(FRED_URL.format(sid=sid), ua=FRED_UA)
    out = {}
    for row in csv.reader(io.StringIO(txt)):
        if len(row) < 2 or row[0] == "observation_date":
            continue
        k, v = row[0].strip(), row[1].strip()
        if v in (".", "", "NA", "NaN"):
            continue
        try:
            out[k] = float(v)
        except ValueError:
            continue
    if not out:
        raise RuntimeError(f"FRED {sid} 解析为空")
    return out


def nyfed_repo(limit=200):
    """纽约联储回购操作 -> {date_str: 亿}，同日多笔累加"""
    txt = http_get(NYFED_URL.format(n=limit))
    doc = json.loads(txt)
    ops = doc.get("repo", {}).get("operations", [])
    agg = {}
    for op in ops:
        if op.get("operationType") != "Repo":
            continue
        d = op.get("operationDate")
        amt = op.get("totalAmtAccepted")
        if not d or amt is None:
            continue
        agg[d] = agg.get(d, 0.0) + float(amt) / 1e8
    if not agg:
        raise RuntimeError("纽约联储返回无 Repo 记录")
    return agg


def prices(ticker):
    """stockanalysis 日线 -> [(date_str, close)] 升序"""
    # 带时间戳绕过 CDN 缓存：收盘后几小时内源站仍在修订当日成交，
    # 缓存版本会残留旧价（实测同一日 c 在 62.68 / 62.645 / 62.59 之间漂移）。
    txt = http_get(STOCK_URL.format(t=ticker) + f"&_={int(time.time())}")
    doc = json.loads(txt)
    rows = doc.get("data") or []
    out = []
    for r in rows:
        t, c = r.get("t"), r.get("c")
        if t and c is not None:
            out.append((str(t)[:10], float(c)))
    if not out:
        raise RuntimeError(f"{ticker} 无价格数据")
    return sorted(out)


def tbills(year):
    """财政部 13 周票据（coupon equivalent）-> {date_str: pct}，用于月度均值"""
    txt = http_get(TREAS_URL.format(y=year))
    out = {}
    for row in csv.DictReader(io.StringIO(txt)):
        d, v = row.get("Date", "").strip(), row.get("13 WEEKS COUPON EQUIVALENT")
        if not d or not v:
            continue
        try:
            out[datetime.strptime(d, "%m/%d/%Y").strftime("%Y-%m-%d")] = float(v)
        except ValueError:
            continue
    return out


# ---------------------------------------------------------------- 工具

def last_on_or_before(series, day):
    """取 <= day 的最近一个值"""
    keys = [k for k in series if k <= day]
    return (max(keys), series[max(keys)]) if keys else (None, None)


def close_on_or_before(pairs, day):
    cand = [p for p in pairs if p[0] <= day]
    return cand[-1] if cand else (None, None)


def pct_change(pairs, day, days=28):
    """day 相对 days 天前（就近取前一个交易日）的涨跌幅 %"""
    cur = close_on_or_before(pairs, day)
    base = close_on_or_before(pairs, (datetime.strptime(day, "%Y-%m-%d").date()
                                      - timedelta(days=days)).isoformat())
    if not cur[0] or not base[0] or not base[1]:
        return None
    return (cur[1] / base[1] - 1) * 100


def load_prev_row(path):
    """从已有 data.js 里抠出最后一行 weeks（只依赖文本结构，不 eval）"""
    if not path:
        return None
    try:
        txt = open(path, encoding="utf-8").read()
    except OSError:
        return None
    rows = re.findall(r'\[\s*"(\d{4}-\d{2}-\d{2})"\s*,(.*?)\]', txt, re.S)
    if not rows:
        return None
    d, tail = rows[-1]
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
    return d, vals


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", help="数据截止日 YYYY-MM-DD，默认最近一个周五")
    ap.add_argument("--prev-data", help="现有 data.js，用于沿用人工/季度字段")
    ap.add_argument("--out", help="输出 JSON 路径")
    ap.add_argument("--bank-fail", type=int, help="年内被接管银行家数（人工）")
    ap.add_argument("--redeem-fill", type=float, help="赎回满足率 %%（人工）")
    ap.add_argument("--nonaccrual", type=float, help="BDC 非应计率 %%（季度）")
    ap.add_argument("--bdc-lev", type=float, help="BDC 杠杆 x（季度）")
    ap.add_argument("--debug", action="store_true")
    a = ap.parse_args()

    today = date.today()
    if a.as_of:
        asof = a.as_of
    else:
        asof = (today - timedelta(days=(today.weekday() - 4) % 7)).isoformat()

    diag, warnings = {}, []
    vals = {k: None for k in COLS}

    def grab(label, fn, *args):
        try:
            return fn(*args)
        except Exception as e:                       # noqa: BLE001
            warnings.append(f"{label} 取数失败：{e}")
            return None

    # --- 1. 融资端 -------------------------------------------------
    sofr = grab("SOFR", fred, "SOFR")
    iorb = grab("IORB", fred, "IORB")
    dtb3 = grab("DTB3", fred, "DTB3")
    cpf3m = grab("CPF3M", fred, "CPF3M")

    if sofr and iorb:
        # 必须取「两序列都有值的最近一天」相减。各自取最新日会在加息/降息当周
        # 把 SOFR(旧政策利率) 与 IORB(新政策利率) 错配，凭空造出 ±25bp 的假挤压。
        common = [d for d in sofr if d in iorb and d <= asof]
        if common:
            cd = max(common)
            sv, iv = sofr[cd], iorb[cd]
            diag["sofr"] = {"date": cd, "v": sv}
            diag["iorb"] = {"date": cd, "v": iv}
            vals["sofr_iorb"] = round((sv - iv) * 100)
        else:
            warnings.append("sofr_iorb 在 as_of 之前无共同日期，已跳过")

    # 3M 票据利差：两侧统一取上一个已结束月份的均值，避免前视偏差与错期
    if cpf3m and dtb3:
        first = datetime.strptime(asof, "%Y-%m-%d").date().replace(day=1)
        prev = (first - timedelta(days=1))
        pm = prev.strftime("%Y-%m")
        cp = cpf3m.get(pm + "-01")
        tb_vals = [v for k, v in dtb3.items() if k.startswith(pm)]
        if cp is not None and tb_vals:
            tb = statistics.mean(tb_vals)
            vals["cp_tbill"] = round((cp - tb) * 100)
            diag["cp_tbill"] = {"month": pm, "cp": cp, "tb_avg": round(tb, 4),
                                "n": len(tb_vals)}
        else:
            warnings.append(f"cp_tbill 缺 {pm} 数据（CP={cp}, T-bill 样本={len(tb_vals)}）")

    repo = grab("NY Fed 回购", nyfed_repo)
    if repo:
        lo = (datetime.strptime(asof, "%Y-%m-%d").date() - timedelta(days=6)).isoformat()
        win = {k: v for k, v in repo.items() if lo <= k <= asof}
        if win:
            peak_d = max(win, key=lambda k: win[k])
            vals["srf"] = round(win[peak_d])
            diag["srf"] = {"peak_date": peak_d, "peak": round(win[peak_d]),
                           "days": {k: round(v) for k, v in sorted(win.items())}}
        else:
            vals["srf"] = 0
            diag["srf"] = {"peak_date": None, "peak": 0, "note": "窗口内无取用"}

    # --- 2. 银行体系 -----------------------------------------------
    kre = grab("KRE", prices, TICKERS["kre"])
    if kre:
        ch = pct_change(kre, asof)
        if ch is not None:
            vals["kre"] = round(ch, 2)
            diag["kre"] = {"close": round(close_on_or_before(kre, asof)[1], 2), "chg4w": round(ch, 2)}

    # --- 3. 私募信贷 -----------------------------------------------
    bizd = grab("BIZD", prices, TICKERS["bizd"])
    if bizd:
        px = close_on_or_before(bizd, asof)[1]
        if px:
            ratio = px / BIZD_ANCHOR
            vals["bdc_disc"] = round((DISC6_FACTOR * ratio - 1) * 100, 1)
            vals["bdc_disc_kbw"] = round((DISC_KBW_FACTOR * ratio - 1) * 100)
            diag["bizd"] = {"close": round(px, 2), "vs_anchor": round(ratio, 4)}

    # --- 4. 结构化产品 ---------------------------------------------
    for col, tk in (("aaa_clo", "jaaa"), ("loans", "bkln")):
        p = grab(tk.upper(), prices, tk)
        if p:
            ch = pct_change(p, asof)
            if ch is not None:
                vals[col] = round(ch, 2)
                diag[col] = {"close": round(close_on_or_before(p, asof)[1], 2),
                             "chg4w": round(ch, 2)}

    # --- 5. 公开信用 -----------------------------------------------
    for col, sid in (("hy_oas", "BAMLH0A0HYM2"), ("ccc_oas", "BAMLH0A3HYC"),
                     ("ig_oas", "BAMLC0A0CM")):
        s = grab(sid, fred, sid)
        if s:
            d, v = last_on_or_before(s, asof)
            vals[col] = round(v * 100)
            diag[col] = {"date": d, "pct": v}

    dlr = grab("DLR", prices, TICKERS["dc_reit"])
    if dlr:
        ch = pct_change(dlr, asof)
        if ch is not None:
            vals["dc_reit"] = round(ch, 2)
            diag["dc_reit"] = {"close": round(close_on_or_before(dlr, asof)[1], 2),
                               "chg4w": round(ch, 2)}

    # --- 6. 人工 / 季度字段：显式覆盖 > 沿用上期 -------------------
    prev = load_prev_row(a.prev_data)
    prev_map = dict(zip(COLS, prev[1])) if prev and len(prev[1]) == len(COLS) else {}
    manual = {"bank_fail": a.bank_fail, "redeem_fill": a.redeem_fill,
              "nonaccrual": a.nonaccrual, "bdc_lev": a.bdc_lev}
    for col in CARRY_COLS:
        given = manual.get(col)
        if given is not None:
            vals[col] = given
            diag[col] = {"source": "cli"}
        elif prev_map.get(col) is not None:
            vals[col] = prev_map[col]
            diag[col] = {"source": "carried", "from": prev[0]}
        else:
            warnings.append(f"{col} 无人工输入也无上期值，需 --{col.replace('_', '-')}")

    # --- 7. 兜底：仍为空的列沿用上期，保证看板不断档 ---------------
    for col in COLS:
        if vals[col] is None:
            if prev_map.get(col) is not None:
                vals[col] = prev_map[col]
                warnings.append(f"{col} 取数缺失，沿用 {prev[0]} 的值 {prev_map[col]}")
            else:
                warnings.append(f"{col} 完全无值，写入 0（请人工复核）")
                vals[col] = 0

    row = [asof] + [vals[c] for c in COLS]
    result = {
        "as_of": asof,
        "cols": COLS,
        "row": row,
        "warnings": warnings,
        "diag": diag,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
    }

    js = json.dumps(result, ensure_ascii=False, indent=2)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(js + "\n")

    print(f"as_of {asof}")
    for c in COLS:
        flag = "  " if not any(w.startswith(c) for w in warnings) else " !"
        print(f"{flag} {c:<13} {vals[c]}")
    if warnings:
        print("\n警告")
        for w in warnings:
            print("  - " + w)
    if a.debug:
        print("\n原始读数")
        print(json.dumps(diag, ensure_ascii=False, indent=2))
    if a.out:
        print(f"\n已写出 {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
