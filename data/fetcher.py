# =============================================================================
# data/fetcher.py
# Yahoo Finance OHLCV ingestion into the shared candle repository.
#
# Public functions
# ----------------
#   fetch_candles(symbol, interval, period) -> pd.DataFrame
#   save_candles(df, symbol, timeframe_label, session=None) -> int
#   fetch_and_store(clean_symbol, timeframe, period=None) -> int
# =============================================================================

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import yfinance as yf

from config.settings import (
    SYMBOL_NAMES,
    SYMBOLS,
    TIMEFRAME_PERIODS,
    TIMEFRAMES,
)
from core.data import save_candles as _save_candles


# yfinance interval -> internal label (e.g. "1h" -> "H1")
_INTERVAL_TO_LABEL: dict[str, str] = {v: k for k, v in TIMEFRAMES.items()}


def fetch_candles(symbol: str, interval: str, period: str) -> pd.DataFrame:
    """
    Download OHLCV candles from Yahoo Finance.

    Returns a DataFrame with lowercase columns
    ``open, high, low, close, volume`` and a UTC DatetimeIndex.
    """
    clean_name = SYMBOL_NAMES.get(symbol, symbol)
    print(f"  [FETCH] {clean_name} | interval={interval} | period={period} ...", flush=True)

    df = yf.download(
        tickers=symbol,
        period=period,
        interval=interval,
        auto_adjust=True,
        progress=False,
        threads=False,
    )

    if df is None or df.empty:
        print(f"  [WARN] No data returned for {clean_name} ({interval}).", flush=True)
        return pd.DataFrame()

    # yfinance may return a MultiIndex such as (Open, GBPUSD=X).
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.columns = [str(c).lower() for c in df.columns]

    keep = [c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]
    df = df[keep]

    price_cols = [c for c in ["open", "high", "low", "close"] if c in df.columns]
    before = len(df)
    df = df.dropna(subset=price_cols)
    dropped = before - len(df)
    if dropped:
        print(f"  [CLEAN] Dropped {dropped} incomplete rows.", flush=True)

    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    else:
        df.index = df.index.tz_convert("UTC")

    print(f"  [OK] {len(df):,} bars fetched for {clean_name} ({interval}).", flush=True)
    return df


def save_candles(df, symbol, timeframe_label, session=None) -> int:
    """Persist fetched candles. ``session`` is accepted for compatibility."""
    return _save_candles(df, symbol, timeframe_label)


def fetch_and_store(
    clean_symbol: str,
    timeframe: str,
    period: str | None = None,
    yahoo_ticker: str | None = None,
) -> int:
    """Fetch one (symbol, timeframe) and store it. Returns inserted rows."""
    if clean_symbol not in SYMBOLS and yahoo_ticker is None:
        raise ValueError(f"Unknown symbol {clean_symbol!r}")
    if timeframe not in TIMEFRAMES:
        raise ValueError(f"Unknown timeframe {timeframe!r}")

    ticker = yahoo_ticker or SYMBOLS.get(clean_symbol, f"{clean_symbol}=X")
    interval = TIMEFRAMES[timeframe]
    period = period or TIMEFRAME_PERIODS[timeframe]

    df = fetch_candles(ticker, interval, period)
    if df.empty:
        return 0
    return save_candles(df, clean_symbol, timeframe)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Refresh Yahoo Finance candles")
    parser.add_argument("--symbol", default="ALL", help="clean symbol or ALL")
    parser.add_argument("--timeframe", default="ALL", help="M15/H1/H4/D1 or ALL")
    args = parser.parse_args()

    symbols = list(SYMBOLS) if args.symbol.upper() == "ALL" else [args.symbol.upper()]
    timeframes = list(TIMEFRAMES) if args.timeframe.upper() == "ALL" else [args.timeframe.upper()]

    total = 0
    for symbol in symbols:
        for timeframe in timeframes:
            try:
                total += fetch_and_store(symbol, timeframe)
            except Exception as exc:  # keep going on a single bad job
                print(f"  [ERROR] {symbol} {timeframe}: {exc!r}", flush=True)
    print(f"\nDone. {total:,} new candles inserted.", flush=True)


if __name__ == "__main__":
    main()
