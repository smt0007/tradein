# =============================================================================
# scripts/run_backtest.py
# Run the unified strategy backtest with realistic costs.
#
# Examples:
#   python scripts/run_backtest.py
#   python scripts/run_backtest.py --rr 2.0 --breakeven 1.0
#   python scripts/run_backtest.py --symbol EURUSD --timeframe H1 --json out.json
# =============================================================================

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import MIN_RR, TARGET_RR
from core.backtest import BacktestConfig, run_backtest
from core.strategy import StrategyConfig


def verdict(metrics: dict, min_trades: int = 60) -> tuple[str, str]:
    trades = metrics["total_trades"]
    pf = metrics["profit_factor"]
    dd = metrics["max_drawdown_pct"]

    if trades < min_trades:
        return "INSUFFICIENT", f"only {trades} trades (need >= {min_trades})"
    if pf >= 1.5 and dd <= 12:
        return "STRONG", f"PF {pf:.2f}, max DD {dd:.1f}%"
    if pf >= 1.3 and dd <= 18:
        return "USABLE", f"PF {pf:.2f}, max DD {dd:.1f}%"
    if pf >= 1.1:
        return "MARGINAL", f"PF {pf:.2f}, max DD {dd:.1f}%"
    return "REJECT", f"PF {pf:.2f}, max DD {dd:.1f}%"


def main() -> int:
    parser = argparse.ArgumentParser(description="PTM unified backtest")
    parser.add_argument("--symbol", default="GBPUSD")
    parser.add_argument("--timeframe", default="H1")
    parser.add_argument("--rr", type=float, default=TARGET_RR,
                        help=f"target reward/risk (default {TARGET_RR})")
    parser.add_argument("--breakeven", type=float, default=0.0,
                        help="move stop to entry at N R (0 disables)")
    parser.add_argument("--spread", type=float, default=None, help="spread in pips")
    parser.add_argument("--slippage", type=float, default=None, help="slippage in pips")
    parser.add_argument("--start", type=float, default=0.15,
                        help="fraction of history reserved for indicator warmup")
    parser.add_argument("--json", default=None, help="write full result JSON")
    args = parser.parse_args()

    strategy_cfg = StrategyConfig(
        target_rr=args.rr,
        min_rr=min(MIN_RR, args.rr),
        breakeven_at_r=args.breakeven,
    )
    bt_cfg = BacktestConfig()
    if args.spread is not None:
        bt_cfg = BacktestConfig(spread_pips=args.spread)
    if args.slippage is not None:
        bt_cfg = BacktestConfig(
            spread_pips=bt_cfg.spread_pips,
            slippage_pips=args.slippage,
        )

    result = run_backtest(
        args.symbol,
        args.timeframe,
        strategy_cfg,
        bt_cfg,
    )
    metrics = result["metrics"]

    print("=" * 62)
    print(f"  {args.symbol} {args.timeframe} — Unified Strategy Backtest")
    print("=" * 62)
    print(f"Period        : {result['start']} -> {result['end']}  ({result['bars']} bars)")
    print(f"Costs         : spread {bt_cfg.spread_pips} pips, slippage {bt_cfg.slippage_pips} pips")
    print(f"Risk          : {bt_cfg.risk_pct}% / trade | initial ${bt_cfg.initial_equity:,.0f}")
    print("-" * 62)
    print(f"Trades        : {metrics['total_trades']}")
    print(f"Win rate      : {metrics['win_rate']}%")
    print(f"Profit factor : {metrics['profit_factor']}")
    print(f"Total return  : {metrics['total_return_pct']}%")
    print(f"Max drawdown  : {metrics['max_drawdown_pct']}%")
    print(f"Total pips    : {metrics['total_pips']}")
    print(f"Expectancy    : {metrics['expectancy_r']} R / trade")
    print(f"Avg win/loss  : {metrics['avg_win_r']}R / {metrics['avg_loss_r']}R")
    print(f"Max consec L  : {metrics['max_consecutive_losses']}")
    print(f"Avg hold      : {metrics['avg_bars_held']} bars")
    print(f"Sharpe/trade  : {metrics['sharpe_per_trade']}")
    print(f"Final equity  : ${result['final_equity']:,.2f}")
    print("-" * 62)
    level, detail = verdict(metrics)
    print(f"Verdict       : {level} — {detail}")
    print("=" * 62)

    if result["trades"]:
        print("\nLast 10 trades:")
        for trade in result["trades"][-10:]:
            print(
                f"  {trade['entry_time']}  {trade['signal']:<4} "
                f"entry={trade['entry']:.5f} exit={trade['exit']:.5f} "
                f"{trade['pips']:+.1f}p  ${trade['pnl_usd']:+.2f}  "
                f"{trade['exit_reason']}  score={trade['score']}"
            )

    if args.json:
        serializable = {
            **result,
            "equity_curve": [
                (str(ts), float(value)) for ts, value in result["equity_curve"]
            ],
            "start": str(result["start"]),
            "end": str(result["end"]),
        }
        Path(args.json).write_text(json.dumps(serializable, indent=2, default=str), encoding="utf-8")
        print(f"\nFull result written to {args.json}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
