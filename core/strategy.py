# =============================================================================
# core/strategy.py
# The one strategy used by both the backtester and the live demo runner.
#
# Design goals
# ------------
# * Only closed bars are evaluated.
# * HTF bias is taken from completed higher-timeframe bars, never the current
#   forming bar.
# * Stops are structural or ATR-based, targets are a fixed R multiple.
# * A trade is skipped when the nearest opposing level is too close to give
#   the minimum reward/risk.
# =============================================================================

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

import numpy as np
import pandas as pd

from config.settings import (
    ATR_SL_MULTIPLIER,
    ATR_TP_MULTIPLIER,
    MAX_STOP_PIPS,
    MIN_ADX,
    MIN_RR,
    MIN_SR_DISTANCE_PIPS,
    MIN_STOP_PIPS,
    REQUIRE_HTF_BIAS,
    REQUIRE_SWING_ALIGNMENT,
    RISK_PCT,
    RSI_LONG_MAX,
    RSI_LONG_MIN,
    RSI_SHORT_MAX,
    RSI_SHORT_MIN,
    SESSION_END_UTC,
    SESSION_START_UTC,
    TARGET_RR,
    TRADE_WEEKDAYS,
)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StrategyConfig:
    session_start_utc: int = SESSION_START_UTC
    session_end_utc: int = SESSION_END_UTC
    weekdays: frozenset[int] = field(default_factory=lambda: frozenset(TRADE_WEEKDAYS))

    min_adx: float = MIN_ADX
    rsi_long_min: float = RSI_LONG_MIN
    rsi_long_max: float = RSI_LONG_MAX
    rsi_short_min: float = RSI_SHORT_MIN
    rsi_short_max: float = RSI_SHORT_MAX

    require_htf_bias: bool = REQUIRE_HTF_BIAS
    require_macd_alignment: bool = True
    require_swing_alignment: bool = REQUIRE_SWING_ALIGNMENT
    min_swing_bias: float = -0.35

    min_sr_distance_pips: float = MIN_SR_DISTANCE_PIPS
    atr_sl_multiplier: float = ATR_SL_MULTIPLIER
    target_rr: float = TARGET_RR
    min_rr: float = MIN_RR
    min_stop_pips: float = MIN_STOP_PIPS
    max_stop_pips: float = MAX_STOP_PIPS

    # Optional trade management.
    breakeven_at_r: float = 0.0   # 0 disables; e.g. 1.0 moves SL to entry at +1R
    max_hold_bars: int = 48

    # Entry threshold on the 0-100 confidence score.
    min_score: float = 55.0

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> "StrategyConfig":
        return cls(**{**asdict(cls()), **values})


# ---------------------------------------------------------------------------
# Data preparation
# ---------------------------------------------------------------------------

def prepare_frames(
    h1: pd.DataFrame,
    d1: pd.DataFrame | None = None,
    swing_lookback: int = 5,
) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    """Add indicators to both frames (idempotent when columns already exist)."""
    from core.indicators import add_indicators

    h1 = h1.copy()
    if "ema200" not in h1.columns:
        h1 = add_indicators(h1, swing_lookback=swing_lookback)

    if d1 is not None and not d1.empty:
        d1 = d1.copy()
        if "ema200" not in d1.columns:
            d1 = add_indicators(d1, swing_lookback=swing_lookback)
    return h1, d1


