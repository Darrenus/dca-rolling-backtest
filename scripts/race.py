"""Race monthly investing against a lump sum over the whole price history.

Reads a wide CSV of adjusted closes (a date column, then one column per ticker) and
draws three lines per ETF: DCA market value, cumulative principal, lump-sum value.

    python scripts/race.py --prices data/adjusted_close.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter

DCA, LUMP, PRINCIPAL, UNDERWATER = "#257de0", "#ec4647", "#7a7a7a", "#9dc8f7"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
STYLE = {
    "text.color": INK, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID,
    "xtick.major.size": 0, "ytick.major.size": 0,
}
LEGEND = [
    Line2D([], [], color=LUMP, lw=2, label="Lump sum on day one"),
    Line2D([], [], color=DCA, lw=2, label="Monthly investing (DCA)"),
    Line2D([], [], color=PRINCIPAL, lw=1.5, ls="--", label="Principal paid in (DCA)"),
]


def load_prices(path: str | Path) -> pd.DataFrame:
    prices = pd.read_csv(path, index_col=0, parse_dates=True).sort_index()
    if prices.empty or prices.index.has_duplicates:
        raise ValueError(f"{path} is empty or has duplicate dates")
    bad = [t for t in prices if prices[t].isna().any() or (prices[t] <= 0).any()]
    if bad:
        raise ValueError(f"missing or non-positive prices for {', '.join(bad)}")
    return prices


def purchase_rows(index: pd.DatetimeIndex) -> np.ndarray:
    """First trading day, then the first trading day on or after each monthly anniversary."""
    targets = []
    while (target := index[0] + pd.DateOffset(months=len(targets))) <= index[-1]:
        targets.append(target)
    return index.searchsorted(pd.DatetimeIndex(targets))


def race(prices: pd.Series, amount: float) -> pd.DataFrame:
    """Daily DCA value, cumulative principal and lump-sum value for one ETF."""
    rows = purchase_rows(prices.index)
    paid = np.zeros(len(prices))
    paid[rows] = amount
    p = prices.to_numpy(float)
    return pd.DataFrame(
        {"dca": np.cumsum(paid / p) * p, "principal": np.cumsum(paid), "lump": paid.sum() * p / p[0]},
        index=prices.index,
    )


def summarise(ticker: str, r: pd.DataFrame) -> dict:
    end, floating = r.iloc[-1], r["dca"] / r["principal"] - 1
    under = floating < -1e-9  # ignore rounding noise on purchase days
    return {
        "ticker": ticker,
        "start": r.index[0].date().isoformat(),
        "end": r.index[-1].date().isoformat(),
        "purchases": int((r["principal"].diff().fillna(1) > 0).sum()),
        "principal": end["principal"],
        "dca_final_value": round(end["dca"], 2),
        "lump_final_value": round(end["lump"], 2),
        "dca_return": round(end["dca"] / end["principal"] - 1, 6),
        "lump_return": round(end["lump"] / end["principal"] - 1, 6),
        "trading_days": len(r),
        "dca_days_below_principal": int(under.sum()),
        "dca_worst_paper_loss": round(floating[under].min(), 6) if under.any() else 0.0,
        "dca_worst_paper_loss_date": floating.idxmin().date().isoformat() if under.any() else "",
    }


def _draw(ax, r: pd.DataFrame, lw: float) -> None:
    ax.plot(r.index, r["principal"], color=PRINCIPAL, lw=lw * 0.75, ls="--", drawstyle="steps-post")
    ax.plot(r.index, r["lump"], color=LUMP, lw=lw)
    ax.plot(r.index, r["dca"], color=DCA, lw=lw)
    style_axes(ax)


def style_axes(ax) -> None:
    ax.set_ylim(bottom=0)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v / 1000:,.0f}k"))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))


def plot_all(races: dict[str, pd.DataFrame], path: Path) -> None:
    rows = -(-len(races) // 2)
    with plt.rc_context(STYLE):
        fig, axes = plt.subplots(rows, 2, figsize=(12, 2.9 * rows + 1), squeeze=False, layout="constrained")
        for ax in axes.flat[len(races):]:
            ax.set_visible(False)
        for ax, (ticker, r) in zip(axes.flat, races.items()):
            _draw(ax, r, 1.6)
            end = r.iloc[-1]
            ax.set_title(ticker, loc="left", fontsize=11, fontweight="bold")
            ax.set_title(f"lump ${end['lump'] / 1000:.1f}k   DCA ${end['dca'] / 1000:.1f}k",
                         loc="right", fontsize=9, color=MUTED, parse_math=False)
        fig.legend(handles=LEGEND, loc="outside lower center", ncols=3, frameon=False)
        fig.suptitle("Monthly investing vs lump sum (vertical scales differ)",
                     x=0.01, ha="left", fontsize=13, fontweight="bold")
        fig.savefig(path, dpi=160, facecolor="white")
        plt.close(fig)


def plot_one(ticker: str, r: pd.DataFrame, path: Path) -> None:
    with plt.rc_context(STYLE):
        fig, ax = plt.subplots(figsize=(12, 6.5), layout="constrained")
        _draw(ax, r, 2)
        ax.fill_between(r.index, r["dca"], r["principal"], where=r["dca"] < r["principal"],
                        color=UNDERWATER, lw=0, zorder=1)
        # End labels, pushed apart if two lines finish close together.
        gap, last = ax.get_ylim()[1] * 0.045, -np.inf
        names = {"lump": ("Lump sum", LUMP), "dca": ("DCA", DCA), "principal": ("Principal", PRINCIPAL)}
        for column, value in r.iloc[-1].sort_values().items():
            name, color = names[column]
            last = max(value, last + gap)
            ax.plot(r.index[-1], value, "o", ms=7, color=color, mec="white", mew=1.5, clip_on=False)
            ax.annotate(f"{name} ${value / 1000:.1f}k", (r.index[-1], last), (10, 0),
                        textcoords="offset points", va="center", annotation_clip=False)
        handles = LEGEND + [plt.Rectangle((0, 0), 1, 1, color=UNDERWATER, label="DCA below principal")]
        ax.legend(handles=handles, loc="upper left", frameon=False)
        ax.set_title(f"{ticker}: monthly investing vs lump sum", loc="left", fontsize=13, fontweight="bold")
        fig.savefig(path, dpi=160, facecolor="white")
        plt.close(fig)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prices", default="data/adjusted_close.csv", help="wide CSV of adjusted closes")
    parser.add_argument("--amount", type=float, default=1000, help="monthly contribution in dollars")
    parser.add_argument("--single", nargs="*", default=["QQQ", "SPY"], help="tickers to draw as large charts")
    parser.add_argument("--output-dir", default="output/race")
    args = parser.parse_args(argv)

    prices = load_prices(args.prices)
    if unknown := set(args.single) - set(prices):
        parser.error(f"no prices for {', '.join(sorted(unknown))}")
    races = {ticker: race(prices[ticker], args.amount) for ticker in prices}
    summary = pd.DataFrame([summarise(t, r) for t, r in races.items()])

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "race_summary.csv", index=False)
    plot_all(races, out / "race_all.png")
    for ticker in args.single:
        plot_one(ticker, races[ticker], out / f"race_{ticker}.png")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
