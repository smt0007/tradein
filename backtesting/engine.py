# =============================================================================
# backtesting/engine.py
# Compatibility adapter.
#
# The real implementation lives in core.backtest / core.strategy so that the
# backtest and the live runner share exactly the same rules.  This module keeps
# the old public names used by sprint9_run.py.
# =============================================================================

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd

from core.backtest import BacktestConfig, simulate
from core.data import load_candles
from core.indicators import add_indicators
from core.strategy import StrategyConfig


def load_and_prepare(symbol: str, timeframe: str, limit: int | None = None) -> pd.DataFrame:
    """Load candles + indicators with a ``timestamp`` column (legacy shape)."""
    df = load_candles(symbol, timeframe, limit=limit)
    if df.empty:
        return df
    df = add_indicators(df)
    df = df.reset_index().rename(columns={"index": "timestamp"})
    if "timestamp" not in df.columns:
        df.insert(0, "timestamp", df.index)
    return df


def run_backtest(
    symbol: str,
    timeframe: str,
    rr: float = 2.0,
    start_pct: float = 0.3,
) -> list[dict] | None:
    """Run the unified strategy and return legacy-shaped trade dictionaries."""
    h1 = load_candles(symbol, timeframe)
    if h1.empty:
        return None
    d1 = load_candles(symbol, "D1") if timeframe != "D1" else None

    cfg = StrategyConfig(target_rr=rr, min_rr=min(1.5, rr))
    result = simulate(
        h1,
        d1,
        strategy_cfg=cfg,
        bt_cfg=BacktestConfig(),
        start_index=int(len(h1) * start_pct),
    )

    trades = []
    for t in result["trades"]:
        trades.append(
            {
                "timestamp": t["entry_time"],
                "signal": t["signal"],
                "entry": t["entry"],
                "sl": t["stop_loss"],
                "tp": t["take_profit"],
                "outcome": t["outcome"],
                "pips": t["pips"],
                "bars_held": t["bars_held"],
                "pnl_usd": t["pnl_usd"],
                "r_multiple": t["r_multiple"],
            }
        )
    return trades


def calculate_metrics(trades: list[dict]) -> dict:
    """Legacy metrics shape expected by sprint9_run.py."""
    if not trades:
        return {
            "total_trades": 0, "wins": 0, "losses": 0, "win_rate": 0.0,
            "total_pips": 0.0, "avg_win_pips": 0.0, "avg_loss_pips": 0.0,
            "profit_factor": 0.0, "max_drawdown_pips": 0.0,
            "max_consecutive_losses": 0, "avg_bars_held": 0.0,
        }

    wins = [t for t in trades if t["outcome"] == "WIN"]
    losses = [t for t in trades if t["outcome"] != "WIN"]
    total = len(trades)

    gross_win = sum(t["pips"] for t in wins)
    gross_loss = abs(sum(t["pips"] for t in losses))

    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    max_consec = 0
    current = 0
    for trade in trades:
        equity += trade["pips"]
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
        if trade["outcome"] != "WIN":
            current += 1
            max_consec = max(max_consec, current)
        else:
            current = 0

    return {
        "total_trades": total,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(len(wins) / total * 100, 1),
        "total_pips": round(sum(t["pips"] for t in trades), 1),
        "avg_win_pips": round(float(np.mean([t["pips"] for t in wins])), 1) if wins else 0.0,
        "avg_loss_pips": round(float(np.mean([t["pips"] for t in losses])), 1) if losses else 0.0,
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else 999.0,
        "max_drawdown_pips": round(max_dd, 1),
        "max_consecutive_losses": max_consec,
        "avg_bars_held": round(float(np.mean([t["bars_held"] for t in trades])), 1),
    }


__all__ = ["load_and_prepare", "run_backtest", "calculate_metrics"]
