# =============================================================================
# core/backtest.py
# Event-driven backtester sharing core.strategy with live execution.
#
# Fills
# -----
# * Signals are evaluated on the close of bar i.
# * Entry happens at the open of bar i+1 with spread + slippage.
# * Stops/targets are checked intrabar.  If both are touched in the same bar,
#   the stop is assumed to fill first (conservative).
# * Gaps through a level fill at the bar open, not the level.
# =============================================================================

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

import numpy as np
import pandas as pd

from config.settings import (
    ACCOUNT_BALANCE,
    COMMISSION_PER_LOT,
    MAX_HOLD_BARS,
    MAX_NOTIONAL_MULTIPLE,
    PIP_SIZE,
    RISK_PCT,
    SLIPPAGE_PIPS,
    SPREAD_PIPS,
)
from core.data import load_candles
from core.strategy import (
    StrategyConfig,
    build_plan,
    evaluate_arrays,
    htf_bias_series,
    make_arrays,
    prepare_frames,
)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BacktestConfig:
    initial_equity: float = ACCOUNT_BALANCE
    risk_pct: float = RISK_PCT
    spread_pips: float = SPREAD_PIPS
    slippage_pips: float = SLIPPAGE_PIPS
    commission_per_lot: float = COMMISSION_PER_LOT
    pip_size: float = PIP_SIZE
    max_notional_multiple: float = MAX_NOTIONAL_MULTIPLE
    max_bars: int = MAX_HOLD_BARS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cost_price(pips: float, pip_size: float) -> float:
    return float(pips) * float(pip_size)


def _position_units(
    equity: float,
    risk_pct: float,
    stop_distance: float,
    entry_price: float,
    pip_size: float,
    max_notional_multiple: float,
) -> int:
    if stop_distance <= 0 or equity <= 0:
        return 0
    risk_usd = equity * (risk_pct / 100.0)
    units = risk_usd / stop_distance
    max_units = (equity * max_notional_multiple) / max(entry_price, 1e-9)
    units = min(units, max_units)
    return max(0, int(round(units)))


def _commission(units: int, commission_per_lot: float) -> float:
    if commission_per_lot <= 0:
        return 0.0
    return abs(units) / 100_000.0 * commission_per_lot


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------

