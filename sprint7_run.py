# =============================================================================
# sprint7_run.py
# Sprint 7 verification: validate confluence signals with the risk engine
# and print a panel per pair (accepted or rejected).
#
# Run from the project root:
#   python sprint7_run.py
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from confluence.confluence_engine import get_confluence
from risk.risk_engine import validate_and_build_trade


COMBOS = [
    ("EURUSD", "H1"),
    ("GBPUSD", "H1"),
    ("USDJPY", "H1"),
]

TOP = "\u2554" + "\u2550" * 38 + "\u2557"
MID = "\u2560" + "\u2550" * 38 + "\u2563"
BOT = "\u255a" + "\u2550" * 38 + "\u255d"


def _line(text: str) -> str:
    """Format one panel row, padded to the inner width."""
    inner = f"  {text}"
    return "\u2551" + inner.ljust(38) + "\u2551"


def _print_accepted(result: dict, atr: float) -> None:
    """Render an accepted (valid=True) trade plan."""

    symbol = result["symbol"]
    timeframe = result["timeframe"]
    grade = result["quality"]

    entry = result["entry"]
    sl = result["stop_loss"]
    tp1 = result["take_profit_1"]
    tp2 = result["take_profit_2"]
    risk_pips = result["risk_pips"]
    reward_pips = result["reward_pips"]
    rr = result["rr_ratio"]
    adjusted = result["rr_adjusted"]

    pos = result["position"]
    balance = pos["account_balance"]
    risk_amount = pos["risk_amount"]
    lot = pos["lot_size"]
    risk_pct = pos["risk_pct"]

    print(TOP)
    print(_line(f"  {symbol}  |  {timeframe}    Grade: {grade}"))
    print(MID)
    print(_line(f"  Signal     : {result['signal']}"))
    print(_line(f"  Confidence : {result['confidence']}/100"))
    print(MID)
    print(_line("  TRADE PARAMETERS"))
    print(_line(f"  Entry       : {entry}"))
    print(_line(f"  Stop Loss   : {sl}  ({risk_pips} pips)"))

    tp1_line = f"  Take Profit1: {tp1}  ({reward_pips} pips)"
    if adjusted:
        tp1_line += "  \u2190 ATR adjusted"
    print(_line(tp1_line))
    print(_line(f"  Take Profit2: {tp2}"))
    rr_str = f"1 : {rr}" if rr is not None else "n/a"
    print(_line(f"  Risk/Reward : {rr_str}"))
    print(MID)
    print(_line("  POSITION SIZING"))
    print(_line(f"  Account     : ${balance:,.0f}"))
    print(_line(f"  Risk        : {risk_pct}%  (${risk_amount:,.2f})"))
    print(_line(f"  Lot size    : {lot} lots"))
    print(MID)
    if adjusted:
        print(_line("  \u26a0\ufe0f  TP adjusted to meet min R/R"))
    else:
        # Empty middle divider line so the box still closes cleanly.
        print(_line(""))
    print(BOT)


def _print_rejected(result: dict) -> None:
    """Render a rejected (valid=False) trade plan."""

    symbol = result.get("symbol", "?")
    timeframe = result.get("timeframe", "?")
    reason = result.get("reason", "Unknown")

    print(TOP)
    print(_line(f"  {symbol}  |  {timeframe}    REJECTED"))
    print(MID)
    print(_line(f"  Reason: {reason}"))
    print(BOT)


def main() -> None:
    try:
        for symbol, timeframe in COMBOS:
            try:
                # 1. Get confluence.
                confluence = get_confluence(symbol, timeframe)
                if not confluence:
                    print(TOP)
                    print(_line(f"  {symbol}  |  {timeframe}    REJECTED"))
                    print(MID)
                    print(_line("  Reason: No confluence result"))
                    print(BOT)
                    continue

                # 2. Pull ATR from the confluence result (it's not a top-level
                #    field in the current confluence dict, so we leave it as
                #    None and let the risk engine fall back to the pip-based
                #    TP formula).
                atr = confluence.get("atr")

                # 3. Validate and build the trade.
                result = validate_and_build_trade(
                    confluence,
                    account_balance=10000.0,
                    risk_pct=1.0,
                    min_rr=1.5,
                    atr=atr,
                )

            except Exception as exc:
                print(TOP)
                print(_line(f"  {symbol}  |  {timeframe}    ERROR"))
                print(MID)
                print(_line(f"  Reason: {exc!r}"))
                print(BOT)
                continue

            if result.get("valid"):
                _print_accepted(result, atr)
            else:
                _print_rejected(result)
            print()

    except Exception as exc:
        print(f"FATAL in sprint7_run: {exc!r}")


if __name__ == "__main__":
    main()
