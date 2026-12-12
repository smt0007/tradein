# =============================================================================
# support_resistance/sr_engine.py
# Support / Resistance engine for Sprint 4.
#
# Four public functions:
#   find_swing_levels(df, lookback=10, max_levels=20) -> (list, list)
#   find_round_number_levels(df, pip_size=0.0001)    -> list
#   cluster_levels(levels, atr, threshold_multiplier=0.5) -> list
#   get_sr_levels(symbol, timeframe, limit=500)      -> dict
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
# Constants
# ---------------------------------------------------------------------------

# Threshold above which we treat a price as a JPY pair (e.g. USDJPY ~148).
# Used to choose the right pip size for distance reporting.
JPY_PRICE_THRESHOLD = 50.0


# ---------------------------------------------------------------------------
# FUNCTION 1: find_swing_levels
# ---------------------------------------------------------------------------

def find_swing_levels(
    df: pd.DataFrame,
    lookback: int = 10,
    max_levels: int = 20,
) -> tuple[list[float], list[float]]:
    """
    Identify raw support (swing-low) and resistance (swing-high) price levels.

    A swing high at index i means df['high'][i] is the highest value in the
    window [i - lookback, i + lookback]. Symmetric definition for swing lows.

    Returns
    -------
    (support_levels, resistance_levels)
        Lists of floats, most-recent-first, capped at `max_levels` each.
    """

    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    n = len(df)

    swing_high_prices: list[float] = []
    swing_low_prices: list[float] = []

    for i in range(lookback, n - lookback):
        window = slice(i - lookback, i + lookback + 1)
        if highs[i] == highs[window].max():
            swing_high_prices.append(float(highs[i]))
        if lows[i] == lows[window].min():
            swing_low_prices.append(float(lows[i]))

    # Cap to most recent `max_levels` so downstream clustering stays fast.
    return (
        swing_low_prices[-max_levels:],
        swing_high_prices[-max_levels:],
    )


# ---------------------------------------------------------------------------
# FUNCTION 2: find_round_number_levels
# ---------------------------------------------------------------------------

def find_round_number_levels(
    df: pd.DataFrame,
    pip_size: float = 0.0001,
) -> list[float]:
    """
    Generate psychologically-important round-number prices within ±2% of the
    current close.

    For non-JPY pairs: round numbers are prices ending in 00 or 50 pips,
    e.g. 1.1000, 1.1050, 1.1100 (pip_size=0.0001, step=0.0050).
    For JPY pairs:    round numbers step every 0.50 yen.

    Returns
    -------
    list[float] of round-number prices within ±2% of the current price.
    """

    if df.empty or "close" not in df.columns:
        return []

    current_price = float(df["close"].iloc[-1])

    # JPY detection: prices > 50 are JPY-quoted pairs (USDJPY, EURJPY, ...).
    is_jpy = current_price > JPY_PRICE_THRESHOLD
    if is_jpy:
        pip_size = 0.01
        # 0.50 yen = 50 pips for JPY pairs.
        round_step = 0.50
    else:
        # 0.0050 = 50 pips for non-JPY pairs (pip=0.0001).
        round_step = 0.0050

    # Walk down from current_price to the lower bound (current * 0.98)
    # stepping by `round_step`, then do the same going up.
    lower = current_price * 0.98
    upper = current_price * 1.02

    # Round the lower bound DOWN to the nearest round step so we don't
    # miss the first level below current_price.
    start = np.floor(lower / round_step) * round_step

    levels: list[float] = []
    price = float(start)
    # Guard against infinite loops if round_step is ever 0.
    safety = 0
    while price <= upper and safety < 10000:
        if lower <= price <= upper:
            levels.append(round(float(price), 5 if not is_jpy else 3))
        price += round_step
        safety += 1

    return levels


# ---------------------------------------------------------------------------
# FUNCTION 3: cluster_levels
# ---------------------------------------------------------------------------

