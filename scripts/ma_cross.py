"""Moving-average timing with monthly deposits, against plain DCA and a lump sum.

Each month ``amount`` goes into cash. While the fast moving average is above the slow
one, all cash is invested; while it is below, everything is sold. The signal is
checked every trading day using averages up to the *previous* close, and the trade
happens at the current close, so no future price is used. Final value = holding + cash.

The averages need prices from before the start date. Fetch them once:

    python scripts/ma_cross.py --prices data/adjusted_close.csv --download-warmup
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

import race

CROSS = "#f2a600"
PRICE, FAST, SLOW, GOLDEN = "#8a8a8a", "#f47230", "#6a4ce2", "#dcf3dc"


def download_warmup(prices: pd.DataFrame, since: str, path: Path) -> None:
    """Save adjusted closes from ``since`` up to and including the first day of ``prices``."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from dca_backtest.data import _history

    columns = [
        _history(t, pd.Timestamp(since), prices.index[0])["Adj Close"].rename(t) for t in prices
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.concat(columns, axis=1).to_csv(path)


def join_warmup(warmup: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    """Put the warm-up rows in front of ``prices``.

    Adjusted closes are rescaled whenever a new dividend is paid, so files downloaded
    at different times can differ by a constant factor. The shared first day fixes it.
    """
    start = prices.index[0]
    if start not in warmup.index or not set(prices) <= set(warmup):
        raise ValueError("warm-up file must cover every ticker and include the first day of the prices")
    warmup = warmup[list(prices)]
    scaled = warmup * (prices.loc[start] / warmup.loc[start])
    return pd.concat([scaled[scaled.index < start], prices])


def moving_averages(prices: pd.Series, fast: int, slow: int) -> pd.DataFrame:
    return pd.DataFrame({"fast": prices.rolling(fast).mean(), "slow": prices.rolling(slow).mean()})


def ma_cross(history: pd.Series, start: pd.Timestamp, amount: float, fast: int, slow: int) -> tuple[pd.DataFrame, int]:
    """Daily total value, cash, principal and holding flag from ``start``, plus the number of sales."""
    averages = moving_averages(history, fast, slow).shift(1)  # known before today's close
    difference = (averages["fast"] - averages["slow"]).loc[start:]
    if difference.isna().any():
        raise ValueError(f"need at least {slow} prices before {start.date()}")
    prices = history.loc[start:]
    p, gap = prices.to_numpy(float), difference.to_numpy()
    paid = np.zeros(len(p))
    paid[race.purchase_rows(prices.index)] = amount

    units = cash = 0.0
    sales = 0
    wanted = False  # an exact tie keeps the previous position
    units_at, cash_at = np.empty(len(p)), np.empty(len(p))
    for i in range(len(p)):
        cash += paid[i]
        if gap[i] != 0:
            wanted = gap[i] > 0
        if wanted and cash > 0:
            units += cash / p[i]
            cash = 0.0
        elif not wanted and units > 0:
            cash += units * p[i]
            units = 0.0
            sales += 1
        units_at[i], cash_at[i] = units, cash
    frame = pd.DataFrame(
        {"value": units_at * p + cash_at, "cash": cash_at, "principal": np.cumsum(paid), "holding": units_at > 0},
        index=prices.index,
    )
    return frame, sales


def summarise(ticker: str, cross: pd.DataFrame, sales: int, r: pd.DataFrame) -> dict:
    end, plain, lump = cross.iloc[-1], r["dca"].iloc[-1], r["lump"].iloc[-1]
    principal = end["principal"]
    return {
        "ticker": ticker,
        "start": cross.index[0].date().isoformat(),
        "end": cross.index[-1].date().isoformat(),
        "principal": principal,
        "lump_final_value": round(lump, 2),
        "dca_final_value": round(plain, 2),
        "ma_final_value": round(end["value"], 2),
        "ma_minus_dca": round(end["value"] - plain, 2),
        "dca_return": round(plain / principal - 1, 6),
        "ma_return": round(end["value"] / principal - 1, 6),
        "dca_worst_paper_loss": round(min((r["dca"] / r["principal"] - 1).min(), 0), 6),
        "ma_worst_paper_loss": round(min((cross["value"] / cross["principal"] - 1).min(), 0), 6),
        "sales": sales,
        "time_in_market": round(cross["holding"].mean(), 6),
        "holding_at_end": bool(end["holding"]),
    }


def _grid(count: int):
    rows = -(-count // 2)
    fig, axes = plt.subplots(rows, 2, figsize=(12, 2.9 * rows + 1), squeeze=False, layout="constrained")
    for ax in axes.flat[count:]:
        ax.set_visible(False)
    return fig, axes.flat


def _finish(fig, title: str, handles: list, path: Path) -> None:
    fig.legend(handles=handles, loc="outside lower center", ncols=len(handles), frameon=False)
    fig.suptitle(title, x=0.01, ha="left", fontsize=13, fontweight="bold")
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)


def plot_all(results: dict[str, tuple[pd.DataFrame, pd.DataFrame, int]], label: str, path: Path) -> None:
    with plt.rc_context(race.STYLE):
        fig, axes = _grid(len(results))
        for ax, (ticker, (r, cross, _)) in zip(axes, results.items()):
            ax.plot(r.index, r["principal"], color=race.PRINCIPAL, lw=1.2, ls="--", drawstyle="steps-post")
            ax.plot(r.index, r["lump"], color=race.LUMP, lw=1.3)
            ax.plot(r.index, r["dca"], color=race.DCA, lw=1.6)
            ax.plot(cross.index, cross["value"], color=CROSS, lw=1.8)
            race.style_axes(ax)
            ax.set_title(ticker, loc="left", fontsize=11, fontweight="bold")
            ax.set_title(f"lump ${r['lump'].iloc[-1] / 1000:.1f}k   DCA ${r['dca'].iloc[-1] / 1000:.1f}k   "
                         f"MA ${cross['value'].iloc[-1] / 1000:.1f}k",
                         loc="right", fontsize=9, color=race.MUTED, parse_math=False)
        _finish(fig, f"{label} timing vs plain monthly investing (vertical scales differ)", [
            Line2D([], [], color=race.LUMP, lw=2, label="Lump sum on day one"),
            Line2D([], [], color=race.DCA, lw=2, label="Plain monthly investing (DCA)"),
            Line2D([], [], color=CROSS, lw=2, label=f"{label} timing (holding + cash)"),
            Line2D([], [], color=race.PRINCIPAL, lw=1.5, ls="--", label="Principal paid in"),
        ], path)


def plot_prices(history: pd.DataFrame, start: pd.Timestamp, fast: int, slow: int, path: Path) -> None:
    with plt.rc_context(race.STYLE):
        fig, axes = _grid(history.shape[1])
        for ax, ticker in zip(axes, history):
            averages = moving_averages(history[ticker], fast, slow).loc[start:]
            prices = history[ticker].loc[start:]
            ax.fill_between(prices.index, 0, 1, where=averages["fast"] > averages["slow"], step="post",
                            transform=ax.get_xaxis_transform(), color=GOLDEN, lw=0, zorder=0)
            ax.plot(prices.index, prices, color=PRICE, lw=0.9)
            ax.plot(averages.index, averages["fast"], color=FAST, lw=1.4)
            ax.plot(averages.index, averages["slow"], color=SLOW, lw=1.4)
            race.style_axes(ax)
            shown = pd.concat([prices, averages], axis=1)
            ax.set_ylim(shown.min().min() * 0.95, shown.max().max() * 1.03)
            ax.yaxis.set_major_formatter(lambda v, _: f"${v:g}")
            ax.set_title(ticker, loc="left", fontsize=11, fontweight="bold")
        _finish(fig, f"Adjusted close with {fast}- and {slow}-day moving averages (axes do not start at zero)", [
            Line2D([], [], color=PRICE, lw=1.5, label="Adjusted close"),
            Line2D([], [], color=FAST, lw=2, label=f"MA{fast}"),
            Line2D([], [], color=SLOW, lw=2, label=f"MA{slow}"),
            Patch(color=GOLDEN, label=f"MA{fast} above MA{slow}"),
        ], path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prices", default="data/adjusted_close.csv", help="wide CSV of adjusted closes")
    parser.add_argument("--warmup", default="data/adjusted_close_warmup.csv", help="earlier prices, same layout")
    parser.add_argument("--download-warmup", action="store_true", help="fetch the warm-up file first")
    parser.add_argument("--warmup-since", default="2020-10-01", help="first date to fetch")
    parser.add_argument("--amount", type=float, default=1000, help="monthly deposit into cash, in dollars")
    parser.add_argument("--fast", type=int, default=20, help="days in the fast average")
    parser.add_argument("--slow", type=int, default=60, help="days in the slow average")
    parser.add_argument("--output-dir", default="output/race")
    args = parser.parse_args(argv)
    if not 0 < args.fast < args.slow:
        parser.error("need 0 < --fast < --slow")

    prices = race.load_prices(args.prices)
    start = prices.index[0]
    if args.download_warmup:
        download_warmup(prices, args.warmup_since, Path(args.warmup))
    if not Path(args.warmup).exists():
        parser.error(f"{args.warmup} not found; add --download-warmup to fetch it")
    history = join_warmup(race.load_prices(args.warmup), prices)
    results = {
        t: (race.race(prices[t], args.amount), *ma_cross(history[t], start, args.amount, args.fast, args.slow))
        for t in prices
    }
    summary = pd.DataFrame([summarise(t, cross, sales, r) for t, (r, cross, sales) in results.items()])
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "ma_cross_summary.csv", index=False)
    plot_all(results, f"MA{args.fast}/MA{args.slow}", out / "ma_cross_all.png")
    plot_prices(history, start, args.fast, args.slow, out / "price_ma_all.png")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
