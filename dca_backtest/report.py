"""Render RESULTS.md from the computed tables."""

from __future__ import annotations

import pandas as pd

from .config import Config


def _pct(x, digits: int = 1) -> str:
    return "—" if x is None or pd.isna(x) else f"{x * 100:.{digits}f}%"


def _table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def render(cfg: Config, summary, benchmarks, metadata, manifest, charts) -> str:
    d = manifest["data"]
    lo, hi = (f"p{q * 100:g}" for q in (min(cfg.quantiles), max(cfg.quantiles)))
    parts = [
        "# 回测结果",
        "> 本文件由程序自动生成，请勿手改。各列含义和局限见 [README](../README.md)。",
        f"- 数据区间：{d['first_session']} 至 {d['last_session']}，共 {d['sessions']} 个交易日\n"
        f"- 每月定投：{cfg.monthly_amount:g} 美元，分红再投入，不计税费和交易成本\n"
        f"- 完整参数：[runs/{manifest['run_id']}.json](runs/{manifest['run_id']}.json)",
        "**这些窗口高度重叠，百分比不能当作未来的概率。**「不重叠窗口」一列是首尾相接最多能放下几个窗口，"
        "大致对应真正独立的观察次数。",
    ]
    for months in cfg.horizons_months:
        rows = [
            [
                r.ticker, r.windows, r.nonoverlapping_windows, _pct(r.dca_prob_profit),
                _pct(r[f"dca_return_{lo}"]), _pct(r["dca_return_p50"]), _pct(r[f"dca_return_{hi}"]),
                _pct(r["dca_xirr_p50"]), _pct(r["dca_worst_float_min"]),
                _pct(r["lump_return_p50"]), _pct(r["lump_worst_float_min"]), _pct(r.dca_beats_lump),
            ]
            for _, r in summary[summary["horizon_months"] == months].iterrows()
        ]
        parts += [
            f"## 持有 {months} 个月",
            _table(
                ["ETF", "窗口数", "不重叠窗口", "定投赚钱概率", f"定投收益 {lo}", "定投收益中位数",
                 f"定投收益 {hi}", "资金加权年化中位数", "定投最差浮亏", "一次性收益中位数",
                 "一次性最差浮亏", "定投胜出比例"],
                rows,
            ),
        ]
    parts.append("## 图表")
    parts += [f"### {caption}\n\n![{caption}](charts/{name})" for caption, name in charts]

    basis = {"total_return": "含分红", "price": "不含分红"}
    parts += [
        "## 与跟踪指数对比",
        "ETF 和指数按同一口径比较：指数含分红，ETF 就用复权价；指数不含分红，ETF 也用未计分红的收盘价。",
        _table(
            ["ETF", "指数数据", "口径", "ETF 年化", "指数年化", "差值", "备注"],
            [
                [
                    r.ticker,
                    "无" if pd.isna(r.symbol) else f"`{r.symbol}`" + ("" if r.is_tracked_index else "（参照，非跟踪指数）"),
                    basis.get(r.basis, "—"), _pct(r.etf_annualised), _pct(r.index_annualised),
                    _pct(r.annualised_difference, 2), r.note or "",
                ]
                for r in benchmarks.itertuples()
            ],
        ),
        "## ETF 资料",
        _table(
            ["代码", "名称", "发行商", "跟踪指数", "费率", "成立日期"],
            [
                [m["ticker"], m.get("name") or "—", m.get("issuer") or "—",
                 m["tracked_index"] or "无（主动管理）",
                 "—" if m.get("expense_ratio_pct") is None else f"{m['expense_ratio_pct']:g}%",
                 m.get("inception_date") or "—"]
                for m in metadata
            ],
        ),
    ]
    return "\n\n".join(parts) + "\n"
