import numpy as np
import pandas as pd
import pytest

import dip
import ma_cross
import oos
import race
import takeprofit


def frame(until="2021-12-21", tickers=oos.TICKERS):
    index = pd.bdate_range("1999-09-01", until, name="Date")
    rng = np.random.default_rng(1)
    return pd.DataFrame({t: 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, len(index)))) for t in tickers}, index=index)


def test_parameters_match_the_original_scripts(tmp_path):
    prices = frame()[["SPY"]]
    window = prices.loc["2001-01-01":"2005-12-31"]
    window.to_csv(tmp_path / "p.csv")
    prices.loc[:window.index[0]].to_csv(tmp_path / "w.csv")
    common = ["--prices", str(tmp_path / "p.csv"), "--output-dir", str(tmp_path)]
    takeprofit.main(common)
    dip.main(common)
    ma_cross.main([*common, "--warmup", str(tmp_path / "w.csv")])
    values, _ = oos.run_window(prices["SPY"], "2001-01-01", "2005-12-31")
    final = values.iloc[-1]
    assert final["takeprofit"] == pytest.approx(pd.read_csv(tmp_path / "takeprofit_summary.csv")["takeprofit_final_value"][0], abs=0.01)
    assert final["dip"] == pytest.approx(pd.read_csv(tmp_path / "dip_summary.csv")["dip_final_value"][0], abs=0.01)
    assert final["ma_cross"] == pytest.approx(pd.read_csv(tmp_path / "ma_cross_summary.csv")["ma_final_value"][0], abs=0.01)


def test_window_ignores_prices_after_its_end():
    s = frame()["SPY"]
    changed = s.copy()
    changed.loc["2006-01-01":] *= 5
    a, _ = oos.run_window(s, "2001-01-01", "2005-12-31")
    b, _ = oos.run_window(changed, "2001-01-01", "2005-12-31")
    pd.testing.assert_frame_equal(a, b)


def test_script_writes_files_with_a_late_listing(tmp_path):
    prices = frame()
    prices.loc[:"2000-05-25", "IWM"] = np.nan
    prices.to_csv(tmp_path / "p.csv")
    oos.main(["--prices", str(tmp_path / "p.csv"), "--output-dir", str(tmp_path / "out")])
    s = pd.read_csv(tmp_path / "out" / "oos_summary.csv")
    assert len(s) == 5 * 4 * 5
    assert set(s.loc[s["window"] != oos.FULL, "principal"]) == {60000}
    assert (tmp_path / "out" / "oos_2001_2021.png").exists()


def test_gap_after_listing_is_rejected(tmp_path):
    prices = frame()
    prices.iloc[500, 0] = np.nan
    prices.to_csv(tmp_path / "p.csv")
    with pytest.raises(ValueError, match="SPY"):
        oos.load(tmp_path / "p.csv")
