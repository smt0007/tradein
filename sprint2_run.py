# =============================================================================
# sprint2_run.py
# Sprint 2 verification: compute EMA/RSI/MACD/ATR/ADX for EURUSD H1 and
# print the last 5 enriched rows plus a summary line.
#
# Run from the project root:
#   python sprint2_run.py
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from indicators.engine import get_analysis


def main() -> None:
    SYMBOL = "EURUSD"
    TIMEFRAME = "H1"
    LIMIT = 300

    try:
        df = get_analysis(SYMBOL, TIMEFRAME, LIMIT)

        if df.empty:
            print("No data returned from get_analysis().")
            return

        # Columns to display, in the order requested.
        display_cols = ["ema20", "ema50", "ema200", "rsi", "macd", "atr", "adx"]
        # Keep only columns that actually exist (defensive — never KeyError).
        display_cols = [c for c in display_cols if c in df.columns]

        print(f"\nLast 5 rows of indicators for {SYMBOL} {TIMEFRAME} (limit={LIMIT}):")
        print("-" * 70)
        print(df[display_cols].tail(5).to_string())
        print("-" * 70)
        print(f"Indicators calculated for {len(df)} candles")

    except Exception as exc:
        print(f"ERROR in sprint2_run: {exc!r}")


if __name__ == "__main__":
    main()
