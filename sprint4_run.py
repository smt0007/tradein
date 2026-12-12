# =============================================================================
# sprint4_run.py
# Sprint 4 verification: run S/R analysis on 3 pairs across 2 timeframes
# and print a clean report for each.
#
# Run from the project root:
#   python sprint4_run.py
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from support_resistance.sr_engine import get_sr_levels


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
    """Render a single S/R result as the spec'd block."""

    symbol = result["symbol"]
    timeframe = result["timeframe"]
    current_price = result["current_price"]

    # Pip size depends on the price magnitude: JPY pairs quote to 2 decimals
    # so 1 pip = 0.01; everything else quotes to 4/5 decimals so 1 pip = 0.0001.
    pip_size = 0.01 if current_price is not None and current_price > 50 else 0.0001

    print(LINE)
    print(f"{symbol}  |  {timeframe}")
    print(LINE)
    print(f"Current price : {current_price}")
    print(f"ATR           : {result['atr']}")
    print()

    def _pips(level):
        if current_price is None or level is None:
            return None
        return round(abs(float(current_price) - float(level)) / pip_size, 1)

    print("Resistance levels (above price):")
    resistance = result.get("resistance", []) or []
    if resistance:
        for idx, level in enumerate(resistance, start=1):
            pip = _pips(level)
            pip_str = f"({pip} pips away)" if pip is not None else ""
            print(f"  R{idx} : {level}  {pip_str}".rstrip())
    else:
        print("  (none above current price)")

    print()
    print("Support levels (below price):")
    support = result.get("support", []) or []
    if support:
        for idx, level in enumerate(support, start=1):
            pip = _pips(level)
            pip_str = f"({pip} pips away)" if pip is not None else ""
            print(f"  S{idx} : {level}  {pip_str}".rstrip())
    else:
        print("  (none below current price)")


def main() -> None:
    try:
        for symbol, timeframe in COMBOS:
            try:
                result = get_sr_levels(symbol, timeframe)
            except Exception as exc:
                print(LINE)
                print(f"{symbol}  |  {timeframe}")
                print(LINE)
                print(f"ERROR analysing {symbol} {timeframe}: {exc!r}")
                continue

            _print_block(result)
            print()

    except Exception as exc:
        print(f"FATAL in sprint4_run: {exc!r}")


if __name__ == "__main__":
    main()
