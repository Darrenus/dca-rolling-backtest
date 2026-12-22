# 美股 ETF 定投滚动窗口回测

A rolling-window backtest of monthly dollar-cost averaging (DCA) into eight US ETFs, compared with investing the same total as a lump sum.

如果在过去五年里随便挑一个交易日开始，每月定投 1000 美元，持有 12、24 或 36 个月，结果会怎样？这个小实验把每个交易日都当作一次起点，逐一算一遍，再和一次性买入对比。

**结果见 [results/RESULTS.md](results/RESULTS.md)**，完整数字在 [results/summary.csv](results/summary.csv)。

![定投与一次性买入的中位数总收益](results/charts/dca_vs_lump.png)

> 这是个人学习用的小实验，不构成投资建议。看结果之前，请先读[局限](#局限)。

## 标的

- 宽基：SPY、VTI、QQQ、DIA、IWM
- 热门：SCHD（红利）、SMH（半导体）、ARKK（主动管理的创新主题）

名称、发行商、跟踪指数和费率记录在 [results/etf_metadata.csv](results/etf_metadata.csv)。

## 快速开始

需要 Python 3.10 或更高版本，并能访问 Yahoo Finance。

```bash
git clone https://github.com/Darrenus/dca-rolling-backtest.git
cd dca-rolling-backtest
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m dca_backtest --config config.example.json
```

跑测试（不需要联网）：

```bash
pytest
```

常用选项：

| 选项 | 作用 |
|---|---|
| `--offline` | 不重新下载，直接用 `data/` 里上次的数据 |
| `--end-date 2026-12-21` | 指定数据截止日（含当天） |
| `--output-dir my_results` | 把结果写到别的目录 |

## 重新生成数据

仓库**不包含**原始价格和分红数据，它们在 `data/` 目录里，已被 `.gitignore` 排除。运行上面的命令就会重新下载：

- `data/prices.csv`：ETF 和指数的收盘价、复权价、分红、拆股
- `data/adjusted_close.csv`：每只 ETF 一列的复权价，供赛跑图使用
- `data/metadata.json`：ETF 资料和下载时间
- `data/windows.csv`：每一个窗口的计算结果

默认取「最近一个已收盘交易日」往前五年，所以不同日子运行，结果会不同。要对齐仓库里的这次结果，用 `--end-date 2026-12-21`。即便如此，Yahoo 也会随新的分红回头调整复权价，末位小数可能有细微出入。

## 计算方法

- **价格**：使用复权价，等同于分红再投入。
- **定投**：起始日买第一笔，之后每满一个月买一笔；遇到休市就顺延到下一个交易日。持有 N 个月共买 N 笔，在满 N 个月那天估值。
- **一次性买入**：在起始日把同样的总金额（1000 × N）全部买入。
- **数据缺口**：连续缺 3 个交易日以内，用前一天的价格补上；更长的缺口不补，碰到它的窗口直接跳过。这次运行没有遇到缺口。
- **赚钱概率**：期末市值高于投入本金的窗口占比。
- **资金加权年化（XIRR）**：考虑每笔钱实际投了多久之后的年化收益率。定投的钱是陆续进场的，平均只投了大约一半时间，所以它比总收益更能反映投资本身的回报。
- **最差浮亏**：持有期间每天比较「当时市值」和「当时已投入本金」，取最低的一天。它不是从最高点算起的最大回撤。

`summary.csv` 里，`dca_` 开头的是定投，`lump_` 开头的是一次性买入；`_p5`、`_p50` 是分位数（第 5 百分位、中位数）；收益都是小数，0.112 表示 11.2%。

## 赛跑图：从同一天出发

上面的回测看的是很多个起点，这里只看一个：从 2021-12-22 出发，一路跑到 2026-12-22，直接画出三条线。

- **红线，一次性买入**：第一天就把总额 6.1 万美元全部买入。
- **蓝线，定投**：第一天投 1000 美元，之后每满一个月再投 1000 美元，遇休市顺延，共 61 期。
- **灰虚线，累计本金**：定投到当天为止一共投进去的钱，每期上一个台阶。

![八只 ETF 的赛跑图](output/race/race_all.png)

单只大图：[QQQ](output/race/race_QQQ.png)、[SPY](output/race/race_SPY.png)，浅蓝色填充是定投市值低于本金的时段。完整数字见 [race_summary.csv](output/race/race_summary.csv)。

| ETF | 定投期末 | 一次性期末 | 定投收益率 | 一次性收益率 | 定投低于本金的天数 | 定投最大浮亏 |
|---|---|---|---|---|---|---|
| SPY | 89,075 | 101,376 | 46.0% | 66.2% | 260 | -15.4% |
| VTI | 88,220 | 98,080 | 44.6% | 60.8% | 272 | -16.2% |
| QQQ | 96,829 | 106,437 | 58.7% | 74.5% | 282 | -20.3% |
| DIA | 80,719 | 92,359 | 32.3% | 51.4% | 176 | -11.9% |
| IWM | 79,685 | 78,338 | 30.6% | 28.4% | 360 | -17.2% |
| SCHD | 85,995 | 94,903 | 41.0% | 55.6% | 254 | -10.3% |
| SMH | 143,278 | 181,016 | 134.9% | 196.7% | 258 | -27.7% |
| ARKK | 87,744 | 47,588 | 43.8% | -22.0% | 483 | -45.6% |

主要发现：

- **8 只里有 6 只是一次性买入领先。** 这五年整体上涨，钱越早进场，涨得越久。
- **ARKK 相反，差距很大。** 起点接近高位，之后大跌：一次性买入最多亏掉约 70%，五年后仍亏 22%；定投在低位买到了更多份额，赚了 44%。
- **IWM 几乎打平，定投略高。** 差距不到 2%，定投直到 2026-11-23 才反超，此前一直是一次性领先，换个截止日结论就可能反过来。
- **定投也会亏钱。** 八只都有一段时间市值低于本金，短的 176 个交易日（DIA），长的 483 个交易日（ARKK），一共 1255 个交易日。

口径和局限：

- 用复权价（分红再投入）、零碎份额，不计税费，闲置现金不计利息。
- 最后一期恰好在终点当天买入，还来不及涨跌。
- 这只是**一个起点**的故事，而且起点恰好在 2022 年下跌之前。换个起点，结果会不同，应结合前面的滚动窗口一起看。
- 2026-12-22 用的是当天盘中（纽约时间约 11:53）的价格，不是收盘价，收盘后重新下载，数字会有小幅变化。上面的滚动窗口结果只算到 12-21，不受影响。

重新生成（第一条命令会下载数据，并写出 `data/adjusted_close.csv`；它也会更新 `results/`）：

```bash
python -m dca_backtest --config config.example.json --end-date 2026-12-22
python scripts/race.py --prices data/adjusted_close.csv
```

也可以换成自己的 CSV：第一列是日期，其余每列一个代码的复权价。`--amount` 改每月金额，`--single` 选择要画大图的代码（必须在 CSV 里）。

## 与跟踪指数对比

[results/benchmarks.csv](results/benchmarks.csv) 把 ETF 和对应指数放在同一口径下比较，也顺便检验数据是否可靠。受 Yahoo 数据所限，并不是每只都有理想的对照：

| ETF | 使用的指数数据 | 说明 |
|---|---|---|
| SPY、VTI、IWM | 含分红的全收益指数 | 直接可比 |
| QQQ、DIA | 不含分红的价格指数 | ETF 也改用不计分红的价格来比 |
| SMH | 费城半导体指数（^SOX） | **不是**它跟踪的指数，只作参照 |
| SCHD | 无 | Yahoo 没有该指数的历史数据 |
| ARKK | 无 | 主动管理，没有跟踪指数 |

VTI 的跟踪指数原名 CRSP US Total Market Index，2026 年 7 月[更名为 Morningstar US Total Market Index](https://newsroom.morningstar.com/news/news-details/2026/Morningstar-Completes-Rebrand-of-CRSP-Market-Indexes-to-Morningstar-Market-Indexes/default.aspx)，编制方法不变。

## 局限

1. **样本只有五年。** 2021 年底到 2026 年底只包含一次明显的熊市（2022 年）和之后的上涨，没有 2000 年或 2008 年那样的长期下跌。
2. **窗口高度重叠。** 相邻两天起步的窗口几乎是同一段行情。上千个 12 个月窗口里，首尾相接只放得下 4 个；36 个月只有 1 个。所以「赚钱概率 100%」只说明这五年如此，**不能当作未来的概率**。
3. **幸存者偏差和事后挑选。** 这几只都是今天仍然存在、有名的 ETF，已经清盘的不在其中。SMH 尤其如此：它入选正是因为近几年涨得好。
4. **和一次性买入的比较有前提。** 它假设你一开始就有全部资金。多数人定投是因为钱按月到账，并没有这个选择。另外，等待投入的现金按零利息计算，这会低估定投一方。
5. **没有计入现实成本。** 不含佣金、买卖价差、分红税、资本利得税和汇率变动，并假设能买零碎份额、按收盘价成交。基金费率已经体现在价格里。
6. **数据来自 Yahoo Finance。** 免费数据可能有错，也可能事后修订。费率等资料是下载当天的数值，不是历史值。

## 配置

复制一份 `config.example.json` 再修改即可。拼错的参数名会直接报错。

| 参数 | 含义 |
|---|---|
| `etfs` | 标的列表，包括跟踪指数名称和用于对比的指数代码 |
| `years` | 往前取几年数据 |
| `end_date` | 截止日，`null` 表示最近一个已收盘交易日 |
| `monthly_amount` | 每月定投金额 |
| `horizons_months` | 持有月数列表 |
| `quantiles` | 要统计的分位数，必须包含 0.5 |
| `max_fill_days` | 最多补几个交易日的缺口 |
| `max_schedule_slip_days` | 买入日最多允许顺延几个自然日，超过则跳过该窗口 |
| `data_dir`、`output_dir` | 数据目录和结果目录 |

每次运行的全部参数、数据区间、缺口情况、数据校验值和软件版本，都会存成 `results/runs/` 下的一个 JSON 文件。

## 目录

```
dca_backtest/
  core.py       核心计算（不联网，不读写文件）
  data.py       下载与缓存
  config.py     配置读取与检查
  pipeline.py   串起整个流程
  plots.py      图表
  report.py     生成 RESULTS.md
scripts/race.py 赛跑图
tests/          测试
results/        滚动窗口的结果表、图表和运行记录
output/race/    赛跑图和汇总表
```

## 作者

- Allen（[@Darrenus](https://github.com/Darrenus)）
- Claude（Opus 5.6）

## 许可证

代码采用 [MIT 许可证](LICENSE)。Yahoo Finance 的数据不在此列，请遵守其使用条款。
