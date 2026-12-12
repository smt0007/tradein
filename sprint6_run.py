# =============================================================================
# sprint6_run.py
# Sprint 6 verification: run the confluence engine on 3 H1 pairs and print
# a clean panel for each.
#
# Run from the project root:
#   python sprint6_run.py
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from confluence.confluence_engine import get_confluence


COMBOS = [
    ("EURUSD", "H1"),
    ("GBPUSD", "H1"),
    ("USDJPY", "H1"),
]

# Borders use box-drawing characters; double-line on top/bottom, single in
# between, so the panel renders as a clean rectangle.
TOP = "\u2554" + "\u2550" * 38 + "\u2557"
MID = "\u2560" + "\u2550" * 38 + "\u2563"
BOT = "\u255a" + "\u2550" * 38 + "\u255d"


def _line(text: str) -> str:
    """Format a single panel row, padded to the inner width."""

    # The full panel is 40 columns wide; inner width is 38. We pad to 38
    # so the right border sits at column 40.
    inner = f"  {text}"
    return "\u2551" + inner.ljust(38) + "\u2551"


def _print_panel(result: dict) -> None:
    """Render a single confluence result as a boxed panel."""

    if not result:
        print(TOP)
        print(_line("ERROR: empty result"))
        print(BOT)
        return

    symbol = result["symbol"]
    timeframe = result["timeframe"]
    signal = result.get("signal", "WAIT")
    confidence = result.get("confidence", 0)
    reasons = result.get("reasons", []) or []

    entry = result.get("entry")
    stop_loss = result.get("stop_loss")
    tp1 = result.get("take_profit_1")
    tp2 = result.get("take_profit_2")
    risk_pips = result.get("risk_pips")
    reward_pips = result.get("reward_pips")
    rr = result.get("rr_ratio")

    print(TOP)
    print(_line(f"   {symbol}  |  {timeframe}"))
    print(MID)
    print(_line(f"  Signal     : {signal}"))
    print(_line(f"  Confidence : {confidence}/100"))
    print(MID)
    print(_line("  SCORING BREAKDOWN"))
    for r in reasons:
        # Pad reasons to fit the panel inner width; truncate if necessary.
        # Strip the leading emoji-space padding so columns line up.
        display = r.replace("\u2705 ", "✅ ").replace("\u274c ", "❌ ").replace(
            "\u26a0\ufe0f  ", "\u26a0\ufe0f  "
        )
        # Truncate display to avoid overflowing the right border.
        max_len = 36
        if len(display) > max_len:
            display = display[: max_len - 1] + "\u2026"
        print(_line(f"  {display}"))
    print(MID)
    print(_line("  TRADE SETUP"))

    def _fmt_pips(p):
        return f"{p} pips" if p is not None else "n/a"

    print(_line(f"  Entry       : {entry}"))
    print(_line(f"  Stop Loss   : {stop_loss}  ({_fmt_pips(risk_pips)})"))
    print(_line(f"  Take Profit1: {tp1}  ({_fmt_pips(reward_pips)})"))
    print(_line(f"  Take Profit2: {tp2}"))
    if rr is not None:
        rr_str = f"1 : {rr}" if rr >= 1 else f"1 : {rr}  (unfavorable)"
    else:
        rr_str = "n/a"
    print(_line(f"  Risk/Reward : {rr_str}"))
    print(BOT)


def main() -> None:
    try:
        for symbol, timeframe in COMBOS:
            try:
                result = get_confluence(symbol, timeframe)
            except Exception as exc:
                print(TOP)
                print(_line(f"   {symbol}  |  {timeframe}"))
                print(MID)
                print(_line(f"  ERROR: {exc!r}"))
                print(BOT)
                continue

            _print_panel(result)
            print()

    except Exception as exc:
        print(f"FATAL in sprint6_run: {exc!r}")


if __name__ == "__main__":
    main()
