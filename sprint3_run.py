# =============================================================================
# sprint3_run.py
# Sprint 3 verification: run market-structure analysis on 3 pairs across
# 2 timeframes and print a clean report for each.
#
# Run from the project root:
#   python sprint3_run.py
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from market_structure.structure import analyse_structure


# Combinations to analyse.
COMBOS = [
    ("EURUSD", "H1"),
    ("EURUSD", "D1"),
    ("GBPUSD", "H1"),
    ("GBPUSD", "D1"),
    ("USDJPY", "H1"),
    ("USDJPY", "D1"),
]

LINE = "═" * 29


def _print_block(result: dict) -> None:
    """Render a single result dict as the spec'd block."""

    trend = result.get("trend", {})
    structure = result.get("structure", {})

    highs_pat = structure.get("recent_highs_pattern", []) or []
    lows_pat = structure.get("recent_lows_pattern", []) or []
    pattern_str = " ".join(highs_pat + lows_pat) or "(no pivots)"

    score = trend.get("score", 0)
    adx = trend.get("adx", 0.0)
    strength = trend.get("trend_strength", "Unknown")
    ema_align = trend.get("ema_alignment", "Unknown")
    trend_label = trend.get("trend", "Unknown")

    last_close = result.get("last_close")
    last_candle = result.get("last_candle")

    print(LINE)
    print(f"{result['symbol']}  |  {result['timeframe']}")
    print(LINE)
    print(f"Trend       : {trend_label}")
    print(f"Score       : {score}/100")
    print(f"Strength    : {strength} (ADX {adx})")
    print(f"EMA align   : {ema_align}")
    print(f"Structure   : {pattern_str}")
    print(f"Last close  : {last_close}")
    print(f"Last candle : {last_candle}")


def main() -> None:
    try:
        for symbol, timeframe in COMBOS:
            try:
                result = analyse_structure(symbol, timeframe)
            except Exception as exc:
                # One bad pair shouldn't abort the whole batch.
                print(LINE)
                print(f"{symbol}  |  {timeframe}")
                print(LINE)
                print(f"ERROR analysing {symbol} {timeframe}: {exc!r}")
                continue

            _print_block(result)
            print()

    except Exception as exc:
        print(f"FATAL in sprint3_run: {exc!r}")


if __name__ == "__main__":
    main()
