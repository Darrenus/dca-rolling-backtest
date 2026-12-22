"""Monthly investing with a take-profit rule, against plain monthly investing.

On every purchase day, before buying: if the holding is worth at least
``threshold`` times its cost, sell ``fraction`` of it and keep the proceeds as cash
for good. Then buy as usual. Final value = holding + cash.

    python scripts/takeprofit.py --prices data/adjusted_close.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

import race

TAKE_PROFIT = "#f47230"


def take_profit(prices: pd.Series, amount: float, threshold: float, fraction: float) -> tuple[pd.DataFrame, int]:
    """Daily total value, cash and principal, plus the number of sales."""
    p = prices.to_numpy(float)
    rows = race.purchase_rows(prices.index)
    units = cost = cash = 0.0
    sales = 0
    units_at, cash_at = [], []
    for row in rows:
        # The tolerance keeps rounding noise from missing an exact hit.
        if units > 0 and units * p[row] >= cost * threshold * (1 - 1e-12):
            cash += units * fraction * p[row]
            units *= 1 - fraction
            cost *= 1 - fraction
            sales += 1
        units += amount / p[row]
        cost += amount
        units_at.append(units)
        cash_at.append(cash)
    current = np.searchsorted(rows, np.arange(len(p)), side="right") - 1
    cash_path = np.array(cash_at)[current]
    frame = pd.DataFrame(
        {"value": np.array(units_at)[current] * p + cash_path, "cash": cash_path,
         "principal": amount * (current + 1.0)},
        index=prices.index,
    )
    return frame, sales


def summarise(ticker: str, tp: pd.DataFrame, sales: int, dca: pd.DataFrame) -> dict:
    end, plain = tp.iloc[-1], dca["dca"].iloc[-1]
    principal = end["principal"]
    return {
        "ticker": ticker,
        "start": tp.index[0].date().isoformat(),
        "end": tp.index[-1].date().isoformat(),
        "principal": principal,
        "dca_final_value": round(plain, 2),
        "takeprofit_final_value": round(end["value"], 2),
        "takeprofit_final_cash": round(end["cash"], 2),
        "sales": sales,
        "dca_return": round(plain / principal - 1, 6),
        "takeprofit_return": round(end["value"] / principal - 1, 6),
        "takeprofit_minus_dca": round(end["value"] - plain, 2),
        "dca_worst_paper_loss": round(min((dca["dca"] / dca["principal"] - 1).min(), 0), 6),
        "takeprofit_worst_paper_loss": round(min((tp["value"] / tp["principal"] - 1).min(), 0), 6),
    }


def plot_all(results: dict[str, tuple[pd.DataFrame, pd.DataFrame, int]], path: Path) -> None:
    rows = -(-len(results) // 2)
    with plt.rc_context(race.STYLE):
        fig, axes = plt.subplots(rows, 2, figsize=(12, 2.9 * rows + 1), squeeze=False, layout="constrained")
        for ax in axes.flat[len(results):]:
            ax.set_visible(False)
        for ax, (ticker, (dca, tp, sales)) in zip(axes.flat, results.items()):
            ax.plot(dca.index, dca["principal"], color=race.PRINCIPAL, lw=1.2, ls="--", drawstyle="steps-post")
            ax.plot(dca.index, dca["dca"], color=race.DCA, lw=1.6)
            ax.plot(tp.index, tp["value"], color=TAKE_PROFIT, lw=1.6)
            race.style_axes(ax)
            ax.set_title(ticker, loc="left", fontsize=11, fontweight="bold")
            ax.set_title(f"DCA ${dca['dca'].iloc[-1] / 1000:.1f}k   take-profit ${tp['value'].iloc[-1] / 1000:.1f}k   "
                         f"{sales} sales", loc="right", fontsize=9, color=race.MUTED, parse_math=False)
        fig.legend(loc="outside lower center", ncols=3, frameon=False, handles=[
            Line2D([], [], color=race.DCA, lw=2, label="Plain monthly investing (DCA)"),
            Line2D([], [], color=TAKE_PROFIT, lw=2, label="With take-profit (holding + cash)"),
            Line2D([], [], color=race.PRINCIPAL, lw=1.5, ls="--", label="Principal paid in"),
        ])
        fig.suptitle("Monthly investing with and without take-profit (vertical scales differ)",
                     x=0.01, ha="left", fontsize=13, fontweight="bold")
        fig.savefig(path, dpi=160, facecolor="white")
        plt.close(fig)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prices", default="data/adjusted_close.csv", help="wide CSV of adjusted closes")
    parser.add_argument("--amount", type=float, default=1000, help="monthly contribution in dollars")
    parser.add_argument("--threshold", type=float, default=1.3, help="sell when value >= threshold x cost")
    parser.add_argument("--fraction", type=float, default=1 / 3, help="share of the holding to sell")
    parser.add_argument("--output-dir", default="output/race")
    args = parser.parse_args(argv)
    if args.threshold <= 1 or not 0 < args.fraction <= 1:
        parser.error("need --threshold above 1 and --fraction in (0, 1]")

    prices = race.load_prices(args.prices)
    results = {
        t: (race.race(prices[t], args.amount), *take_profit(prices[t], args.amount, args.threshold, args.fraction))
        for t in prices
    }
    summary = pd.DataFrame([summarise(t, tp, sales, dca) for t, (dca, tp, sales) in results.items()])
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "takeprofit_summary.csv", index=False)
    plot_all(results, out / "takeprofit_all.png")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
