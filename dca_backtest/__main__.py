"""Command line entry point: python -m dca_backtest --config config.example.json"""

from __future__ import annotations

import argparse
import dataclasses

from .config import load_config
from .pipeline import run


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="dca_backtest", description=__doc__)
    parser.add_argument("--config", required=True, help="path to a JSON config file")
    parser.add_argument("--offline", action="store_true", help="reuse the cached download in data_dir")
    parser.add_argument("--end-date", help="override end_date (YYYY-MM-DD, inclusive)")
    parser.add_argument("--output-dir", help="override output_dir")
    args = parser.parse_args(argv)

    overrides = {"end_date": args.end_date, "output_dir": args.output_dir}
    cfg = dataclasses.replace(
        load_config(args.config), **{k: v for k, v in overrides.items() if v is not None}
    )
    run(cfg, offline=args.offline)


if __name__ == "__main__":
    main()
