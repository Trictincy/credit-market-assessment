# 数据源、端点与坑

全部免费、无 key。已逐个实测。

## 端点清单

| 用途 | 端点 | 关键参数 |
|---|---|---|
| FRED 单序列 | `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<SID>` | UA 必须是 `curl/8.7` |
| 纽约联储回购 | `https://markets.newyorkfed.org/api/rp/all/all/results/last/200.json` | 过滤 `operationType=="Repo"` |
| 个股/ETF 日线 | `https://stockanalysis.com/api/symbol/s/<ticker>/history?range=1Y&period=Daily` | ticker 用小写；`data[].t` / `data[].c` |
| 财政部票据 | `https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/<year>/all?type=daily_treasury_bill_rates&field_tdr_date_value=<year>&page&_format=csv` | 日期是 `M/D/YYYY` |

FRED 序列 ID：

```
SOFR          隔夜担保融资利率（日）
IORB          准备金余额利率（日）
DTB3          3 个月国库券二级市场利率（日）
CPF3M         3 个月金融票据利率（月，每月 1 日一行 = 当月均值）
BAMLH0A0HYM2  高收益指数 OAS（日，单位 %）
BAMLH0A3HYC   CCC 及以下 OAS（日，单位 %）
BAMLC0A0CM    投资级指数 OAS（日，单位 %）
```

## 六个坑

### 1. FRED 静默返回空 body

**症状**：HTTP 200，`size_download` 为 0，文件根本没生成，后续 `tail` 报 `No such file`。

**原因**：FRED 的 CDN 识别浏览器式 UA 后会返回空响应，不报错。

**处理**：`curl -A "curl/8.7"`，或脚本里固定 `FRED_UA = "curl/8.7"`。**看到空响应先怀疑 UA，不要怀疑网络。**

### 2. Yahoo Finance 已 IP 级封禁

`query1.finance.yahoo.com` 返回 429 `Edge: Too Many Requests`，换 crumb、换 cookie 都无效。
**不要浪费时间尝试恢复**，直接用 stockanalysis。

### 3. stooq 反爬

`stooq.com` 返回 `This site requires JavaScript to verify your browser` 挑战页。弃用。

### 4. stockanalysis 偶发 Cloudflare 403

`Just a moment...` 页面。**重试 1-3 次基本都过**，不要立刻判定源失效。
脚本里已有 3 次重试 + 递进退避；如果想更稳，加 `Accept: application/json` 与
`Referer: https://stockanalysis.com/etf/<ticker>/`。

### 5. FRED 日频序列有空白日

节假日/停更是 `,`（空值），不是 `0`。解析时必须跳过 `"."` / `""` / `"NA"`，
取值用「<= 目标日的最近一个有值日」向前回溯，否则会算出 0 或抛异常。

### 6. 时滞不对称

- FRED 的 SOFR / IORB 有半天到一天时滞，周五收盘时当天值常未发布。
- 三个 OAS 序列通常滞后 1 个交易日。
- 纽约联储回购数据当天即出。
- 财政部票据数据滞后 1 天。

**后果**：同一行 `weeks` 记录里，各指标的"最新日"其实不完全相同（差 0-2 天）。
这是可接受的，但**在简报里引用具体数字时要说清截止日**，不要笼统说"本周"。

## 交叉校验（每次更新后抽一条）

取数脚本会打印原始读数，用下面这些量级做常识校验：

| 指标 | 正常量级 | 异常信号 |
|---|---|---|
| SOFR | 3.5-4.5% | 单日跳 >20bp |
| SOFR − IORB | −5 ~ +5bp | 持续 >10bp |
| SRF 单日 | 0 或很小 | >100 亿值得记事件，>400 亿是警报 |
| HY OAS | 280-450bp | >500bp 进警戒 |
| CCC OAS | 600-1100bp | >1200bp 进警戒 |
| IG OAS | 75-120bp | >130bp 进警戒 |
| BIZD | 11-13 | 跌破 11 时折价推算会放大，需人工核对 |

若某列与上期差异超过 band 跨度的一半，**先 `--debug` 看原始读数**，再决定是市场变了还是脚本错了。

## 已知的不可自动化部分

| 字段 | 为什么 |
|---|---|
| `bank_fail` | FDIC 只发新闻稿，无结构化 API |
| `redeem_fill` | 各基金单独公告，无聚合源 |
| `nonaccrual` | KBRA 报告 + 季报，季度节奏 |
| `bdc_lev` | 同上 |

这四项靠 `--bank-fail` / `--redeem-fill` / `--nonaccrual` / `--bdc-lev` 手工传入，
不传则沿用上期。**沿用要在简报里明说**，否则读者会以为数据刷新过了。
