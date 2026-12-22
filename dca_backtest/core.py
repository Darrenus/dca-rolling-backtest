"""Core calculations. No I/O and no network, so everything here is unit-tested."""

from __future__ import annotations

import numpy as np
import pandas as pd

DAYS_PER_YEAR = 365.0
EPSILON = 1e-9  # returns closer than this are equal; keeps rounding noise from counting as profit


def fill_short_gaps(prices: pd.Series, max_fill_days: int) -> tuple[pd.Series, dict]:
    """Forward-fill interior gaps of at most ``max_fill_days`` rows.

    Longer gaps stay entirely empty (``Series.ffill(limit=n)`` would fill their
    first n rows). Leading and trailing gaps are never filled.
    """
    missing = prices.isna()
    run_id = (missing != missing.shift()).cumsum()
    run_len = missing.groupby(run_id).transform("sum")
    first, last = prices.first_valid_index(), prices.last_valid_index()
    if first is None:
        return prices.copy(), {"filled_days": 0, "unfilled_days": len(prices)}
    interior = (prices.index > first) & (prices.index < last)
    fillable = missing & interior & (run_len <= max_fill_days)
    out = prices.where(~fillable, prices.ffill())
    return out, {"filled_days": int(fillable.sum()), "unfilled_days": int(out.isna().sum())}


def xirr(days: np.ndarray, amounts: np.ndarray, final_value: float) -> float:
    """Annualised money-weighted return.

    ``amounts`` are paid in at ``days`` (day offsets); ``final_value`` is received
    at the last element of ``days``, whose own amount may be zero. All flows but
    the last are contributions, so the root is unique and bisection is safe.
    """
    if final_value <= 0:
        return -1.0
    years = (days[-1] - days) / DAYS_PER_YEAR
    lo, hi = -20.0, 20.0  # bounds on log(1 + r)
    for _ in range(60):
        mid = (lo + hi) / 2
        if np.dot(amounts, np.exp(mid * years)) > final_value:
            hi = mid
        else:
            lo = mid
    return float(np.expm1((lo + hi) / 2))


def schedules(index: pd.DatetimeIndex, months: int, max_slip_days: int) -> tuple[np.ndarray, np.ndarray]:
    """Row positions of the monthly purchases plus the closing valuation, per start day.

    Row i belongs to the window starting on ``index[i]``. Purchase k falls on the
    first trading day on or after start + k months, always counted from the
    original start so that month-end dates do not drift. The last column is the
    valuation day, start + ``months`` months.

    Also returns a status per row: "ok", "incomplete" when the window runs past the
    data, or "gap" when a date slips by more than ``max_slip_days``.
    """
    pos = np.empty((len(index), months + 1), dtype=int)
    late = np.zeros(len(index), dtype=bool)
    for k in range(months + 1):
        targets = index + pd.DateOffset(months=k)
        pos[:, k] = index.searchsorted(targets)
        actual = index[np.minimum(pos[:, k], len(index) - 1)]
        late |= (actual - targets).days.to_numpy() > max_slip_days
    status = np.where(late, "gap", "ok")
    return pos, np.where(pos[:, -1] >= len(index), "incomplete", status)


def evaluate_window(
    prices: np.ndarray, days: np.ndarray, pos: np.ndarray, amount: float
) -> dict:
    """DCA and lump-sum outcomes for one window. ``pos`` is a row of ``schedules``."""
    start, end, buys = pos[0], pos[-1], pos[:-1]
    path = prices[start : end + 1]
    n = len(buys)
    invested_total = amount * n

    # Cumulative units and cash invested on every day of the window.
    bought = np.searchsorted(buys, np.arange(start, end + 1), side="right")
    units = np.cumsum(amount / prices[buys])[bought - 1]
    dca_float = units * path / (amount * bought) - 1
    lump_float = path / path[0] - 1

    final = units[-1] * path[-1]
    flows = np.append(np.full(n, amount), 0.0)
    lump_years = (days[end] - days[start]) / DAYS_PER_YEAR
    return {
        "invested": invested_total,
        "dca_final_value": final,
        "dca_return": final / invested_total - 1,
        "dca_xirr": xirr(days[pos], flows, final),
        "dca_worst_float": min(dca_float.min(), 0.0),
        "lump_return": lump_float[-1],
        "lump_annualised": (path[-1] / path[0]) ** (1 / lump_years) - 1,
        "lump_worst_float": min(lump_float.min(), 0.0),
    }


def run_windows(
    prices: pd.Series, months: int, amount: float, max_slip_days: int
) -> tuple[pd.DataFrame, dict]:
    """Evaluate one window per trading day. Windows touching a missing price are skipped."""
    index, values = prices.index, prices.to_numpy(float)
    days = (index - index[0]).days.to_numpy()
    missing_before = np.concatenate([[0], np.cumsum(np.isnan(values))])
    rows, skipped = [], {"skipped_incomplete": 0, "skipped_gap": 0}
    for start, (pos, status) in enumerate(zip(*schedules(index, months, max_slip_days))):
        if status != "ok":
            skipped[f"skipped_{status}"] += 1
            continue
        if missing_before[pos[-1] + 1] - missing_before[start] > 0:
            skipped["skipped_gap"] += 1
            continue
        rows.append(
            {"start": index[start], "end": index[pos[-1]], **evaluate_window(values, days, pos, amount)}
        )
    return pd.DataFrame(rows), skipped


def nonoverlapping_count(windows: pd.DataFrame) -> int:
    """How many windows fit end to end: a rough ceiling on independent observations."""
    count, free_from = 0, None
    for start, end in zip(windows["start"], windows["end"]):
        if free_from is None or start >= free_from:
            count, free_from = count + 1, end
    return count


def summarise(windows: pd.DataFrame, quantiles: list[float]) -> dict:
    """Collapse one ETF and horizon to a row of summary.csv."""
    w = windows
    out = {
        "windows": len(w),
        "nonoverlapping_windows": nonoverlapping_count(w),
        "first_start": w["start"].iloc[0].date().isoformat(),
        "last_start": w["start"].iloc[-1].date().isoformat(),
        "dca_prob_profit": (w["dca_return"] > EPSILON).mean(),
        "lump_prob_profit": (w["lump_return"] > EPSILON).mean(),
        "dca_beats_lump": (w["dca_return"] - w["lump_return"] > EPSILON).mean(),
    }
    for col in ("dca_return", "dca_xirr", "dca_worst_float", "lump_return", "lump_annualised", "lump_worst_float"):
        out[f"{col}_min"] = w[col].min()
        for q in quantiles:
            out[f"{col}_p{q * 100:g}"] = w[col].quantile(q)
        out[f"{col}_max"] = w[col].max()
    return out


def annualised_growth(prices: pd.Series) -> float:
    p = prices.dropna()
    years = (p.index[-1] - p.index[0]).days / DAYS_PER_YEAR
    return float((p.iloc[-1] / p.iloc[0]) ** (1 / years) - 1)
