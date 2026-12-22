"""Buy-the-dip monthly investing, against plain monthly investing and a lump sum.

Each month ``amount`` goes into a cash account. On the purchase day ``base`` is
invested, or a multiple of it when the price is far enough below its highest close
so far, never more than the cash available. Final value = holding + cash.

    python scripts/dip.py --prices data/adjusted_close.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

import race

DIP = "#00b894"
TIERS = ((0.10, 2), (0.20, 3), (0.30, 4))  # (drawdown at or beyond, multiple of base)


def multiple(drawdown: float, tiers=TIERS) -> float:
    """Multiple for a drawdown given as a positive fraction; 1 when no tier is reached."""
    # The tolerance keeps rounding noise from missing an exact hit.
    return max((m for level, m in tiers if drawdown >= level - 1e-12), default=1)


def buy_the_dip(prices: pd.Series, amount: float, base: float, tiers=TIERS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily total value, cash and principal, plus one row per purchase."""
    p = prices.to_numpy(float)
    rows = race.purchase_rows(prices.index)
    drawdown = 1 - p / np.maximum.accumulate(p)
    units = cash = 0.0
    trades = []
    for row in rows:
        cash += amount
        times = multiple(drawdown[row], tiers)
        spend = min(base * times, cash)
        cash -= spend
        units += spend / p[row]
        trades.append({"date": prices.index[row], "drawdown": drawdown[row], "multiple": times,
                       "wanted": base * times, "spent": spend, "units": units, "cash": cash})
    trades = pd.DataFrame(trades)
    current = np.searchsorted(rows, np.arange(len(p)), side="right") - 1
    cash_path = trades["cash"].to_numpy()[current]
    frame = pd.DataFrame(
        {"value": trades["units"].to_numpy()[current] * p + cash_path, "cash": cash_path,
         "principal": amount * (current + 1.0)},
        index=prices.index,
    )
    return frame, trades


def summarise(ticker: str, dip: pd.DataFrame, trades: pd.DataFrame, r: pd.DataFrame) -> dict:
    end, plain, lump = dip.iloc[-1], r["dca"].iloc[-1], r["lump"].iloc[-1]
    principal = end["principal"]
    return {
        "ticker": ticker,
        "start": dip.index[0].date().isoformat(),
        "end": dip.index[-1].date().isoformat(),
        "principal": principal,
        "lump_final_value": round(lump, 2),
        "dca_final_value": round(plain, 2),
        "dip_final_value": round(end["value"], 2),
        "dip_final_cash": round(end["cash"], 2),
        "dip_average_cash": round(dip["cash"].mean(), 2),
        "extra_purchases": int((trades["multiple"] > 1).sum()),
        "purchases_limited_by_cash": int((trades["spent"] < trades["wanted"] - 1e-9).sum()),
        "dca_return": round(plain / principal - 1, 6),
        "dip_return": round(end["value"] / principal - 1, 6),
        "dip_minus_dca": round(end["value"] - plain, 2),
        "dca_worst_paper_loss": round(min((r["dca"] / r["principal"] - 1).min(), 0), 6),
        "dip_worst_paper_loss": round(min((dip["value"] / dip["principal"] - 1).min(), 0), 6),
    }


def plot_all(results: dict[str, tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]], path: Path) -> None:
    rows = -(-len(results) // 2)
    with plt.rc_context(race.STYLE):
        fig, axes = plt.subplots(rows, 2, figsize=(12, 2.9 * rows + 1), squeeze=False, layout="constrained")
        for ax in axes.flat[len(results):]:
            ax.set_visible(False)
        for ax, (ticker, (r, dip, _)) in zip(axes.flat, results.items()):
            ax.plot(r.index, r["principal"], color=race.PRINCIPAL, lw=1.2, ls="--", drawstyle="steps-post")
            ax.plot(r.index, r["lump"], color=race.LUMP, lw=1.3)
            ax.plot(r.index, r["dca"], color=race.DCA, lw=1.6)
            ax.plot(dip.index, dip["value"], color=DIP, lw=1.6)
            race.style_axes(ax)
            ax.set_title(ticker, loc="left", fontsize=11, fontweight="bold")
            ax.set_title(f"lump ${r['lump'].iloc[-1] / 1000:.1f}k   DCA ${r['dca'].iloc[-1] / 1000:.1f}k   "
                         f"dip ${dip['value'].iloc[-1] / 1000:.1f}k",
                         loc="right", fontsize=9, color=race.MUTED, parse_math=False)
        fig.legend(loc="outside lower center", ncols=4, frameon=False, handles=[
            Line2D([], [], color=race.LUMP, lw=2, label="Lump sum on day one"),
            Line2D([], [], color=race.DCA, lw=2, label="Plain monthly investing (DCA)"),
            Line2D([], [], color=DIP, lw=2, label="Buy the dip (holding + cash)"),
            Line2D([], [], color=race.PRINCIPAL, lw=1.5, ls="--", label="Principal paid in"),
        ])
        fig.suptitle("Buying more after a drop vs plain monthly investing (vertical scales differ)",
                     x=0.01, ha="left", fontsize=13, fontweight="bold")
        fig.savefig(path, dpi=160, facecolor="white")
        plt.close(fig)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prices", default="data/adjusted_close.csv", help="wide CSV of adjusted closes")
    parser.add_argument("--amount", type=float, default=1000, help="monthly deposit into cash, in dollars")
    parser.add_argument("--base", type=float, default=600, help="normal monthly purchase, in dollars")
    parser.add_argument("--output-dir", default="output/race")
    args = parser.parse_args(argv)
    if not 0 < args.base <= args.amount:
        parser.error("--base must be above 0 and no more than --amount")

    prices = race.load_prices(args.prices)
    results = {t: (race.race(prices[t], args.amount), *buy_the_dip(prices[t], args.amount, args.base)) for t in prices}
    summary = pd.DataFrame([summarise(t, dip, trades, r) for t, (r, dip, trades) in results.items()])
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "dip_summary.csv", index=False)
    plot_all(results, out / "dip_all.png")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
