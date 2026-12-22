"""Load and validate the JSON configuration."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from pathlib import Path

BENCHMARK_KINDS = ("total_return", "price")


def _build(cls, raw: dict, where: str):
    """Construct a dataclass, rejecting misspelled keys instead of ignoring them."""
    unknown = set(raw) - {f.name for f in fields(cls)}
    if unknown:
        raise ValueError(f"unknown key(s) in {where}: {', '.join(sorted(unknown))}")
    return cls(**raw)


@dataclass(frozen=True)
class Benchmark:
    symbol: str
    kind: str  # "total_return" or "price" (excludes dividends)
    proxy: bool = False  # True when this is not the index the fund tracks
    note: str = ""

    def __post_init__(self):
        if self.kind not in BENCHMARK_KINDS:
            raise ValueError(f"benchmark kind must be one of {BENCHMARK_KINDS}, got {self.kind!r}")


@dataclass(frozen=True)
class Etf:
    ticker: str
    group: str = ""
    index_name: str | None = None
    benchmark: Benchmark | None = None
    benchmark_note: str = ""


@dataclass(frozen=True)
class Config:
    etfs: list[Etf]
    years: int = 5
    end_date: str | None = None  # inclusive ISO date; None = last completed US session
    monthly_amount: float = 1000.0
    horizons_months: list[int] = field(default_factory=lambda: [12, 24, 36])
    quantiles: list[float] = field(default_factory=lambda: [0.05, 0.25, 0.5, 0.75, 0.95])
    max_fill_days: int = 3
    max_schedule_slip_days: int = 5
    data_dir: str = "data"
    output_dir: str = "results"

    def __post_init__(self):
        tickers = [e.ticker for e in self.etfs]
        if not tickers or len(set(tickers)) != len(tickers):
            raise ValueError("etfs must be a non-empty list of unique tickers")
        if self.years <= 0 or self.monthly_amount <= 0:
            raise ValueError("years and monthly_amount must be positive")
        if not self.horizons_months or any(
            not isinstance(h, int) or h < 1 for h in self.horizons_months
        ):
            raise ValueError("horizons_months must be a non-empty list of positive integers")
        if 0.5 not in self.quantiles or any(not 0 <= q <= 1 for q in self.quantiles):
            raise ValueError("quantiles must lie in [0, 1] and include 0.5")
        if self.max_fill_days < 0 or self.max_schedule_slip_days < 0:
            raise ValueError("max_fill_days and max_schedule_slip_days cannot be negative")
        if self.end_date is not None:
            date.fromisoformat(self.end_date)

    def to_dict(self) -> dict:
        return asdict(self)


def parse_config(raw: dict) -> Config:
    raw = dict(raw)
    etfs = []
    for item in raw.get("etfs", []):
        item = dict(item)
        if item.get("benchmark"):
            item["benchmark"] = _build(Benchmark, item["benchmark"], f"{item.get('ticker')}.benchmark")
        etfs.append(_build(Etf, item, f"etfs[{item.get('ticker')}]"))
    raw["etfs"] = etfs
    return _build(Config, raw, "config")


def load_config(path: str | Path) -> Config:
    return parse_config(json.loads(Path(path).read_text(encoding="utf-8")))
