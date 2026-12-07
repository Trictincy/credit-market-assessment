---
name: credit-market-assessment
description: 美国信贷市场压力评估。取公开数据算出 16 个非银信贷指标、按五维度打分，聚合成 0-100 的信贷压力综合分，并更新云端资料库的可视化看板。当用户要求评估美国信贷市场风险、信用利差走势、私募信贷或 BDC 折价、回购市场压力、银行体系健康度，或要求更新信贷看板、做周度信贷体检时使用。支持与 2000 / 2008 / 2022 三次危机期做截面类比。
agent_created: true
---

# 美国信贷市场压力评估

把「美国信贷市场有没有事」这个问题，拆成一条能每周重复跑的流水线：
**取数 → 算分 → 写进云端看板 → 给出三句话结论**。

核心判断不是"利差高不高"，而是**压力分布在哪一层**。
信用利差只告诉你结果，融资端和抵押品层才告诉你过程。

## 一、这套指标在回答什么

2008 的传导链是「抵押品价格跌 → 银行资本受损 → 银行间市场冻结」。
今天的非银结构把中间一环换成了**基金份额**：抵押品跌 → 净值跌 → 赎回 → 被迫卖出。
所以本矩阵按**资金从哪里来、抵押品在谁手上**分五层，各层权重不同：

| 维度 | 权重 | 衡量什么 | 为什么给这个权重 |
|---|---|---|---|
| 私募信贷 | 30% | 非银最不透明、估值最滞后的一层 | 出事时它反应最慢、修复最慢，风险最容易在这里积压 |
| 融资端 | 25% | 回购市场能不能正常出清 | 冻结从融资端开始，但它常是短脉冲，故权重略低 |
| 银行体系 | 15% | 存款类机构的资本与资产质量 | 有存款保险和贴现窗口托底，是链条里最钝的一环 |
| 公开信用 | 15% | 高收益 / CCC / 投资级的定价 | 反应最快也最容易过头，是温度计而非病因 |
| 结构化产品 | 15% | CLO AAA 与杠杆贷款价格 | 优先级不跌＝市场还相信底层资产，是否定性证据 |

综合分 0-100，越高越危险。**状态带**：< 25 正常 / 25-45 关注 / 45-70 警戒 / >= 70 危机。

## 二、一次性准备

```bash
SK=~/.workbuddy/skills/credit-market-assessment
mkdir -p ~/credit-cm && cp $SK/assets/data.template.js ~/credit-cm/data.js
```

- `~/credit-cm/data.js` 是**唯一需要每周改的文件**，`index.html` 不参与周度更新。
- 若云端页面不存在，用 `$SK/assets/` 下两个文件在资料库建一个 `html-artifact` 页面，
  产物路径必须是 `index.html` + `data.js`（页面用 `<script src="data.js">` 加载）。
- 记下页面 node_id，后续所有提交都指向它。

## 三、周度运行

周五收盘后跑，四步。**每一步都要看输出，不要一路 `&&` 刷过去。**

```bash
SK=~/.workbuddy/skills/credit-market-assessment
cd ~/credit-cm

# ① 取数（默认最近一个周五）
python3 $SK/scripts/fetch_weekly.py --prev-data data.js --out /tmp/week.json

# ② 写入本地 data.js（先 --dry-run 看变化，确认后再落盘）
python3 $SK/scripts/apply_week.py --data data.js --row /tmp/week.json --dry-run
python3 $SK/scripts/apply_week.py --data data.js --row /tmp/week.json

# ③ 算分，拿到写简报要用的数字
python3 $SK/scripts/score.py --data data.js

# ④ 提交云端
python3 $SK/scripts/publish.py --node-id <node_id> --data data.js \
        --message "周度更新 $(date -v-Fri +%Y-%m-%d)"
```

### ① 的补充参数（只在需要时加）

