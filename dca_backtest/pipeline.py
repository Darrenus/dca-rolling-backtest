"""Data in, result files out."""

from __future__ import annotations

import json
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from . import __version__, core, data, plots, report
from .config import Config


def backtest(cfg: Config, adjusted: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Return (summary, every window, gap handling per ETF)."""
    rows, all_windows, gaps = [], [], {}
    for etf in cfg.etfs:
        prices, gaps[etf.ticker] = core.fill_short_gaps(adjusted[etf.ticker], cfg.max_fill_days)
        for months in cfg.horizons_months:
            windows, skipped = core.run_windows(
                prices, months, cfg.monthly_amount, cfg.max_schedule_slip_days
            )
            if windows.empty:
                print(f"warning: no complete {months}-month window for {etf.ticker}")
                continue
            key = {"ticker": etf.ticker, "group": etf.group, "horizon_months": months}
            rows.append({**key, **core.summarise(windows, cfg.quantiles), **skipped})
            all_windows.append(windows.assign(ticker=etf.ticker, horizon_months=months))
    if not rows:
        raise RuntimeError("no complete windows; use more years or shorter horizons")
    return pd.DataFrame(rows), pd.concat(all_windows, ignore_index=True), gaps


def compare_benchmarks(cfg: Config, adjusted: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    """ETF against index on a matched basis: with dividends for total-return
    indexes, without dividends for price indexes."""
    rows = []
    for etf in cfg.etfs:
        b = etf.benchmark
        if b is None:
            rows.append({"ticker": etf.ticker, "index_name": etf.index_name, "note": etf.benchmark_note})
            continue
        etf_prices = (adjusted if b.kind == "total_return" else close)[etf.ticker]
        pair = pd.concat([etf_prices, close[b.symbol]], axis=1, keys=["etf", "index"]).dropna()
        etf_growth, index_growth = (core.annualised_growth(pair[c]) for c in ("etf", "index"))
        row = {
            "ticker": etf.ticker,
            "index_name": etf.index_name,
            "symbol": b.symbol,
            "is_tracked_index": not b.proxy,
            "basis": b.kind,
            "common_days": len(pair),
            "etf_annualised": etf_growth,
            "index_annualised": index_growth,
            "annualised_difference": etf_growth - index_growth,
        }
        for months in cfg.horizons_months:
            for name in ("etf", "index"):
                filled, _ = core.fill_short_gaps(pair[name].reindex(close.index), cfg.max_fill_days)
                w, _ = core.run_windows(filled, months, cfg.monthly_amount, cfg.max_schedule_slip_days)
                row[f"{name}_dca_return_median_{months}m"] = w["dca_return"].median() if len(w) else None
        rows.append({**row, "note": b.note})
    return pd.DataFrame(rows)


def run(cfg: Config, offline: bool = False) -> None:
    started = datetime.now(timezone.utc)
    if not offline:
        data.download(cfg)
    adjusted, close, meta = data.load(cfg)
    summary, windows, gaps = backtest(cfg, adjusted)
    benchmarks = compare_benchmarks(cfg, adjusted, close)

    metadata = [
        {"ticker": e.ticker, **meta["etfs"].get(e.ticker, {}), "tracked_index": e.index_name}
        for e in cfg.etfs
    ]
    run_id = started.strftime("%Y%m%dT%H%M%SZ")
    manifest = {
        "run_id": run_id,
        "offline": offline,
        "parameters": cfg.to_dict(),
        "data": {
            **{k: v for k, v in meta.items() if k != "etfs"},
            "first_session": adjusted.index[0].date().isoformat(),
            "last_session": adjusted.index[-1].date().isoformat(),
            "sessions": len(adjusted),
            "gaps": gaps,
        },
        "versions": {
            "dca_backtest": __version__,
            "python": platform.python_version(),
            **{p: version(p) for p in ("yfinance", "pandas", "numpy", "matplotlib")},
        },
    }

    out = Path(cfg.output_dir)
    (out / "runs").mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "summary.csv", index=False, float_format="%.6f")
    benchmarks.to_csv(out / "benchmarks.csv", index=False, float_format="%.6f")
    pd.DataFrame(metadata).to_csv(out / "etf_metadata.csv", index=False)
    (out / "runs" / f"{run_id}.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    # Per-window results are large and quick to recreate, so they stay with the raw data.
    windows.to_csv(Path(cfg.data_dir) / "windows.csv", index=False, float_format="%.6f")
    charts = plots.draw_all(cfg, summary, windows, out / "charts")
    (out / "RESULTS.md").write_text(
        report.render(cfg, summary, benchmarks, metadata, manifest, charts), encoding="utf-8"
    )
    print(f"{len(windows)} windows; results written to {out}/")
