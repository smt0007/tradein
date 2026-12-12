# =============================================================================
# sprint5_run.py
# Sprint 5 verification: run momentum + volatility analysis on 3 H1 pairs
# and print a clean report for each.
#
# Run from the project root:
#   python sprint5_run.py
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from momentum.momentum_engine import get_momentum_analysis


COMBOS = [
    ("EURUSD", "H1"),
    ("GBPUSD", "H1"),
    ("USDJPY", "H1"),
]

LINE = "═" * 29


def _print_block(result: dict) -> None:
    """Render a single momentum/volatility result as the spec'd block."""

    symbol = result["symbol"]
    timeframe = result["timeframe"]
    rsi = result.get("rsi", {}) or {}
    macd = result.get("macd", {}) or {}
    vol = result.get("volatility", {}) or {}

    overall = result.get("overall", "Neutral")

    # RSI line: "61.4  (Neutral zone, Rising)"
    rsi_val = rsi.get("rsi")
    rsi_zone = rsi.get("rsi_zone", "?")
    rsi_dir = rsi.get("rsi_direction", "?")
    rsi_line = f"{rsi_val}  ({rsi_zone} zone, {rsi_dir})" if rsi_val is not None else "n/a"

    # MACD line: "+0.000821  Histogram: +0.000198"
    macd_val = macd.get("macd")
    hist_val = macd.get("histogram")
    macd_sign = "+" if (macd_val is not None and macd_val >= 0) else ""
    hist_sign = "+" if (hist_val is not None and hist_val >= 0) else ""
    macd_line = (
        f"{macd_sign}{macd_val}  Histogram: {hist_sign}{hist_val}"
        if macd_val is not None and hist_val is not None
        else "n/a"
    )

    # ATR line: "0.00084  (1.2x average)"
    atr_val = vol.get("atr")
    atr_ratio = vol.get("atr_ratio")
    atr_line = f"{atr_val}  ({atr_ratio}x average)" if atr_val is not None else "n/a"

    vol_state = vol.get("volatility", "?")
    tradeable = vol.get("tradeable", False)
    recommendation = vol.get("recommendation", "")
    tradeable_line = (
        f"Yes \u2014 {recommendation}" if tradeable else f"No \u2014 {recommendation}"
    )

    print(LINE)
    print(f"{symbol}  |  {timeframe}")
    print(LINE)
    print(f"Overall momentum : {overall}")
    print()
    print(f"RSI      : {rsi_line}")
    print(f"Divergence: {rsi.get('divergence', 'None')}")
    print(f"RSI signal: {rsi.get('signal', 'Neutral')}")
    print()
    print(f"MACD     : {macd_line}")
    print(f"Crossover : {macd.get('crossover', 'None')}")
    print(f"Momentum  : {macd.get('momentum', 'Mixed')}")
    print()
    print(f"ATR      : {atr_line}")
    print(f"Volatility: {vol_state}")
    print(f"Tradeable : {tradeable_line}")


def main() -> None:
    try:
        for symbol, timeframe in COMBOS:
            try:
                result = get_momentum_analysis(symbol, timeframe)
            except Exception as exc:
                print(LINE)
                print(f"{symbol}  |  {timeframe}")
                print(LINE)
                print(f"ERROR analysing {symbol} {timeframe}: {exc!r}")
                continue

            _print_block(result)
            print()

    except Exception as exc:
        print(f"FATAL in sprint5_run: {exc!r}")


if __name__ == "__main__":
    main()
