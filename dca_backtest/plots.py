"""Static charts. Labels are in English so no CJK font is required."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import PercentFormatter

from .config import Config

DCA, LUMP = "#257de0", "#f47230"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
STYLE = {
    "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED,
    "ytick.color": INK, "axes.edgecolor": GRID, "axes.spines.top": False,
    "axes.spines.right": False, "axes.spines.left": False, "axes.grid": True,
    "grid.color": GRID, "axes.axisbelow": True, "xtick.major.size": 0, "ytick.major.size": 0,
}


def _facets(cfg: Config, summary: pd.DataFrame, sharex: bool):
    horizons = sorted(summary["horizon_months"].unique())
    fig, axes = plt.subplots(
        1, len(horizons), figsize=(3.7 * len(horizons) + 0.8, 0.42 * len(cfg.etfs) + 2.1),
        sharey=True, sharex=sharex, squeeze=False, layout="constrained",
    )
    tickers = [e.ticker for e in cfg.etfs]
    for ax, months in zip(axes[0], horizons):
        ax.set_title(f"{months}-month windows", loc="left", fontsize=10, color=MUTED)
        ax.set_yticks(range(len(tickers)), tickers)
        ax.set_ylim(len(tickers) - 0.5, -0.5)
        ax.grid(axis="y", visible=False)
        ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        rows = summary[summary["horizon_months"] == months].set_index("ticker")
        yield fig, ax, rows, [(i, t) for i, t in enumerate(tickers) if t in rows.index]


def _title(fig, text: str) -> None:
    fig.suptitle(text, x=0.01, ha="left", fontsize=12, fontweight="bold")


def _save(fig, path: Path) -> str:
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)
    return path.name


def _range_chart(cfg, summary, metric: str, title: str, path: Path) -> str:
    qs = sorted(cfg.quantiles)
    outer = [f"{metric}_p{q * 100:g}" for q in (qs[0], qs[-1])]
    inner = [f"{metric}_p{q * 100:g}" for q in (qs[1], qs[-2])] if len(qs) >= 5 else None
    for fig, ax, rows, items in _facets(cfg, summary, sharex=False):
        ax.axvline(0, color=MUTED, lw=1)
        for y, t in items:
            r = rows.loc[t]
            ax.plot(r[outer], [y, y], color=DCA, lw=2, alpha=0.45, solid_capstyle="round")
            if inner:
                ax.plot(r[inner], [y, y], color=DCA, lw=7, alpha=0.55, solid_capstyle="round")
            ax.plot(r[f"{metric}_p50"], y, "o", ms=8, color=DCA, mec="white", mew=1.5)
            ax.annotate(f"{r[f'{metric}_p50']:.0%}", (r[f"{metric}_p50"], y), (0, 7),
                        textcoords="offset points", ha="center", fontsize=8)
    note = f"dot = median, line = p{qs[0] * 100:g} to p{qs[-1] * 100:g}"
    if inner:
        note += f", thick bar = p{qs[1] * 100:g} to p{qs[-2] * 100:g}"
    fig.supxlabel(note, fontsize=9, color=MUTED)
    _title(fig, title)
    return _save(fig, path)


def _profit_chart(cfg, summary, path: Path) -> str:
    for fig, ax, rows, items in _facets(cfg, summary, sharex=True):
        for y, t in items:
            p = rows.loc[t, "dca_prob_profit"]
            ax.barh(y, p, height=0.55, color=DCA)
            ax.annotate(f"{p:.0%}", (p, y), (4, 0), textcoords="offset points", va="center", fontsize=9)
        ax.set_xlim(0, 1.15)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
    fig.supxlabel("share of (overlapping) windows ending above the amount invested", fontsize=9, color=MUTED)
    _title(fig, "How often monthly investing ended in profit")
    return _save(fig, path)


def _lump_chart(cfg, summary, path: Path) -> str:
    for fig, ax, rows, items in _facets(cfg, summary, sharex=False):
        ax.axvline(0, color=MUTED, lw=1)
        for y, t in items:
            a, b = rows.loc[t, ["dca_return_p50", "lump_return_p50"]]
            ax.plot([a, b], [y, y], color="#bdbdbd", lw=2, zorder=1)
            first = y == items[0][0]
            ax.plot(a, y, "o", ms=9, color=DCA, mec="white", mew=1.5, label="Monthly (DCA)" if first else None)
            ax.plot(b, y, "D", ms=8, color=LUMP, mec="white", mew=1.5, label="Lump sum" if first else None)
            for value, other in ((a, b), (b, a)):
                right = value >= other
                ax.annotate(f"{value:.0%}", (value, y), (8 if right else -8, 0), textcoords="offset points",
                            ha="left" if right else "right", va="center", fontsize=8,
                            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1}, zorder=2)
        ax.margins(x=0.22)
        handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncols=2, frameon=False)
    _title(fig, "Median total return: monthly investing vs lump sum")
    return _save(fig, path)


def _start_date_chart(cfg, windows, path: Path) -> str:
    months = min(windows["horizon_months"])
    cols = 4
    rows = -(-len(cfg.etfs) // cols)
    fig, axes = plt.subplots(rows, cols, figsize=(12, 2.3 * rows + 0.9), sharex=True, sharey=True,
                             squeeze=False, layout="constrained")
    subset = windows[windows["horizon_months"] == months]
    for ax in axes.flat[len(cfg.etfs):]:
        ax.set_visible(False)
    for ax, etf in zip(axes.flat, cfg.etfs):
        w = subset[subset["ticker"] == etf.ticker]
        ax.axhline(0, color=MUTED, lw=1)
        ax.plot(w["start"], w["dca_return"], color=DCA, lw=1.8)
        ax.set_title(etf.ticker, loc="left", fontsize=10, fontweight="bold")
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    fig.supxlabel("window start date", fontsize=9, color=MUTED)
    _title(fig, f"{months}-month DCA total return by start date")
    return _save(fig, path)


def draw_all(cfg: Config, summary: pd.DataFrame, windows: pd.DataFrame, folder: Path) -> list[tuple[str, str]]:
    """Write the charts and return (Chinese caption, file name) pairs for the report."""
    folder.mkdir(parents=True, exist_ok=True)
    with plt.rc_context(STYLE):
        return [
            ("定投总收益的分布", _range_chart(cfg, summary, "dca_return",
             "Monthly investing: total return on money invested", folder / "dca_return_range.png")),
            ("赚钱概率", _profit_chart(cfg, summary, folder / "profit_probability.png")),
            ("定投与一次性买入的中位数总收益", _lump_chart(cfg, summary, folder / "dca_vs_lump.png")),
            ("持有期间最差浮亏的分布", _range_chart(cfg, summary, "dca_worst_float",
             "Monthly investing: worst paper loss during the window", folder / "worst_paper_loss.png")),
            ("收益随起投日期的变化", _start_date_chart(cfg, windows, folder / "return_by_start_date.png")),
        ]
