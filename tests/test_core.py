import numpy as np
import pandas as pd
import pytest

from dca_backtest import core


def series(values, start="2020-01-01", freq="D"):
    return pd.Series(np.asarray(values, float), index=pd.date_range(start, periods=len(values), freq=freq))


def test_short_gap_is_filled_and_long_gap_left_whole():
    s = series([1, np.nan, np.nan, 4, np.nan, np.nan, np.nan, 8])
    out, stats = core.fill_short_gaps(s, 2)
    assert out.iloc[:4].tolist() == [1, 1, 1, 4]
    assert out.iloc[4:7].isna().all()
    assert stats == {"filled_days": 2, "unfilled_days": 3}


def test_leading_and_trailing_gaps_are_not_filled():
    out, _ = core.fill_short_gaps(series([np.nan, 2, np.nan]), 5)
    assert out.isna().tolist() == [True, False, True]


def test_xirr_single_flow_matches_closed_form():
    assert core.xirr(np.array([0, 730]), np.array([100.0, 0]), 121) == pytest.approx(0.10)


def test_xirr_two_flows_matches_quadratic():
    # 100(1+r)^2 + 100(1+r) = 231 has the root r = 10%
    assert core.xirr(np.array([0, 365, 730]), np.array([100.0, 100, 0]), 231) == pytest.approx(0.10)


def test_xirr_loss():
    assert core.xirr(np.array([0, 365]), np.array([100.0, 0]), 50) == pytest.approx(-0.5)


def test_schedule_uses_next_trading_day_and_month_end_does_not_drift():
    index = pd.bdate_range("2023-01-02", "2023-06-30")
    pos = core.schedules(index, 3, 5)[0][index.get_loc("2023-01-31")]
    # Feb 28 is a Tuesday, Mar 31 a Friday, Apr 30 a Sunday (so Monday, May 1)
    assert index[pos].strftime("%Y-%m-%d").tolist() == ["2023-01-31", "2023-02-28", "2023-03-31", "2023-05-01"]


def test_schedule_rejects_incomplete_window_and_excessive_slip():
    index = pd.date_range("2023-01-01", "2023-06-30")
    assert core.schedules(index, 6, 5)[1][0] == "incomplete"
    holed = index[(index < "2023-02-01") | (index > "2023-02-10")]
    assert core.schedules(holed, 3, 5)[1][0] == "gap"


def test_window_by_hand():
    # Buy 100 at price 10 (10 units) and at price 5 (20 units); finish at price 8.
    r = core.evaluate_window(np.array([10.0, 4, 5, 8]), np.array([0, 10, 30, 60]), np.array([0, 2, 3]), 100)
    assert r["invested"] == 200
    assert r["dca_final_value"] == pytest.approx(240)
    assert r["dca_return"] == pytest.approx(0.20)
    assert r["dca_worst_float"] == pytest.approx(-0.60)  # day 1: 40 against 100 invested
    assert r["lump_return"] == pytest.approx(-0.20)
    assert r["lump_worst_float"] == pytest.approx(-0.60)


def test_steady_growth_gives_the_same_annual_rate_for_both_methods():
    growth = 1.08 ** (np.arange(800) / 365)
    w, skipped = core.run_windows(series(growth), 12, 1000, 5)
    assert np.allclose(w["dca_xirr"], 0.08) and np.allclose(w["lump_annualised"], 0.08)
    assert (w["lump_return"] > w["dca_return"]).all()
    assert np.allclose(w["dca_worst_float"], 0)
    assert (w["invested"] == 12000).all()
    assert len(w) + skipped["skipped_incomplete"] == 800


def test_flat_price_is_not_counted_as_profit():
    w, _ = core.run_windows(series(np.full(500, 7.0)), 12, 1000, 5)
    s = core.summarise(w, [0.5])
    assert s["dca_prob_profit"] == 0 and s["dca_return_p50"] == pytest.approx(0)


def test_windows_touching_a_gap_are_skipped():
    values = np.ones(500)
    values[50] = np.nan
    w, skipped = core.run_windows(series(values), 12, 1000, 5)
    assert skipped["skipped_gap"] == 51
    assert w["start"].min() == pd.Timestamp("2020-01-01") + pd.Timedelta(days=51)


def test_nonoverlapping_count():
    w, _ = core.run_windows(series(np.ones(1100)), 12, 1000, 5)  # just over three years
    assert core.nonoverlapping_count(w) == 3
