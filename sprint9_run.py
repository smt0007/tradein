# =============================================================================
# sprint9_run.py
# Sprint 9 verification: walk-forward backtest on 4 (pair, timeframe)
# combinations and print a results panel per pair plus a final summary.
#
# Run from the project root:
#   python sprint9_run.py
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backtesting.engine import run_backtest, calculate_metrics, load_and_prepare


COMBOS = [
    ("EURUSD", "H1"),
    ("EURUSD", "D1"),
    ("GBPUSD", "H1"),
    ("USDJPY", "H1"),
]

LINE = "=" * 45
SEP = "-" * 45


def _verdict(pf: float) -> tuple[str, str]:
    """Return (icon, message) for the verdict line."""
    if pf >= 1.3:
        return ("\u2705", f"PROFITABLE \u2014 Profit factor {pf:.2f} > 1.3")
    if pf >= 1.0:
        return ("\u26a0\ufe0f ", f"MARGINAL \u2014 Profit factor {pf:.2f} between 1.0 and 1.3")
    return ("\u274c", f"UNPROFITABLE \u2014 Profit factor {pf:.2f} < 1.0 \u2014 do NOT trade live")


def _summary_marker(pf: float) -> str:
    if pf >= 1.3:
        return "\u2705 Trade"
    if pf >= 1.0:
        return "\u26a0\ufe0f  Review"
    return "\u274c Skip"


def _print_pair_panel(symbol: str, timeframe: str, trades: list, metrics: dict) -> None:
    """Render the spec'd results block for one combination."""

    # Period — derive from the prepared dataframe so the start/end dates
    # reflect the data actually walked, not the entire raw fetch.
    df = load_and_prepare(symbol, timeframe)
    if not df.empty:
        period_start = str(df["timestamp"].iloc[0])[:10]
        period_end = str(df["timestamp"].iloc[-1])[:10]
    else:
        period_start = period_end = "?"

    total_trades = metrics["total_trades"]
    if total_trades == 0:
        print(LINE)
        print(f"{symbol}  |  {timeframe}  |  Backtest Results")
        print(LINE)
        print("(no trades produced — system had no qualifying setups)")
        print(LINE)
        return

    win_rate = metrics["win_rate"]
    total_pips = metrics["total_pips"]
    avg_win = metrics["avg_win_pips"]
    avg_loss = metrics["avg_loss_pips"]
    pf = metrics["profit_factor"]
    max_dd = metrics["max_drawdown_pips"]
    max_consec = metrics["max_consecutive_losses"]
    avg_bars = metrics["avg_bars_held"]

    pips_sign = "+" if total_pips >= 0 else ""
    avg_loss_str = f"-{abs(avg_loss):.1f}" if avg_loss > 0 else f"{avg_loss:.1f}"

    print(LINE)
    print(f"{symbol}  |  {timeframe}  |  Backtest Results")
    print(LINE)
    print(f"Period     : {period_start}  \u2192  {period_end}")
    print(f"Trades     : {total_trades}")
    print(SEP)
    print(f"Win rate   : {win_rate}%")
    print(f"Total pips : {pips_sign}{total_pips}")
    print(SEP)
    print(f"Avg winner : +{avg_win:.1f} pips")
    print(f"Avg loser  : {avg_loss_str} pips")
    print(f"Profit fac : {pf:.2f}")
    print(SEP)
    print(f"Max DD     : -{max_dd:.1f} pips")
    print(f"Max consec : {max_consec} losses")
    print(f"Avg hold   : {avg_bars} bars")
    print(SEP)
    icon, msg = _verdict(pf)
    print("Verdict:")
    print(f"  {icon} {msg}")


def _print_summary(rows: list[tuple]) -> None:
    """rows: list of (symbol, timeframe, metrics)."""

    print()
    print(LINE)
    print("SUMMARY")
    print(LINE)
    print(f"{'Pair':<10} {'TF':<5} {'Trades':>6}  {'WinRate':>7}  {'PF':>5}  Result")
    print(SEP)
    for symbol, timeframe, metrics in rows:
        marker = _summary_marker(metrics["profit_factor"])
        print(
            f"{symbol:<10} {timeframe:<5} "
            f"{metrics['total_trades']:>6}  "
            f"{metrics['win_rate']:>6}%  "
            f"{metrics['profit_factor']:>5.2f}  {marker}"
        )


def main() -> None:
    summary_rows: list[tuple] = []

    try:
        for symbol, timeframe in COMBOS:
            try:
                trades = run_backtest(symbol, timeframe, rr=1.5)
                if trades is None:
                    print(LINE)
                    print(f"{symbol}  |  {timeframe}  |  Backtest Results")
                    print(LINE)
                    print("(insufficient data — skipped)")
                    print()
                    continue

                metrics = calculate_metrics(trades)
                _print_pair_panel(symbol, timeframe, trades, metrics)
                print()
                summary_rows.append((symbol, timeframe, metrics))

            except Exception as exc:
                print(LINE)
                print(f"{symbol}  |  {timeframe}  |  Backtest Results")
                print(LINE)
                print(f"ERROR: {exc!r}")
                print()

        if summary_rows:
            _print_summary(summary_rows)

    except Exception as exc:
        print(f"FATAL in sprint9_run: {exc!r}")


if __name__ == "__main__":
    main()