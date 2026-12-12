# =============================================================================
# momentum/momentum_engine.py
# Momentum + Volatility engine for Sprint 5.
#
# Four public functions:
#   analyse_rsi(df)             -> dict
#   analyse_macd(df)            -> dict
#   analyse_volatility(df)      -> dict
#   get_momentum_analysis(symbol, timeframe, limit=300) -> dict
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

# RSI overbought / oversold thresholds.
RSI_OVERBOUGHT = 70.0
RSI_OVERSOLD = 30.0

# ATR ratio bands for volatility classification.
VOL_HIGH_RATIO = 1.3
VOL_LOW_RATIO = 0.7

# How many recent candles to look back for the average ATR baseline.
ATR_LOOKBACK = 20

# How many candles back to look for divergence comparison.
DIVERGENCE_LOOKBACK = 10


# ---------------------------------------------------------------------------
# FUNCTION 1: analyse_rsi
# ---------------------------------------------------------------------------

def analyse_rsi(df: pd.DataFrame) -> dict:
    """
    Score RSI state, recent direction, and any short-term divergence vs price.
    """

    rsi = float(df["rsi"].iloc[-1])
    rsi_prev = float(df["rsi"].iloc[-6]) if len(df) >= 6 else rsi

    # RSI zone.
    if rsi > RSI_OVERBOUGHT:
        zone = "Overbought"
    elif rsi < RSI_OVERSOLD:
        zone = "Oversold"
    else:
        zone = "Neutral"

    # Direction.
    direction = "Rising" if rsi > rsi_prev else "Falling"

    # Divergence (use only the last DIVERGENCE_LOOKBACK bars).
    divergence = "None"
    if len(df) > DIVERGENCE_LOOKBACK:
        close_last = float(df["close"].iloc[-1])
        close_prev = float(df["close"].iloc[-DIVERGENCE_LOOKBACK])
        rsi_at_prev = float(df["rsi"].iloc[-DIVERGENCE_LOOKBACK])

        bullish_div = (close_last < close_prev) and (rsi > rsi_at_prev)
        bearish_div = (close_last > close_prev) and (rsi < rsi_at_prev)

        if bullish_div:
            divergence = "Bullish"
        elif bearish_div:
            divergence = "Bearish"

    # Trading signal derived from RSI state + direction.
    if rsi < RSI_OVERBOUGHT and rsi > 50 and rsi > rsi_prev:
        signal = "Bullish"
    elif rsi > RSI_OVERSOLD and rsi < 50 and rsi < rsi_prev:
        signal = "Bearish"
    else:
        signal = "Neutral"

    return {
        "rsi": round(rsi, 2),
        "rsi_prev": round(rsi_prev, 2),
        "rsi_direction": direction,
        "rsi_zone": zone,
        "divergence": divergence,
        "signal": signal,
    }


# ---------------------------------------------------------------------------
# FUNCTION 2: analyse_macd
# ---------------------------------------------------------------------------

def analyse_macd(df: pd.DataFrame) -> dict:
    """
    Score MACD state, the most recent histogram crossover, and momentum.
    """

    macd_now = float(df["macd"].iloc[-1])
    signal_now = float(df["macd_signal"].iloc[-1])
    hist_now = float(df["macd_hist"].iloc[-1])
    hist_prev = float(df["macd_hist"].iloc[-2]) if len(df) >= 2 else hist_now

    # Histogram crossover detection.
    if hist_prev < 0 and hist_now > 0:
        crossover = "Bullish"
    elif hist_prev > 0 and hist_now < 0:
        crossover = "Bearish"
    else:
        crossover = "None"

    # Momentum classification based on MACD + histogram alignment.
    if macd_now > 0 and hist_now > 0:
        momentum = "Bullish"
    elif macd_now < 0 and hist_now < 0:
        momentum = "Bearish"
    else:
        momentum = "Mixed"

    # Trade signal follows the crossover.
    if crossover == "Bullish":
        signal = "Buy"
    elif crossover == "Bearish":
        signal = "Sell"
    else:
        signal = "Hold"

    return {
        "macd": round(macd_now, 6),
        "signal_line": round(signal_now, 6),
        "histogram": round(hist_now, 6),
        "histogram_prev": round(hist_prev, 6),
        "crossover": crossover,
        "momentum": momentum,
        "signal": signal,
    }


# ---------------------------------------------------------------------------
# FUNCTION 3: analyse_volatility
# ---------------------------------------------------------------------------

def analyse_volatility(df: pd.DataFrame) -> dict:
    """
    Compare current ATR to its short-term average and decide whether the
    market is tradeable at current volatility.
    """

    atr = float(df["atr"].iloc[-1])
    if len(df) >= ATR_LOOKBACK:
        avg_atr = float(df["atr"].iloc[-ATR_LOOKBACK:].mean())
    else:
        avg_atr = atr

    atr_ratio = (atr / avg_atr) if avg_atr > 0 else 1.0

    if atr_ratio > VOL_HIGH_RATIO:
        volatility = "High"
    elif atr_ratio < VOL_LOW_RATIO:
        volatility = "Low"
    else:
        volatility = "Normal"

    tradeable = volatility in ("Normal", "High")

    last = df.iloc[-1]
    body = abs(float(last["close"]) - float(last["open"]))
    candle_body_ratio = (body / atr) if atr > 0 else 0.0

    if tradeable:
        recommendation = "Good volatility to trade"
    else:
        recommendation = "Volatility too low \u2014 wait for breakout"

    return {
        "atr": round(atr, 5),
        "avg_atr": round(avg_atr, 5),
        "atr_ratio": round(atr_ratio, 2),
        "volatility": volatility,
        "tradeable": tradeable,
        "candle_body_ratio": round(candle_body_ratio, 2),
        "recommendation": recommendation,
    }


# ---------------------------------------------------------------------------
# FUNCTION 4: get_momentum_analysis
# ---------------------------------------------------------------------------

def get_momentum_analysis(
    symbol: str,
    timeframe: str,
    limit: int = 300,
) -> dict:
    """
    Combine RSI + MACD + volatility signals into a single overall verdict
    for the given (symbol, timeframe).
    """

    df = get_analysis(symbol, timeframe, limit)

    if df is None or df.empty:
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "overall": "Neutral",
            "rsi": {},
            "macd": {},
            "volatility": {},
        }

    rsi_d = analyse_rsi(df)
    macd_d = analyse_macd(df)
    vol_d = analyse_volatility(df)

    # Bullish / bearish vote count.
    bullish_votes = 0
    bearish_votes = 0

    if rsi_d.get("signal") == "Bullish":
        bullish_votes += 1
    elif rsi_d.get("signal") == "Bearish":
        bearish_votes += 1

    if macd_d.get("momentum") == "Bullish":
        bullish_votes += 1
    elif macd_d.get("momentum") == "Bearish":
        bearish_votes += 1

    if macd_d.get("crossover") == "Bullish":
        bullish_votes += 1
    elif macd_d.get("crossover") == "Bearish":
        bearish_votes += 1

    if rsi_d.get("divergence") == "Bullish":
        bullish_votes += 1
    elif rsi_d.get("divergence") == "Bearish":
        bearish_votes += 1

    if bullish_votes > bearish_votes:
        overall = "Bullish"
    elif bearish_votes > bullish_votes:
        overall = "Bearish"
    else:
        overall = "Neutral"

    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "overall": overall,
        "rsi": rsi_d,
        "macd": macd_d,
        "volatility": vol_d,
    }
