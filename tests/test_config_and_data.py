import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from dca_backtest.config import load_config, parse_config
from dca_backtest.data import last_completed_session
from dca_backtest.pipeline import run

ROOT = Path(__file__).parents[1]


def test_example_config_loads():
    cfg = load_config(ROOT / "config.example.json")
    assert [e.ticker for e in cfg.etfs] == ["SPY", "VTI", "QQQ", "DIA", "IWM", "SCHD", "SMH", "ARKK"]


@pytest.mark.parametrize("bad", [
    {"montly_amount": 5}, {"horizons_months": [0]}, {"monthly_amount": 0}, {"quantiles": [0.1]},
])
def test_bad_config_is_rejected(bad):
    with pytest.raises(ValueError):
        parse_config({"etfs": [{"ticker": "SPY"}], **bad})


def test_intraday_bar_is_excluded():
    # 16:00 UTC is 11:00 in New York, mid-session; 23:30 UTC is 18:30, after the close
    assert last_completed_session(datetime(2026, 1, 7, 16, tzinfo=timezone.utc)) == pd.Timestamp("2026-01-06")
    assert last_completed_session(datetime(2026, 1, 7, 23, 30, tzinfo=timezone.utc)) == pd.Timestamp("2026-01-07")


def test_offline_run_end_to_end(tmp_path):
    days = pd.bdate_range("2022-01-03", periods=600)
    data = tmp_path / "data"
    data.mkdir()
    pd.concat([
        pd.DataFrame({"date": days, "symbol": s, "Close": 100.0 + pd.RangeIndex(600) * k,
                      "Adj Close": 100.0 + pd.RangeIndex(600) * k})
        for s, k in (("AAA", 0.1), ("^IDX", 0.11))
    ]).to_csv(data / "prices.csv", index=False)
    (data / "metadata.json").write_text(json.dumps({"etfs": {"AAA": {"name": "Test fund"}}}))
    cfg = parse_config({
        "etfs": [{"ticker": "AAA", "benchmark": {"symbol": "^IDX", "kind": "total_return"}}],
        "horizons_months": [12], "data_dir": str(data), "output_dir": str(tmp_path / "out"),
    })
    run(cfg, offline=True)
    summary = pd.read_csv(tmp_path / "out" / "summary.csv")
    assert summary.loc[0, "dca_prob_profit"] == 1
    assert "Test fund" in (tmp_path / "out" / "RESULTS.md").read_text(encoding="utf-8")
    assert len(list((tmp_path / "out" / "runs").glob("*.json"))) == 1
    assert len(list((tmp_path / "out" / "charts").glob("*.png"))) == 5
