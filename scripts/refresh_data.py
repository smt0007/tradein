# =============================================================================
# scripts/refresh_data.py
# Refresh Yahoo Finance candles into the shared SQLite repository.
#
# Examples:
#   python scripts/refresh_data.py --symbol GBPUSD --timeframe H1
#   python scripts/refresh_data.py --symbol ALL --timeframe ALL
# =============================================================================

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import SYMBOLS, TIMEFRAMES
from core.data import data_quality_report
from data.fetcher import fetch_and_store


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh market data")
    parser.add_argument("--symbol", default="GBPUSD")
    parser.add_argument("--timeframe", default="H1")
    args = parser.parse_args()

    symbols = list(SYMBOLS) if args.symbol.upper() == "ALL" else [args.symbol.upper()]
    timeframes = list(TIMEFRAMES) if args.timeframe.upper() == "ALL" else [args.timeframe.upper()]

    inserted = 0
    for symbol in symbols:
        for timeframe in timeframes:
            try:
                inserted += fetch_and_store(symbol, timeframe)
            except Exception as exc:
                print(f"[ERROR] {symbol} {timeframe}: {exc!r}")

    print(f"\nInserted {inserted:,} new candles.")
    print("\nData quality:")
    print(data_quality_report().to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