| 参数 | 什么时候用 |
|---|---|
| `--as-of 2026-12-04` | 补历史周、或回溯 |
| `--bank-fail 7` | FDIC 本周新接管了银行，年内计数 +1 |
| `--redeem-fill 33.9` | 某只非交易型 BDC 新披露了赎回满足率 |
| `--nonaccrual 3.3` / `--bdc-lev 1.15` | 季度财报更新时 |
| `--debug` | 想看每个指标的原始读数与日期，排查异常时必开 |

`bank_fail` / `redeem_fill` / `nonaccrual` / `bdc_lev` 四个字段没有干净的免费 API，
默认沿用上期值。**沿用不是错误，但要在简报里说清"这四项本周无更新"**。

## 四、输出简报（<= 250 字）

用户要的是判断，不是表格。固定结构：

```
综合 {本期}（{上期} → {本期}，环比 {±x}；四周前 {x}，变化 {±x}）
五维度：{从高到低，只写 >=25 的}；{其余}处于正常区
三开关：{融资端 / 结构化产品 / 公开信用 中挑出本周最值得看的 1-2 个}
一条观察：{本周唯一值得记住的事实，带数字}
沿用项：{哪几项无新披露}
```

三条硬规则：

1. **先给分数和方向，再解释**。不要在开头铺陈方法论。
2. **"没变"要明说**。结构化产品贴着 0 分连续多周，本身就是结论——市场还相信底层资产。
3. **不确定的来源要标出来**。BDC 折价是按 BIZD 价格推算的，不是逐只查 NAV；说"推算"不说"披露"。

## 五、算分口径（改动前必看）

- 每个指标先按 `band` 做**分段线性归一化**到 0-100，维度分＝组内**等权平均**，综合分＝维度分 × 权重。
- `dir` 只用于展示文案（+1 数值升＝压力升，-1 反之），**不参与计分**——band 的 x 坐标已含方向。
- 阈值、权重、band 写在两处且必须一致：`assets/index.html` 的 `IND`/`DIMS`，
  以及 `scripts/score.py` 的同名常量。改一处就改另一处，然后跑 `score.py --self-check`。

详细定义见 `references/indicators.md`，来源与坑见 `references/data-sources.md`。

## 六、口径陷阱（踩过的，别再踩）

1. **FRED 必须用 `curl/8.7` 当 UA**。用浏览器 UA 会拿到 HTTP 200 但**空 body**——不是报错，是静默失败。
2. **3M 票据利差两侧必须同期**。分子用月度 CP 均值、分母用单日国库券，会把 16bp 算成 7bp；
   两边都取**上一个已结束月份**的均值，避免前视偏差。
3. **BDC 折价用固定锚点，不要拿上期值当分母**，否则误差逐周累积。锚点在 `fetch_weekly.py` 顶部，
   **每季新 NAV 披露后要重新校准**（`BIZD_ANCHOR` / `DISC6_FACTOR` / `DISC_KBW_FACTOR`）。
4. **SRF 取周内峰值，不是周五值**。11/30 取用 417 亿、12/4 归零，只取周五会完全漏掉这次脉冲。
5. **SOFR 有半天时滞**。周五收盘时当天 SOFR 常常还没发布，脚本会取到周四的值，
   与手工录入的历史行可能差 1-2bp。历史行**不回溯修正**，从下一次起统一口径。
6. **Yahoo Finance 已 IP 级封禁**（429），stooq 返回 JS 反爬页。价格统一走 `stockanalysis.com`，
   偶发 Cloudflare 403 重试即可。

## 七、重建看板（只在要改渲染层时）

`assets/index.html` 是完整可用的单文件看板：雷达图、五维度条、26 周趋势（可切综合视图 / 核心指标
sparkline）、矩阵表、资本结构分层、事件栏，全部前端计算，除 Chart.js CDN 外无外部依赖。

改了它就要同时提交两个文件：

```bash
python3 $SK/scripts/publish.py --node-id <node_id> --data data.js --html index.html
```

改完务必用默认视图和 `?view=core` 各截一次图确认，只看代码不算验证。
