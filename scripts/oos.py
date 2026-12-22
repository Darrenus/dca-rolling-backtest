"""Out-of-sample test: the same five approaches, parameters unchanged, on 2001-2021.

Every window starts from nothing. Only the moving averages look at prices from before
the window (up to the previous close); the buy-the-dip high counts from the window start.

    python scripts/oos.py --download
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

import dip
import ma_cross
import race
import takeprofit

TICKERS = ["SPY", "QQQ", "DIA", "IWM"]
WINDOWS = {
    "2001-2005": ("2001-01-01", "2005-12-31"),
    "2006-2010": ("2006-01-01", "2010-12-31"),
    "2011-2015": ("2011-01-01", "2015-12-31"),
    "2016-2020": ("2016-01-01", "2020-12-31"),
    "2001-2021": ("2001-01-01", "2021-12-31"),
}
FULL = "2001-2021"
# Exactly the values used on 2021-2026.
AMOUNT, DIP_BASE, THRESHOLD, FRACTION, FAST, SLOW = 1000, 600, 1.3, 1 / 3, 20, 60
STRATEGIES = {
    "lump": ("Lump sum on day one", race.LUMP, "-"),
    "dca": ("Plain monthly investing (DCA)", race.DCA, "-"),
    "dip": ("Buy the dip", dip.DIP, "-"),
    "takeprofit": ("Take-profit", takeprofit.TAKE_PROFIT, "-"),
    "ma_cross": ("MA20/MA60 timing", ma_cross.CROSS, (0, (4, 1.2))),
}


def download(path: Path, since: str = "1999-09-01", until: str = "2021-12-21") -> None:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from dca_backtest.data import _history

    columns = [_history(t, pd.Timestamp(since), pd.Timestamp(until))["Adj Close"].rename(t) for t in TICKERS]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.concat(columns, axis=1).to_csv(path)


def load(path: str | Path) -> pd.DataFrame:
    """Like race.load_prices, but a fund may start later than the others."""
    prices = pd.read_csv(path, index_col=0, parse_dates=True).sort_index()
    for t in prices:
        listed = prices[t].loc[prices[t].first_valid_index():]
        if listed.isna().any() or (listed <= 0).any():
            raise ValueError(f"missing or non-positive prices for {t}")
    return prices


def run_window(history: pd.Series, since: str, until: str) -> tuple[pd.DataFrame, pd.Series]:
    """Daily value of each strategy, and the principal paid in by the monthly ones."""
    history = history.loc[:until].dropna()
    prices = history.loc[since:]
    base = race.race(prices, AMOUNT)
    values = pd.DataFrame({
        "lump": base["lump"],
        "dca": base["dca"],
        "dip": dip.buy_the_dip(prices, AMOUNT, DIP_BASE)[0]["value"],
        "takeprofit": takeprofit.take_profit(prices, AMOUNT, THRESHOLD, FRACTION)[0]["value"],
        "ma_cross": ma_cross.ma_cross(history, prices.index[0], AMOUNT, FAST, SLOW)[0]["value"],
    })
    return values, base["principal"]


def summarise(window: str, ticker: str, values: pd.DataFrame, principal: pd.Series) -> list[dict]:
    total, rows = principal.iloc[-1], []
    for strategy in STRATEGIES:
        value = values[strategy]
        paid_in = total if strategy == "lump" else principal
        rows.append({
            "window": window,
            "ticker": ticker,
            "strategy": strategy,
            "start": values.index[0].date().isoformat(),
            "end": values.index[-1].date().isoformat(),
            "principal": total,
            "final_value": round(value.iloc[-1], 2),
            "return": round(value.iloc[-1] / total - 1, 6),
            "worst_paper_loss": round(min((value / paid_in - 1).min(), 0), 6),
            "return_minus_dca": round((value.iloc[-1] - values["dca"].iloc[-1]) / total, 6),
        })
    return rows


def plot_full(results: dict[str, tuple[pd.DataFrame, pd.Series]], path: Path) -> None:
    """The four monthly strategies. The lump sum is left to the title: it would flatten the rest."""
    shown = [s for s in STRATEGIES if s != "lump"]
    with plt.rc_context(race.STYLE):
        fig, axes = plt.subplots(2, 2, figsize=(13, 9), squeeze=False, layout="constrained")
        for ax, (ticker, (values, principal)) in zip(axes.flat, results.items()):
            ax.plot(principal.index, principal, color=race.PRINCIPAL, lw=1.2, ls=":")
            for s in shown:
                ax.plot(values.index, values[s], color=STRATEGIES[s][1], ls=STRATEGIES[s][2], lw=1.5)
            race.style_axes(ax)
            ax.xaxis.set_major_locator(plt.matplotlib.dates.YearLocator(4))
            step, last = ax.get_ylim()[1] * 0.05, float("-inf")
            for s, value in values[shown].iloc[-1].sort_values().items():
                last = max(value, last + step)
                name = {"dca": "DCA", "dip": "Dip", "takeprofit": "Take-profit", "ma_cross": "MA"}[s]
                ax.annotate(f"{name} ${value / 1000:,.0f}k", (values.index[-1], last), (6, 0),
                            textcoords="offset points", va="center", fontsize=9, annotation_clip=False)
            ax.set_title(ticker, loc="left", fontsize=11, fontweight="bold")
            ax.set_title(f"lump sum (not drawn) ${values['lump'].iloc[-1] / 1000:,.0f}k",
                         loc="right", fontsize=9, color=race.MUTED, parse_math=False)
        handles = [Line2D([], [], color=c, ls=ls, lw=2, label=n) for k, (n, c, ls) in STRATEGIES.items() if k in shown]
        handles.append(Line2D([], [], color=race.PRINCIPAL, lw=1.5, ls=":", label="Principal paid in"))
        fig.legend(handles=handles, loc="outside lower center", ncols=5, frameon=False)
        fig.suptitle("Out of sample, 2001 to 2021: $1,000 a month (vertical scales differ)",
                     x=0.01, ha="left", fontsize=13, fontweight="bold", parse_math=False)
        fig.savefig(path, dpi=160, facecolor="white")
        plt.close(fig)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prices", default="data/oos_prices.csv", help="wide CSV of adjusted closes")
    parser.add_argument("--download", action="store_true", help="fetch the prices first")
    parser.add_argument("--output-dir", default="output/oos")
    args = parser.parse_args(argv)
    if args.download:
        download(Path(args.prices))
    if not Path(args.prices).exists():
        parser.error(f"{args.prices} not found; add --download to fetch it")

    prices, rows, full = load(args.prices), [], {}
    for window, (since, until) in WINDOWS.items():
        for ticker in TICKERS:
            values, principal = run_window(prices[ticker], since, until)
            rows += summarise(window, ticker, values, principal)
            if window == FULL:
                full[ticker] = values, principal
    summary = pd.DataFrame(rows)
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "oos_summary.csv", index=False)
    plot_full(full, out / "oos_2001_2021.png")

    order = list(STRATEGIES)
    print(summary.pivot_table(index="window", columns="strategy", values="return")[order].round(3).to_string())
    five = summary[summary["window"] != FULL]
    print("\nfive-year cases (of 16) ahead of DCA:")
    print(five[five["return_minus_dca"] > 1e-9].groupby("strategy").size().reindex(order[:1] + order[2:], fill_value=0).to_string())


if __name__ == "__main__":
    main()
