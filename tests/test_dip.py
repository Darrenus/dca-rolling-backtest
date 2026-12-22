import pandas as pd
import pytest

import dip
import race

INDEX = pd.to_datetime(["2023-01-02", "2023-02-02", "2023-03-02", "2023-04-03"])


@pytest.mark.parametrize("drawdown, expected", [
    (0, 1), (0.0999, 1), (0.10, 2), (0.1999, 2), (0.20, 3), (0.2999, 3), (0.30, 4), (0.9, 4),
])
def test_tiers(drawdown, expected):
    assert dip.multiple(drawdown) == expected


def test_buy_the_dip_by_hand():
    # Drops of 0%, 10%, 30%, 20% from the high of 100.
    # Cash before buying: 1000, 1400, 1200, 1000. Wanted: 600, 1200, 2400, 1800.
    f, trades = dip.buy_the_dip(pd.Series([100.0, 90, 70, 80], index=INDEX), 1000, 600)
    assert trades["multiple"].tolist() == [1, 2, 4, 3]
    assert trades["spent"].tolist() == pytest.approx([600, 1200, 1200, 1000])
    assert f["cash"].tolist() == pytest.approx([400, 200, 0, 0])
    assert f["principal"].tolist() == [1000, 2000, 3000, 4000]
    assert f["value"].iloc[-1] == pytest.approx((6 + 1200 / 90 + 1200 / 70 + 1000 / 80) * 80)


def test_drawdown_uses_daily_highs_and_never_future_prices():
    # The high of 100 falls between purchase days; the later 200 must not matter.
    index = pd.to_datetime(["2023-01-02", "2023-01-10", "2023-02-02", "2023-02-10"])
    _, trades = dip.buy_the_dip(pd.Series([50.0, 100, 85, 200], index=index), 1000, 600)
    assert trades["drawdown"].tolist() == pytest.approx([0, 0.15])


def test_base_equal_to_amount_matches_plain_dca():
    prices = pd.Series([100.0, 60, 90, 120], index=INDEX)
    f, _ = dip.buy_the_dip(prices, 1000, 1000)
    assert f["value"].tolist() == pytest.approx(race.race(prices, 1000)["dca"].tolist())


def test_script_writes_files(tmp_path):
    index = pd.bdate_range("2023-01-02", "2023-12-29", name="Date")
    pd.DataFrame({"AAA": range(100, 100 + len(index))}, index=index).to_csv(tmp_path / "p.csv")
    dip.main(["--prices", str(tmp_path / "p.csv"), "--output-dir", str(tmp_path / "out")])
    assert {f.name for f in (tmp_path / "out").iterdir()} == {"dip_all.png", "dip_summary.csv"}
