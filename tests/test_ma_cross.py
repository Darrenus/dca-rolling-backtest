import numpy as np
import pandas as pd
import pytest

import ma_cross
import race


def series(values, start="2023-01-02"):
    return pd.Series(np.asarray(values, float), index=pd.bdate_range(start, periods=len(values), name="Date"))


def test_cross_by_hand():
    # MA1 against MA2: yesterday's close against the mean of the last two closes,
    # which means "invested today if yesterday closed above the day before".
    s = series([10, 11, 12, 9, 8, 16])
    f, sales = ma_cross.ma_cross(s, s.index[2], 100, 1, 2)
    # Row 2: yesterday rose, buy at 12. Row 3: yesterday rose, keep, falls to 9.
    # Row 4: yesterday fell, sell at 8. Row 5: yesterday fell, stay out, miss the jump to 16.
    assert f["holding"].tolist() == [True, True, False, False]
    assert f["value"].tolist() == pytest.approx([100, 75, 100 * 8 / 12, 100 * 8 / 12])
    assert sales == 1


def test_future_and_same_day_prices_do_not_affect_the_decision():
    rng = np.random.default_rng(0)
    s = series(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 200))))
    changed = s.copy()
    changed.iloc[150:] *= 3
    a, _ = ma_cross.ma_cross(s, s.index[60], 1000, 5, 20)
    b, _ = ma_cross.ma_cross(changed, s.index[60], 1000, 5, 20)
    upto = s.index[150]  # the day of the change itself must still decide the same way
    assert a.loc[:upto, "holding"].tolist() == b.loc[:upto, "holding"].tolist()


def test_steady_rise_equals_plain_dca_and_steady_fall_stays_in_cash():
    up, down = series(np.linspace(100, 200, 150)), series(np.linspace(200, 100, 150))
    start = up.index[60]
    f, sales = ma_cross.ma_cross(up, start, 1000, 5, 20)
    assert sales == 0 and f["value"].tolist() == pytest.approx(race.race(up.loc[start:], 1000)["dca"].tolist())
    f, sales = ma_cross.ma_cross(down, start, 1000, 5, 20)
    assert sales == 0 and not f["holding"].any()
    assert f["value"].tolist() == f["principal"].tolist()


def test_too_little_history_is_rejected():
    s = series(np.arange(1, 50))
    with pytest.raises(ValueError, match="need at least 20"):
        ma_cross.ma_cross(s, s.index[19], 1000, 5, 20)
    ma_cross.ma_cross(s, s.index[20], 1000, 5, 20)


def test_warmup_is_rescaled_to_match():
    full = series([10, 11, 12, 13]).to_frame("AAA")
    joined = ma_cross.join_warmup(full.iloc[:3] * 0.5, full.iloc[2:])
    assert joined["AAA"].tolist() == pytest.approx([10, 11, 12, 13])


def test_script_writes_files(tmp_path):
    full = series(np.linspace(100, 200, 300)).to_frame("AAA")
    full.iloc[100:].to_csv(tmp_path / "p.csv")
    full.iloc[:101].to_csv(tmp_path / "w.csv")
    ma_cross.main(["--prices", str(tmp_path / "p.csv"), "--warmup", str(tmp_path / "w.csv"),
                   "--output-dir", str(tmp_path / "out")])
    assert {f.name for f in (tmp_path / "out").iterdir()} == {
        "ma_cross_all.png", "ma_cross_summary.csv", "price_ma_all.png"}
