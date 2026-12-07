# credit-market-assessment

美国信贷市场压力评估。把「美国信贷市场有没有事」拆成一条每周能重复跑的流水线：
取公开数据 → 算 16 个非银信贷指标 → 按五维度打分 → 聚合成 0–100 综合分 → 更新一份可视化看板。

核心判断不是"信用利差高不高"，而是**压力分布在哪一层**。利差告诉你结果，融资端和抵押品层才告诉你过程。

## 为什么这么设计

2008 的传导链是「抵押品价格跌 → 银行资本受损 → 银行间市场冻结」。
今天的非银结构把中间一环换成了**基金份额**：抵押品跌 → 净值跌 → 赎回 → 被迫卖出。

所以指标按「资金从哪里来、抵押品在谁手上」分五层，权重不同：

| 维度 | 权重 | 衡量什么 | 为什么给这个权重 |
|---|---|---|---|
| 私募信贷 | 30% | 非银最不透明、估值最滞后的一层 | 出事时反应最慢、修复最慢，风险最容易在这里积压 |
| 融资端 | 25% | 回购市场能不能正常出清 | 冻结从融资端开始，但它常是短脉冲 |
| 银行体系 | 15% | 存款类机构的资本与资产质量 | 有存款保险和贴现窗口托底，链条里最钝的一环 |
| 公开信用 | 15% | 高收益 / CCC / 投资级的定价 | 反应最快也最容易过头，是温度计而非病因 |
| 结构化产品 | 15% | CLO AAA 与杠杆贷款价格 | 优先级不跌＝市场还相信底层资产，是否定性证据 |

综合分 0–100，越高越危险：**< 25 正常 / 25–45 关注 / 45–70 警戒 / ≥ 70 危机**。

## 16 个指标

| 维度 | 指标 | 来源 |
|---|---|---|
| 融资端 | SOFR − IORB、3M 票据 − 3M 国库券、常设回购取用（周内峰值） | FRED、纽约联储 |
| 银行体系 | 区域银行 KRE 四周涨跌、年内被接管银行家数 | stockanalysis、FDIC |
| 私募信贷 | BDC 中位折价（6 大 / 全样本）、赎回满足率、非应计率、杠杆 | BIZD 价格推算、基金公告、KBRA |
| 结构化产品 | AAA CLO（JAAA）、杠杆贷款（BKLN）四周涨跌 | stockanalysis |
| 公开信用 | 高收益 OAS、CCC 及以下 OAS、投资级 OAS | FRED (ICE BofA) |

全部免费、无 API key。口径与评分折点见 `references/indicators.md`。

## 安装

一行装到 `~/.workbuddy/skills/`：

```bash
curl -fsSL https://raw.githubusercontent.com/Trictincy/credit-market-assessment/main/install.sh | bash
```

或者 clone 下来在本地装（不重复下载）：

```bash
git clone https://github.com/Trictincy/credit-market-assessment.git
cd credit-market-assessment && bash install.sh
```

`install.sh` 支持 `--force` 覆盖已装版本、`WORKBUDDY_SKILLS_DIR=...` 改安装目录；
装完会自动做 skill 结构自检，并打印下一步。

作为 WorkBuddy skill 安装后，说「评估一下美国信贷市场压力」或「更新信贷看板」即可触发。

## 用法

```bash
SK=~/.workbuddy/skills/credit-market-assessment
mkdir -p ~/credit-cm && cp $SK/assets/data.template.js ~/credit-cm/data.js
cd ~/credit-cm

# ① 取数
python3 $SK/scripts/fetch_weekly.py --prev-data data.js --out /tmp/week.json

# ② 写入（先 dry-run 看变化）
python3 $SK/scripts/apply_week.py --data data.js --row /tmp/week.json --dry-run
python3 $SK/scripts/apply_week.py --data data.js --row /tmp/week.json

# ③ 算分
python3 $SK/scripts/score.py --data data.js

# ④ 提交到 WorkBuddy 资料库页面（可选，需要页面 node_id）
python3 $SK/scripts/publish.py --node-id <node_id> --data data.js --message "周度更新"
```

`fetch_weekly.py --debug` 会打印每个指标的原始读数与对应日期，排查异常时必开。

## 看板

`assets/index.html` + `assets/data.template.js` 是一份自包含的单页看板（仅依赖 Chart.js CDN）：
综合分仪表、五维度条、雷达图（含四周前虚线对照）、26 周趋势（可切综合视图 / 核心指标 sparkline）、
16 指标矩阵表、资本结构分层涨跌、事件栏。全部前端计算，数据文件里不手写任何分数。

直接用浏览器打开 `index.html` 即可（需与 `data.js` 同目录）。

## 已知口径陷阱

1. **FRED 必须用 `curl/8.7` 当 UA**。浏览器 UA 会拿到 HTTP 200 但空 body——静默失败，不报错。
2. **3M 票据利差两侧必须同期**。分子用月度 CP 均值、分母用单日国库券，会把 16bp 算成 7bp。
3. **BDC 折价用固定锚点**，不要拿上期值当分母，否则误差逐周累积。锚点每季新 NAV 披露后需重新校准。
4. **SRF 取周内峰值，不是周五值**。2026-11-30 取用 417 亿、12-04 归零，只取周五会漏掉整个脉冲。
5. **SOFR 有半天时滞**。周五收盘时当天值常未发布，脚本会取到周四的值。
6. **Yahoo Finance 已 IP 级封禁，stooq 有反爬**。价格统一走 stockanalysis，偶发 Cloudflare 403 重试即可。

更多见 `references/data-sources.md`。

## 目录

```
SKILL.md                     工作流、维度理由、陷阱、简报格式
install.sh                   安装脚本（本地 / 远程两路，带结构自检）
scripts/fetch_weekly.py      9 个数据源 → 16 指标
scripts/apply_week.py        行合并进 data.js
scripts/score.py             计分镜像，--self-check 可自检
scripts/publish.py           提交到资料库页面
references/indicators.md     16 指标定义与评分折点
references/data-sources.md   端点、坑、交叉校量表
references/publishing.md     页面编辑事务与版本/发布
assets/index.html            看板（渲染层）
assets/data.template.js      数据模板（26 周真实历史）
```

## 免责

指标是公开数据的机械汇总，评分折点是主观设定的研究工具，不构成投资建议。
`bank_fail` / `redeem_fill` / `nonaccrual` / `bdc_lev` 四项无免费高频源，未更新时沿用上期值——
使用时请留意哪些字段实际没有刷新。