def htf_bias_series(d1: pd.DataFrame | None, h1_index: pd.DatetimeIndex) -> pd.Series:
    """
    Map a completed-D1 EMA bias onto H1 timestamps.

    A daily bar labelled at time T is assumed to close at T + 1 day.  At an
    H1 timestamp we use the most recent daily bar whose close is strictly
    before that timestamp, so no forming daily bar can leak into the signal.
    """
    if d1 is None or d1.empty or not {"ema20", "ema50", "ema200"}.issubset(d1.columns):
        return pd.Series("NEUTRAL", index=h1_index)

    d = d1.dropna(subset=["ema20", "ema50", "ema200"]).copy()
    if d.empty:
        return pd.Series("NEUTRAL", index=h1_index)

    bull = (d["ema20"] > d["ema50"]) & (d["ema50"] > d["ema200"])
    bear = (d["ema20"] < d["ema50"]) & (d["ema50"] < d["ema200"])
    bias = pd.Series("NEUTRAL", index=d.index)
    bias[bull] = "BULL"
    bias[bear] = "BEAR"

    close_time = d.index + pd.Timedelta(days=1)
    bias.index = close_time

    # Reindex with forward fill; anything before the first close is neutral.
    mapped = bias.reindex(bias.index.union(h1_index)).sort_index().ffill()
    return mapped.reindex(h1_index).fillna("NEUTRAL")


# ---------------------------------------------------------------------------
# Signal evaluation
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TradePlan:
    signal: str                 # BUY | SELL
    entry: float
    stop_loss: float
    take_profit: float
    stop_distance: float        # price distance
    risk_pips: float
    rr: float
    score: float
    reasons: tuple[str, ...]
    bar_time: pd.Timestamp


# Columns read on every bar.  Converting them to numpy once avoids creating a
# pandas Series per bar, which is the difference between ~1.6 ms and ~5 us.
_NUMERIC_FIELDS = (
    "open", "high", "low", "close",
    "ema20", "ema50", "ema200", "rsi", "macd_hist", "atr", "adx",
    "swing_bias", "sr_support", "sr_resistance", "body_pct",
)
_BOOL_FIELDS = (
    "pattern_bull_engulf", "pattern_bear_engulf",
    "pattern_hammer", "pattern_shooting", "adx_rising",
)


