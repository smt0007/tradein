# =============================================================================
# market_structure/structure.py
# Market-structure engine for Sprint 3.
#
# Four public functions:
#   detect_swings(df, lookback=10)            -> pd.DataFrame
#   classify_structure(df)                    -> dict
#   detect_trend(df, structure)               -> dict
#   analyse_structure(symbol, timeframe, limit=500) -> dict
#
# Uses pandas + numpy only. Pulls enriched candles from indicators.engine.
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import numpy as np
import pandas as pd

from indicators.engine import get_analysis


# ---------------------------------------------------------------------------
# FUNCTION 1: detect_swings
# ---------------------------------------------------------------------------

def detect_swings(df: pd.DataFrame, lookback: int = 10) -> pd.DataFrame:
    """
    Mark swing-high and swing-low pivots on a candles DataFrame.

    A swing high at index i means df['high'][i] is the highest value in the
    window [i - lookback, i + lookback]. A swing low at index i means
    df['low'][i] is the lowest value in the same window.

    Adds two columns:
        swing_high : df['high'] where a swing high is detected, else NaN
        swing_low  : df['low']  where a swing low  is detected, else NaN
    """

    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    n = len(df)

    swing_high_vals = np.full(n, np.nan)
    swing_low_vals = np.full(n, np.nan)

    # Iterate only where the full window is in-bounds. The first `lookback`
    # and last `lookback` bars cannot be confirmed pivots.
    for i in range(lookback, n - lookback):
        window = slice(i - lookback, i + lookback + 1)

        if highs[i] == highs[window].max():
            swing_high_vals[i] = highs[i]

        if lows[i] == lows[window].min():
            swing_low_vals[i] = lows[i]

    df = df.copy()
    df["swing_high"] = swing_high_vals
    df["swing_low"] = swing_low_vals
    return df


# ---------------------------------------------------------------------------
# FUNCTION 2: classify_structure
# ---------------------------------------------------------------------------

def classify_structure(df: pd.DataFrame) -> dict:
    """
    Compare the last 6 swing highs and last 6 swing lows to detect HH/LH
    and HL/LL. Returns a dict describing the recent structure.
    """

    # Drop NaNs so we get actual pivots in chronological order.
    sh_series = df["swing_high"].dropna()
    sl_series = df["swing_low"].dropna()

    swing_highs = sh_series.tail(6).tolist()
    swing_lows = sl_series.tail(6).tolist()

    # Compare consecutive pivots: HH = next higher, LH = next lower.
    highs_pattern = []
    for prev, curr in zip(swing_highs, swing_highs[1:]):
        highs_pattern.append("HH" if curr > prev else "LH")

    lows_pattern = []
    for prev, curr in zip(swing_lows, swing_lows[1:]):
        lows_pattern.append("HL" if curr > prev else "LL")

    return {
        "swing_highs": swing_highs,
        "swing_lows": swing_lows,
        "recent_highs_pattern": highs_pattern,
        "recent_lows_pattern": lows_pattern,
    }


# ---------------------------------------------------------------------------
# FUNCTION 3: detect_trend
# ---------------------------------------------------------------------------

def detect_trend(df: pd.DataFrame, structure: dict) -> dict:
    """
    Score the trend from 0 to 100 using EMA alignment, ADX strength, and
    the recent HH/HL vs LH/LL pattern.
    """

    score = 0

    last = df.iloc[-1]

    # --- EMA alignment (each side worth 20) ---------------------------------
    ema_alignment = "Mixed"
    if pd.notna(last["ema20"]) and pd.notna(last["ema50"]) and pd.notna(last["ema200"]):
        short_bull = last["ema20"] > last["ema50"]
        long_bull = last["ema50"] > last["ema200"]
        if short_bull:
            score += 20
        else:
            score -= 20
        if long_bull:
            score += 20
        else:
            score -= 20

        if short_bull and long_bull:
            ema_alignment = "Bullish"
        elif (not short_bull) and (not long_bull):
            ema_alignment = "Bearish"
        else:
            ema_alignment = "Mixed"

    # --- ADX strength (worth up to 15, no direction) ------------------------
    adx_val = float(last["adx"]) if pd.notna(last["adx"]) else 0.0
    if adx_val > 25:
        score += 15

    # --- Swing structure (HH/HL bullish, LH/LL bearish) ---------------------
    # Spec: +15 per HH, +10 per HL. We cap the bullish side at +30 for HH
    # and +20 for HL (and mirror caps for bearish) so a 3-pivot streak
    # can't overwhelm the EMA + ADX signals.
    highs_pattern = structure.get("recent_highs_pattern", [])
    lows_pattern = structure.get("recent_lows_pattern", [])

    hh_count = sum(1 for p in highs_pattern if p == "HH")
    lh_count = sum(1 for p in highs_pattern if p == "LH")
    hl_count = sum(1 for p in lows_pattern if p == "HL")
    ll_count = sum(1 for p in lows_pattern if p == "LL")

    score += min(hh_count * 15, 30)
    score -= min(lh_count * 15, 30)
    score += min(hl_count * 10, 20)
    score -= min(ll_count * 10, 20)

    # --- Final score ---------------------------------------------------------
    score = max(0, min(100, score))

    if score > 60:
        trend = "Bullish"
    elif score < 40:
        trend = "Bearish"
    else:
        trend = "Ranging"

    trend_strength = "Strong" if adx_val > 25 else "Weak"

    return {
        "trend": trend,
        "score": score,
        "ema_alignment": ema_alignment,
        "adx": round(adx_val, 2),
        "trend_strength": trend_strength,
    }


# ---------------------------------------------------------------------------
# FUNCTION 4: analyse_structure
# ---------------------------------------------------------------------------

def analyse_structure(symbol: str, timeframe: str, limit: int = 500) -> dict:
    """
    Convenience entry point: load indicator-enriched candles for the given
    symbol/timeframe, detect swing pivots, classify the structure, and
    score the trend. Returns one combined dict.
    """

    df = get_analysis(symbol, timeframe, limit)
    if df is None or df.empty:
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "trend": {
                "trend": "Unknown",
                "score": 0,
                "ema_alignment": "Unknown",
                "adx": 0.0,
                "trend_strength": "Unknown",
            },
            "structure": {
                "swing_highs": [],
                "swing_lows": [],
                "recent_highs_pattern": [],
                "recent_lows_pattern": [],
            },
            "last_close": None,
            "last_candle": None,
        }

    df = detect_swings(df)
    structure = classify_structure(df)
    trend = detect_trend(df, structure)

    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "trend": trend,
        "structure": structure,
        "last_close": float(df["close"].iloc[-1]),
        "last_candle": str(df.index[-1]),
    }
