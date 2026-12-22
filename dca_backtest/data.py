"""Download from Yahoo Finance and cache locally. Raw data stays in data_dir."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from .config import Config

PRICE_FILE, META_FILE = "prices.csv", "metadata.json"
WIDE_FILE = "adjusted_close.csv"  # one column per ETF, read by scripts/race.py


def last_completed_session(now: datetime | None = None) -> pd.Timestamp:
    """Latest date whose US session is over, so an intraday bar is never used."""
    now = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    day = now.date() if now.hour >= 18 else now.date() - timedelta(days=1)
    return pd.Timestamp(day)


def date_range(cfg: Config) -> tuple[pd.Timestamp, pd.Timestamp]:
    latest = last_completed_session()
    end = min(pd.Timestamp(cfg.end_date), latest) if cfg.end_date else latest
    return end - pd.DateOffset(years=cfg.years), end


def _history(symbol: str, start: pd.Timestamp, end: pd.Timestamp, attempts: int = 4) -> pd.DataFrame:
    import yfinance as yf

    error: Exception | None = None
    for i in range(attempts):
        try:
            df = yf.Ticker(symbol).history(
                start=start.date().isoformat(),
                end=(end + pd.Timedelta(days=1)).date().isoformat(),  # Yahoo's end is exclusive
                auto_adjust=False,
                actions=True,
            )
            if not df.empty:
                df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
                df.index.name = "date"
                df = df.reindex(columns=["Close", "Adj Close", "Dividends", "Stock Splits"])
                df.insert(0, "symbol", symbol)
                return df
        except Exception as exc:  # network and rate-limit errors: retry
            error = exc
        time.sleep(2**i)
    raise RuntimeError(f"no data for {symbol} after {attempts} attempts") from error


def _metadata(cfg: Config) -> dict:
    import yfinance as yf

    out = {}
    for etf in cfg.etfs:
        try:
            info = yf.Ticker(etf.ticker).info
        except Exception as exc:
            print(f"warning: no Yahoo metadata for {etf.ticker}: {exc}")
            info = {}
        inception = info.get("fundInceptionDate")
        out[etf.ticker] = {
            "name": info.get("longName"),
            "issuer": info.get("fundFamily"),
            "expense_ratio_pct": info.get("netExpenseRatio"),
            "category": info.get("category"),
            "inception_date": (
                datetime.fromtimestamp(inception, timezone.utc).date().isoformat() if inception else None
            ),
            "currency": info.get("currency"),
        }
    return out


def download(cfg: Config) -> None:
    start, end = date_range(cfg)
    symbols = [e.ticker for e in cfg.etfs]
    symbols += [e.benchmark.symbol for e in cfg.etfs if e.benchmark]
    frames = []
    for symbol in dict.fromkeys(symbols):
        print(f"downloading {symbol}")
        frames.append(_history(symbol, start, end))
    meta = {
        "source": "Yahoo Finance via yfinance",
        "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "requested_start": start.date().isoformat(),
        "requested_end": end.date().isoformat(),
        "etfs": _metadata(cfg),
    }
    folder = Path(cfg.data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    prices = pd.concat(frames)
    prices.to_csv(folder / PRICE_FILE)
    wide = prices.pivot(columns="symbol", values="Adj Close")[[e.ticker for e in cfg.etfs]]
    wide.dropna(how="all").to_csv(folder / WIDE_FILE)
    (folder / META_FILE).write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load(cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Return (adjusted close, unadjusted close, download metadata), one column per symbol.

    Rows are the union of the ETFs' trading days, so a day missing for one fund
    shows up as a gap rather than disappearing.
    """
    folder = Path(cfg.data_dir)
    path = folder / PRICE_FILE
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run once without --offline")
    raw = pd.read_csv(path, parse_dates=["date"])
    tickers = [e.ticker for e in cfg.etfs]
    needed = set(tickers) | {e.benchmark.symbol for e in cfg.etfs if e.benchmark}
    absent = needed - set(raw["symbol"])
    if absent:
        raise ValueError(f"cached data lacks {sorted(absent)}; run again without --offline")
    calendar = pd.DatetimeIndex(sorted(raw.loc[raw["symbol"].isin(tickers), "date"].unique()))
    adjusted = raw.pivot(index="date", columns="symbol", values="Adj Close").reindex(calendar)
    close = raw.pivot(index="date", columns="symbol", values="Close").reindex(calendar)
    meta = json.loads((folder / META_FILE).read_text(encoding="utf-8"))
    meta["prices_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return adjusted, close, meta