def make_arrays(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """Precompute numpy views used by evaluate_arrays()."""
    n = len(df)
    arrays: dict[str, np.ndarray] = {}
    for col in _NUMERIC_FIELDS:
        if col in df.columns:
            arrays[col] = df[col].to_numpy(dtype=float, copy=False)
        else:
            arrays[col] = np.full(n, np.nan)
    for col in _BOOL_FIELDS:
        if col in df.columns:
            arrays[col] = df[col].fillna(False).to_numpy(dtype=bool, copy=False)
        else:
            arrays[col] = np.zeros(n, dtype=bool)
    return arrays


def _session_ok(ts: pd.Timestamp, cfg: StrategyConfig) -> bool:
    if ts.weekday() not in cfg.weekdays:
        return False
    return cfg.session_start_utc <= ts.hour < cfg.session_end_utc


def _level_distance_pips(entry: float, level: float | None, pip_size: float) -> float | None:
    if level is None or not np.isfinite(level):
        return None
    return abs(entry - level) / pip_size


def evaluate_arrays(
    arrays: dict[str, np.ndarray],
    i: int,
    ts: pd.Timestamp,
    bias: str,
    cfg: StrategyConfig,
    pip_size: float,
) -> tuple[str, float, list[str]]:
    """Fast path: evaluate bar *i* using precomputed numpy arrays."""
    if i < 0 or i >= len(arrays["close"]):
        return "WAIT", 0.0, ["out of range"]

    ema20 = arrays["ema20"][i]
    ema50 = arrays["ema50"][i]
    ema200 = arrays["ema200"][i]
    rsi_value = arrays["rsi"][i]
    macd_hist = arrays["macd_hist"][i]
    atr_value = arrays["atr"][i]
    adx_value = arrays["adx"][i]

    if (
        np.isnan(ema20) or np.isnan(ema50) or np.isnan(ema200)
        or np.isnan(rsi_value) or np.isnan(macd_hist)
        or np.isnan(atr_value) or np.isnan(adx_value)
    ):
        return "WAIT", 0.0, ["indicators warming up"]

    if not _session_ok(ts, cfg):
        return "WAIT", 0.0, ["outside session"]

    close = float(arrays["close"][i])
    if atr_value <= 0:
        return "WAIT", 0.0, ["zero ATR"]

    swing_bias = arrays["swing_bias"][i]
    swing_bias = 0.0 if np.isnan(swing_bias) else float(swing_bias)

    if adx_value < cfg.min_adx:
        return "WAIT", 0.0, [f"ADX {adx_value:.1f} < {cfg.min_adx}"]

    support_val = arrays["sr_support"][i]
    resistance_val = arrays["sr_resistance"][i]
    support = float(support_val) if not np.isnan(support_val) else None
    resistance = float(resistance_val) if not np.isnan(resistance_val) else None

    reasons: list[str] = []
    score = 50.0

    # --- LONG ------------------------------------------------------------
    long_ok = True
    if cfg.require_htf_bias and bias != "BULL":
        long_ok = False
        reasons.append(f"HTF bias {bias} != BULL")
    if not (ema20 > ema50 > ema200):
        long_ok = False
        reasons.append("EMA stack not bullish")
    else:
        score += 10
    if close <= ema20:
        long_ok = False
        reasons.append("close below EMA20")
    else:
        score += 4
    if not (cfg.rsi_long_min <= rsi_value <= cfg.rsi_long_max):
        long_ok = False
        reasons.append(f"RSI {rsi_value:.1f} outside long band")
    else:
        score += 8
    if cfg.require_macd_alignment and macd_hist <= 0:
        long_ok = False
        reasons.append("MACD histogram not positive")
    elif macd_hist > 0:
        score += 6
    if cfg.require_swing_alignment and swing_bias < cfg.min_swing_bias:
        long_ok = False
        reasons.append(f"swing bias {swing_bias:.2f} too bearish")
    elif swing_bias > 0:
        score += 6

    res_dist = _level_distance_pips(close, resistance, pip_size)
    if res_dist is not None and res_dist < cfg.min_sr_distance_pips:
        long_ok = False
        reasons.append(f"resistance only {res_dist:.1f} pips away")
    elif res_dist is not None:
        score += 5

    if arrays["pattern_bull_engulf"][i] or arrays["pattern_hammer"][i]:
        score += 5
        reasons.append("bullish candle pattern")
    if float(arrays["body_pct"][i]) < 0.75:
        score += 2
    if arrays["adx_rising"][i]:
        score += 3

    long_score = max(0.0, min(100.0, score))
    if long_ok and long_score >= cfg.min_score:
        return "BUY", long_score, ["long setup", *reasons]

    # --- SHORT -----------------------------------------------------------
    reasons = []
    score = 50.0
    short_ok = True

    if cfg.require_htf_bias and bias != "BEAR":
        short_ok = False
        reasons.append(f"HTF bias {bias} != BEAR")
    if not (ema20 < ema50 < ema200):
        short_ok = False
        reasons.append("EMA stack not bearish")
    else:
        score += 10
    if close >= ema20:
        short_ok = False
        reasons.append("close above EMA20")
    else:
        score += 4
    if not (cfg.rsi_short_min <= rsi_value <= cfg.rsi_short_max):
        short_ok = False
        reasons.append(f"RSI {rsi_value:.1f} outside short band")
    else:
        score += 8
    if cfg.require_macd_alignment and macd_hist >= 0:
        short_ok = False
        reasons.append("MACD histogram not negative")
    elif macd_hist < 0:
        score += 6
    if cfg.require_swing_alignment and swing_bias > -cfg.min_swing_bias:
        short_ok = False
        reasons.append(f"swing bias {swing_bias:.2f} too bullish")
    elif swing_bias < 0:
        score += 6

    sup_dist = _level_distance_pips(close, support, pip_size)
    if sup_dist is not None and sup_dist < cfg.min_sr_distance_pips:
        short_ok = False
        reasons.append(f"support only {sup_dist:.1f} pips away")
    elif sup_dist is not None:
        score += 5

    if arrays["pattern_bear_engulf"][i] or arrays["pattern_shooting"][i]:
        score += 5
        reasons.append("bearish candle pattern")
    if float(arrays["body_pct"][i]) < 0.75:
        score += 2
    if arrays["adx_rising"][i]:
        score += 3

    short_score = max(0.0, min(100.0, score))
    if short_ok and short_score >= cfg.min_score:
        return "SELL", short_score, ["short setup", *reasons]

    return "WAIT", max(long_score, short_score), reasons or ["no setup"]


def evaluate_row(
    df: pd.DataFrame,
    i: int,
    bias: str,
    cfg: StrategyConfig,
    pip_size: float,
) -> tuple[str, float, list[str]]:
    """Evaluate the closed bar at position *i* (compatibility wrapper)."""
    if i < 0 or i >= len(df):
        return "WAIT", 0.0, ["out of range"]
    return evaluate_arrays(make_arrays(df), i, df.index[i], bias, cfg, pip_size)


def build_plan(
    df: pd.DataFrame,
    i: int,
    signal: str,
    score: float,
    reasons: list[str],
    cfg: StrategyConfig,
    pip_size: float,
    entry_price: float | None = None,
) -> TradePlan | None:
    """Construct an executable trade plan from the bar at position *i*."""
    row = df.iloc[i]
    ts = df.index[i]
    atr_value = float(row["atr"])
    close = float(row["close"])
    entry = float(entry_price) if entry_price is not None else close

    if signal == "BUY":
        structural = row.get("sr_support")
        stop = entry - atr_value * cfg.atr_sl_multiplier
        if pd.notna(structural):
            structural_stop = float(structural) - atr_value * 0.15
            # Use structure when it is a sensible distance away.
            if entry - structural_stop >= atr_value * 0.8:
                stop = min(stop, structural_stop)
        target = entry + (entry - stop) * cfg.target_rr
    else:
        structural = row.get("sr_resistance")
        stop = entry + atr_value * cfg.atr_sl_multiplier
        if pd.notna(structural):
            structural_stop = float(structural) + atr_value * 0.15
            if structural_stop - entry >= atr_value * 0.8:
                stop = max(stop, structural_stop)
        target = entry - (stop - entry) * cfg.target_rr

    stop_distance = abs(entry - stop)
    if stop_distance <= 0:
        return None

    risk_pips = stop_distance / pip_size
    if risk_pips < cfg.min_stop_pips or risk_pips > cfg.max_stop_pips:
        return None

    reward = abs(target - entry)
    rr = reward / stop_distance if stop_distance > 0 else 0.0
    if rr < cfg.min_rr:
        return None

    return TradePlan(
        signal=signal,
        entry=round(entry, 5),
        stop_loss=round(stop, 5),
        take_profit=round(target, 5),
        stop_distance=stop_distance,
        risk_pips=round(risk_pips, 1),
        rr=round(rr, 2),
        score=round(score, 1),
        reasons=tuple(reasons),
        bar_time=ts,
    )


def evaluate(
    df: pd.DataFrame,
    d1: pd.DataFrame | None,
    cfg: StrategyConfig | None = None,
    pip_size: float = 0.0001,
    index: int | None = None,
) -> TradePlan | None:
    """
    Evaluate one bar (default: the last closed bar) and return a plan or None.

    The caller is responsible for passing only closed bars.
    """
    cfg = cfg or StrategyConfig()
    df, d1 = prepare_frames(df, d1)
    i = len(df) - 1 if index is None else int(index)
    if i < 0 or i >= len(df):
        return None

    bias_series = htf_bias_series(d1, df.index)
    bias = str(bias_series.iloc[i])

    signal, score, reasons = evaluate_row(df, i, bias, cfg, pip_size)
    if signal == "WAIT":
        return None
    return build_plan(df, i, signal, score, reasons, cfg, pip_size)


__all__ = [
    "StrategyConfig",
    "TradePlan",
    "prepare_frames",
    "htf_bias_series",
    "make_arrays",
    "evaluate_arrays",
    "evaluate_row",
    "build_plan",
    "evaluate",
]