def cluster_levels(
    levels: list[float],
    atr: float,
    threshold_multiplier: float = 0.5,
) -> list[float]:
    """
    Greedily cluster nearby price levels.

    Two levels belong to the same cluster when they are within
    `threshold_multiplier * ATR` of each other. Each cluster is
    represented by the mean of its members.

    Parameters
    ----------
    levels               : Price levels to cluster.
    atr                  : Current ATR (same units as `levels`).
    threshold_multiplier : Cluster radius = multiplier * ATR.

    Returns
    -------
    list[float] of representative prices, sorted ascending.
    """

    if not levels:
        return []
    if atr <= 0 or not np.isfinite(atr):
        # Degenerate ATR — fall back to the sorted unique levels so we
        # still return something usable.
        return sorted({round(float(x), 6) for x in levels})

    sorted_levels = sorted(float(x) for x in levels)
    threshold = float(threshold_multiplier) * float(atr)

    clusters: list[list[float]] = []
    current_cluster: list[float] = [sorted_levels[0]]

    for price in sorted_levels[1:]:
        # If this price is within `threshold` of the LAST item in the
        # current cluster, it joins the cluster.
        if abs(price - current_cluster[-1]) <= threshold:
            current_cluster.append(price)
        else:
            clusters.append(current_cluster)
            current_cluster = [price]
    clusters.append(current_cluster)

    # Representative level per cluster = mean of its members.
    return [round(float(np.mean(c)), 6) for c in clusters]


# ---------------------------------------------------------------------------
# FUNCTION 4: get_sr_levels
# ---------------------------------------------------------------------------

def get_sr_levels(
    symbol: str,
    timeframe: str,
    limit: int = 500,
) -> dict:
    """
    End-to-end S/R analysis for one (symbol, timeframe):

      1. Load indicator-enriched candles.
      2. Collect swing pivots and round-number levels.
      3. Cluster each side separately.
      4. Return the 3 nearest support / resistance levels to the current
         price, plus distances in pips.
    """

    df = get_analysis(symbol, timeframe, limit)

    if df is None or df.empty:
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "current_price": None,
            "atr": None,
            "support": [],
            "resistance": [],
            "nearest_support": None,
            "nearest_resistance": None,
            "support_distance_pips": None,
            "resistance_distance_pips": None,
        }

    current_price = float(df["close"].iloc[-1])
    atr = float(df["atr"].iloc[-1]) if "atr" in df.columns and pd.notna(df["atr"].iloc[-1]) else 0.0

    is_jpy = current_price > JPY_PRICE_THRESHOLD
    pip_size = 0.01 if is_jpy else 0.0001

    # 1. Raw swing pivots.
    raw_support, raw_resistance = find_swing_levels(df)

    # 2. Round-number levels, split by side.
    round_levels = find_round_number_levels(df, pip_size=pip_size)
    round_below = [p for p in round_levels if p < current_price]
    round_above = [p for p in round_levels if p > current_price]

    # 3. Combine raw swings + round numbers, then cluster each side.
    support_candidates = raw_support + round_below
    resistance_candidates = raw_resistance + round_above

    clustered_support = cluster_levels(support_candidates, atr)
    clustered_resistance = cluster_levels(resistance_candidates, atr)

    # 4. Filter to the correct side of current price, take 3 nearest.
    below = [lvl for lvl in clustered_support if lvl < current_price]
    above = [lvl for lvl in clustered_resistance if lvl > current_price]

    # Support: nearest below price -> sort DESCENDING so S1 is closest.
    below_sorted = sorted(below, key=lambda x: current_price - x)[:3]
    # Resistance: nearest above price -> sort ASCENDING so R1 is closest.
    above_sorted = sorted(above, key=lambda x: x - current_price)[:3]

    nearest_support = below_sorted[0] if below_sorted else None
    nearest_resistance = above_sorted[0] if above_sorted else None

    def _pips(price_a: float, price_b: float) -> float:
        if price_a is None or price_b is None:
            return None
        return round(abs(price_a - price_b) / pip_size, 1)

    support_pips = _pips(current_price, nearest_support)
    resistance_pips = _pips(current_price, nearest_resistance)

    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "current_price": round(current_price, 5),
        "atr": round(atr, 5),
        "support": [round(float(x), 5) for x in below_sorted],
        "resistance": [round(float(x), 5) for x in above_sorted],
        "nearest_support": round(float(nearest_support), 5) if nearest_support is not None else None,
        "nearest_resistance": round(float(nearest_resistance), 5) if nearest_resistance is not None else None,
        "support_distance_pips": support_pips,
        "resistance_distance_pips": resistance_pips,
    }
