# 股票、债券、黄金组合定投：QQQ / TLT / GLD / IEF

每月第一个交易日定投 1000 美元，比较全仓 QQQ 和按 60/30/10 分配到股票、债券、黄金的组合，看大跌时少亏多少、收益少多少。

> 个人学习用的小实验，不构成投资建议。

## 结果（2004-11-18 到 2026-12-21，共投入 26.6 万美元）

| | 全仓 QQQ | QQQ/TLT/GLD 60/30/10 | QQQ/IEF/GLD 60/30/10 | 等权 1/3 | 风险平价 |
|---|---|---|---|---|---|
| 资金加权年化（IRR） | 17.1% | 12.3% | 12.5% | 10.1% | 7.2% |
| 2008 回撤 | -53% | -29% | -30% | -20% | -12% |
| 2022 回撤 | -35% | -32% | -27% | -21% | -19% |

组合都是每年再平衡；等权和风险平价用 QQQ/IEF/GLD。

- 2022 年长期国债 TLT 和股票一起大跌，换成中期国债 IEF 后组合少跌约 5 个百分点。
- 不再平衡的话，股票占比越涨越大，2022 年跌得和 QQQ 差不多（QQQ/IEF/GLD 不再平衡 -33%）。
- 越抗跌的收益越低。风险平价平均配 QQQ 20%、IEF 57%、GLD 23%，本质是保守组合；实际的风险平价基金通常加杠杆来补收益，这里没有加。
- 样本外分段（2005–2012、2013–2020、2021–2026 各自从零开始定投）里，等权只在 2005–2012 领先，后两段都是股票越多收益越高。
- 回撤按时间加权净值算，不含每月新投入的钱。

完整数字：[bt/output/bt_full.csv](bt/output/bt_full.csv)、[bt/output/bt_segments.csv](bt/output/bt_segments.csv)；风险平价每年的权重在 [bt/output/bt_weights.csv](bt/output/bt_weights.csv)。

![组合定投和全仓 QQQ](hand/output/portfolio_dca.png)

## 两层结构

- **引擎层**（[bt/run_bt.py](bt/run_bt.py)）：固定代码，撮合、估值、再平衡交给开源回测库 [bt](https://github.com/pmorissette/bt)。
- **策略层**（[bt/strategy.yaml](bt/strategy.yaml)）：标的、比例、再平衡规则、时间段。换实验只改这个文件。`weights` 可以写固定比例，也可以写 `equal`（等权）或 `inv_vol`（风险平价：按再平衡日之前 252 个交易日波动率的倒数分配，每年 1 月重算；历史不足 60 天时先用等权）。

bt 按仓位比例分配，没有现成的「每月存钱」。这里用一个自定义 Algo：每月第一个交易日用 `adjust(1000, flow=True)` 把钱作为外部资金加进去（不影响时间加权净值），再按比例分别买入。每年再平衡在每年第一个交易日调回目标比例。允许零碎股，不计手续费和税。

[hand/portfolio_dca.py](hand/portfolio_dca.py) 是不用框架的手写版（只有 TLT 组合），和 bt 版的结果在小数点后第四位以内一致，用来互相核对。

## 复现

```bash
pip install -r portfolio/bt/requirements.txt
python portfolio/fetch_prices.py          # 写入 data/portfolio_prices_adj.csv（data/ 不提交）
python portfolio/bt/run_bt.py             # 结果写到 portfolio/bt/output/
```

本次用的价格文件 SHA-256 是 `ebec1cb6f53dc074c6209d48308009a036266bb55689df2c8f7598240ff7c345`。同一份价格文件连跑两次，输出逐字节相同。Yahoo 会随新分红回头调整复权价，重新下载后末位小数可能略有出入。