def simulate(
    df: pd.DataFrame,
    d1: pd.DataFrame | None = None,
    strategy_cfg: StrategyConfig | None = None,
    bt_cfg: BacktestConfig | None = None,
    start_index: int | None = None,
    end_index: int | None = None,
) -> dict[str, Any]:
    """Run a single-pass backtest over *df* (oldest first)."""
    strategy_cfg = strategy_cfg or StrategyConfig()
    bt_cfg = bt_cfg or BacktestConfig()

    df, d1 = prepare_frames(df, d1)
    if df.empty:
        return _empty_result(bt_cfg)

    bias_series = htf_bias_series(d1, df.index)
    bias_values = bias_series.to_numpy(dtype=object)
    arrays = make_arrays(df)
    opens = arrays["open"]
    highs = arrays["high"]
    lows = arrays["low"]
    closes = arrays["close"]
    index = df.index

    pip = bt_cfg.pip_size

    start = 220 if start_index is None else max(0, int(start_index))
    end = len(df) - 1 if end_index is None else min(len(df) - 1, int(end_index))

    equity = float(bt_cfg.initial_equity)
    peak = equity
    max_dd = 0.0
    trades: list[dict] = []
    equity_curve: list[tuple[pd.Timestamp, float]] = [(df.index[start], equity)]

    i = start
    while i < end:
        signal, score, reasons = evaluate_arrays(
            arrays, i, index[i], str(bias_values[i]), strategy_cfg, pip
        )
        if signal == "WAIT":
            i += 1
            continue

        entry_idx = i + 1
        if entry_idx > end:
            break

        mid_open = float(opens[entry_idx])
        half_spread = _cost_price(bt_cfg.spread_pips / 2.0, pip)
        slip = _cost_price(bt_cfg.slippage_pips, pip)

        if signal == "BUY":
            entry_fill = mid_open + half_spread + slip
        else:
            entry_fill = mid_open - half_spread - slip

        plan = build_plan(
            df, i, signal, score, reasons, strategy_cfg, pip,
            entry_price=entry_fill,
        )
        if plan is None:
            i += 1
            continue

        stop_distance = plan.stop_distance
        units = _position_units(
            equity=equity,
            risk_pct=bt_cfg.risk_pct,
            stop_distance=stop_distance,
            entry_price=entry_fill,
            pip_size=pip,
            max_notional_multiple=bt_cfg.max_notional_multiple,
        )
        if units <= 0:
            i += 1
            continue

        sl = plan.stop_loss
        tp = plan.take_profit
        moved_to_be = False
        exit_price = None
        exit_idx = None
        exit_reason = None

        last_idx = min(end, entry_idx + bt_cfg.max_bars)
        for j in range(entry_idx, last_idx + 1):
            bar_open = float(opens[j])
            bar_high = float(highs[j])
            bar_low = float(lows[j])
            bar_close = float(closes[j])

            if signal == "BUY":
                # Gap through the stop at the open.
                if j > entry_idx and bar_open <= sl:
                    exit_price, exit_idx, exit_reason = bar_open, j, "SL_GAP"
                    break
                # Conservative: if both levels touched, stop first.
                if bar_low <= sl:
                    exit_price, exit_idx, exit_reason = sl, j, "SL"
                    break
                if bar_high >= tp:
                    exit_price, exit_idx, exit_reason = tp, j, "TP"
                    break
                if (
                    strategy_cfg.breakeven_at_r > 0
                    and not moved_to_be
                    and bar_high >= entry_fill + strategy_cfg.breakeven_at_r * stop_distance
                ):
                    sl = entry_fill
                    moved_to_be = True
            else:
                if j > entry_idx and bar_open >= sl:
                    exit_price, exit_idx, exit_reason = bar_open, j, "SL_GAP"
                    break
                if bar_high >= sl:
                    exit_price, exit_idx, exit_reason = sl, j, "SL"
                    break
                if bar_low <= tp:
                    exit_price, exit_idx, exit_reason = tp, j, "TP"
                    break
                if (
                    strategy_cfg.breakeven_at_r > 0
                    and not moved_to_be
                    and bar_low <= entry_fill - strategy_cfg.breakeven_at_r * stop_distance
                ):
                    sl = entry_fill
                    moved_to_be = True

            if j == last_idx:
                exit_price, exit_idx, exit_reason = bar_close, j, "TIME"

        if exit_price is None:
            exit_idx = last_idx
            exit_price = float(closes[exit_idx])
            exit_reason = "TIME"

        # Exit cost: sell at bid, buy back at ask.
        if signal == "BUY":
            exit_fill = exit_price - half_spread - slip
            pnl = (exit_fill - entry_fill) * units
        else:
            exit_fill = exit_price + half_spread + slip
            pnl = (entry_fill - exit_fill) * units

        pnl -= _commission(units, bt_cfg.commission_per_lot)
        risk_usd = equity * (bt_cfg.risk_pct / 100.0)
        r_multiple = pnl / risk_usd if risk_usd > 0 else 0.0

        equity += pnl
        peak = max(peak, equity)
        dd = (peak - equity) / peak * 100.0 if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
        equity_curve.append((index[exit_idx], equity))

        pips = (
            (exit_fill - entry_fill) / pip
            if signal == "BUY"
            else (entry_fill - exit_fill) / pip
        )

        trades.append(
            {
                "entry_time": index[entry_idx],
                "exit_time": index[exit_idx],
                "signal": signal,
                "entry": round(entry_fill, 5),
                "stop_loss": round(plan.stop_loss, 5),
                "take_profit": round(plan.take_profit, 5),
                "exit": round(exit_fill, 5),
                "units": units,
                "pips": round(pips, 1),
                "pnl_usd": round(pnl, 2),
                "r_multiple": round(r_multiple, 2),
                "outcome": "WIN" if pnl > 0 else "LOSS",
                "exit_reason": exit_reason,
                "bars_held": exit_idx - entry_idx + 1,
                "score": plan.score,
                "reasons": plan.reasons,
                "equity_after": round(equity, 2),
            }
        )

        # Move to the bar after the exit to avoid overlapping trades.
        i = exit_idx + 1

    return {
        "trades": trades,
        "equity_curve": equity_curve,
        "initial_equity": bt_cfg.initial_equity,
        "final_equity": round(equity, 2),
        "metrics": calculate_metrics(trades, bt_cfg.initial_equity, equity, max_dd),
        "bars": len(df),
        "start": df.index[start],
        "end": df.index[end],
    }


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def calculate_metrics(
    trades: list[dict],
    initial_equity: float,
    final_equity: float,
    max_dd_pct: float | None = None,
) -> dict[str, Any]:
    if not trades:
        return {
            "total_trades": 0,
            "wins": 0,
            "losses": 0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "total_return_pct": 0.0,
            "total_pips": 0.0,
            "expectancy_r": 0.0,
            "avg_win_r": 0.0,
            "avg_loss_r": 0.0,
            "max_drawdown_pct": 0.0,
            "max_consecutive_losses": 0,
            "avg_bars_held": 0.0,
            "sharpe_per_trade": 0.0,
        }

    wins = [t for t in trades if t["pnl_usd"] > 0]
    losses = [t for t in trades if t["pnl_usd"] <= 0]

    gross_win = sum(t["pnl_usd"] for t in wins)
    gross_loss = abs(sum(t["pnl_usd"] for t in losses))
    pf = gross_win / gross_loss if gross_loss > 0 else float("inf") if gross_win > 0 else 0.0

    r_values = np.array([t["r_multiple"] for t in trades], dtype=float)
    win_r = [t["r_multiple"] for t in wins]
    loss_r = [t["r_multiple"] for t in losses]

    max_consec = 0
    current = 0
    for trade in trades:
        if trade["pnl_usd"] <= 0:
            current += 1
            max_consec = max(max_consec, current)
        else:
            current = 0

    std = float(r_values.std(ddof=1)) if len(r_values) > 1 else 0.0
    sharpe = float(r_values.mean() / std * np.sqrt(len(r_values))) if std > 0 else 0.0

    return {
        "total_trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(len(wins) / len(trades) * 100.0, 1),
        "profit_factor": round(pf, 2) if np.isfinite(pf) else 999.0,
        "total_return_pct": round((final_equity / initial_equity - 1.0) * 100.0, 2),
        "total_pips": round(sum(t["pips"] for t in trades), 1),
        "expectancy_r": round(float(r_values.mean()), 3),
        "avg_win_r": round(float(np.mean(win_r)), 2) if win_r else 0.0,
        "avg_loss_r": round(float(np.mean(loss_r)), 2) if loss_r else 0.0,
        "max_drawdown_pct": round(max_dd_pct or 0.0, 2),
        "max_consecutive_losses": max_consec,
        "avg_bars_held": round(float(np.mean([t["bars_held"] for t in trades])), 1),
        "sharpe_per_trade": round(sharpe, 2),
    }


def _empty_result(bt_cfg: BacktestConfig) -> dict[str, Any]:
    return {
        "trades": [],
        "equity_curve": [],
        "initial_equity": bt_cfg.initial_equity,
        "final_equity": bt_cfg.initial_equity,
        "metrics": calculate_metrics([], bt_cfg.initial_equity, bt_cfg.initial_equity, 0.0),
        "bars": 0,
        "start": None,
        "end": None,
    }


# ---------------------------------------------------------------------------
# Convenience runner from the database
# ---------------------------------------------------------------------------

def run_backtest(
    symbol: str = "GBPUSD",
    timeframe: str = "H1",
    strategy_cfg: StrategyConfig | None = None,
    bt_cfg: BacktestConfig | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    h1 = load_candles(symbol, timeframe, limit=limit)
    d1 = load_candles(symbol, "D1") if timeframe != "D1" else None
    return simulate(h1, d1, strategy_cfg, bt_cfg)


__all__ = [
    "BacktestConfig",
    "simulate",
    "calculate_metrics",
    "run_backtest",
]
