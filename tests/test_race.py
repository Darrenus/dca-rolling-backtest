import pandas as pd
import pytest

import race


def test_purchases_follow_monthly_anniversaries_and_roll_forward():
    index = pd.bdate_range("2023-01-31", "2023-05-01")
    dates = index[race.purchase_rows(index)].strftime("%Y-%m-%d").tolist()
    assert dates == ["2023-01-31", "2023-02-28", "2023-03-31", "2023-05-01"]


def test_five_years_to_the_day_has_61_purchases():
    index = pd.bdate_range("2021-12-22", "2026-12-22")
    assert len(race.purchase_rows(index)) == 61


def test_race_by_hand():
    index = pd.to_datetime(["2023-01-02", "2023-01-20", "2023-02-02", "2023-02-20"])
    r = race.race(pd.Series([10.0, 4, 5, 8], index=index), 100)
    assert r["principal"].tolist() == [100, 100, 200, 200]
    assert r["dca"].tolist() == pytest.approx([100, 40, 150, 240])
    assert r["lump"].tolist() == pytest.approx([200, 80, 100, 160])
    s = race.summarise("X", r)
    assert (s["purchases"], s["principal"], s["dca_days_below_principal"]) == (2, 200, 2)
    assert s["dca_return"] == pytest.approx(0.2) and s["lump_return"] == pytest.approx(-0.2)
    assert s["dca_worst_paper_loss"] == pytest.approx(-0.6)
    assert s["dca_worst_paper_loss_date"] == "2023-01-20"


def test_script_writes_all_files(tmp_path):
    index = pd.bdate_range("2023-01-02", "2023-12-29", name="Date")
    frame = pd.DataFrame({"AAA": range(100, 100 + len(index)), "BBB": 50.0}, index=index)
    frame.to_csv(tmp_path / "p.csv")
    race.main(["--prices", str(tmp_path / "p.csv"), "--single", "AAA", "--output-dir", str(tmp_path / "out")])
    assert {f.name for f in (tmp_path / "out").iterdir()} == {"race_all.png", "race_AAA.png", "race_summary.csv"}
    s = pd.read_csv(tmp_path / "out" / "race_summary.csv").set_index("ticker")
    assert s.loc["BBB", "dca_days_below_principal"] == 0


def test_missing_prices_are_rejected(tmp_path):
    (tmp_path / "p.csv").write_text("Date,AAA\n2023-01-02,1\n2023-01-03,\n")
    with pytest.raises(ValueError, match="AAA"):
        race.load_prices(tmp_path / "p.csv")
