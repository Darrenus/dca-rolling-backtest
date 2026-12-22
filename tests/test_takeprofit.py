import pandas as pd
import pytest

import race
import takeprofit

INDEX = pd.to_datetime(["2023-01-02", "2023-02-02", "2023-03-02", "2023-03-20"])


def test_take_profit_by_hand():
    # Buy 10 units at 10. At 13 the holding is worth exactly 1.3x cost: sell half for 65,
    # leaving 5 units with cost 50, then buy 100/13. At 13 again: 165 against cost 150, no sale.
    tp, sales = takeprofit.take_profit(pd.Series([10.0, 13, 13, 26], index=INDEX), 100, 1.3, 0.5)
    units = 5 + 200 / 13
    assert sales == 1
    assert tp["cash"].tolist() == pytest.approx([0, 65, 65, 65])
    assert tp["principal"].tolist() == [100, 200, 300, 300]
    assert tp["value"].iloc[-1] == pytest.approx(units * 26 + 65)


def test_selling_and_buying_do_not_change_total_value_by_themselves():
    tp, _ = takeprofit.take_profit(pd.Series([10.0, 20, 20, 20], index=INDEX), 100, 1.3, 1 / 3)
    assert tp["value"].tolist() == pytest.approx([100, 300, 400, 400])


def test_never_triggered_equals_plain_dca():
    prices = pd.Series([10.0, 11, 9, 12], index=INDEX)
    tp, sales = takeprofit.take_profit(prices, 100, 5, 1 / 3)
    assert sales == 0
    assert tp["value"].tolist() == pytest.approx(race.race(prices, 100)["dca"].tolist())


def test_script_writes_files(tmp_path):
    index = pd.bdate_range("2023-01-02", "2023-12-29", name="Date")
    pd.DataFrame({"AAA": range(100, 100 + len(index))}, index=index).to_csv(tmp_path / "p.csv")
    takeprofit.main(["--prices", str(tmp_path / "p.csv"), "--output-dir", str(tmp_path / "out")])
    assert {f.name for f in (tmp_path / "out").iterdir()} == {"takeprofit_all.png", "takeprofit_summary.csv"}
