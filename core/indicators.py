# =============================================================================
# core/indicators.py
# One deterministic indicator implementation shared by backtesting and live.
#
# All indicators are causal: a value on bar t uses only bars <= t.
# Swing pivots are explicitly delayed by `lookback` bars because a pivot is
# only confirmed after that many subsequent bars.
# =============================================================================

from __future__ import annotations

from collections import deque

import numpy as np
import pandas as pd


DEFAULT_EMA = (20, 50, 200)
DEFAULT_RSI = 14
DEFAULT_ATR = 14
DEFAULT_ADX = 14
DEFAULT_MACD = (12, 26, 9)


# ---------------------------------------------------------------------------
# Basic building blocks
# ---------------------------------------------------------------------------

def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def sma(series: pd.Series, length: int) -> pd.Series:
    return series.rolling(length, min_periods=length).mean()


def rsi(series: pd.Series, length: int = DEFAULT_RSI) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / length, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / length, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    out = 100.0 - (100.0 / (1.0 + rs))
    # avg_loss == 0 means an unbroken run of gains -> RSI 100.
    out = out.where(avg_loss != 0.0, 100.0)
    return out


def macd(
    series: pd.Series,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> pd.DataFrame:
    fast_ema = ema(series, fast)
    slow_ema = ema(series, slow)
    line = fast_ema - slow_ema
    signal_line = ema(line, signal)
    return pd.DataFrame(
        {
            "macd": line,
            "macd_signal": signal_line,
            "macd_hist": line - signal_line,
        }
    )


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    ranges = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    )
    return ranges.max(axis=1)


def atr(df: pd.DataFrame, length: int = DEFAULT_ATR) -> pd.Series:
    return true_range(df).ewm(alpha=1.0 / length, adjust=False).mean()


def adx(df: pd.DataFrame, length: int = DEFAULT_ADX) -> pd.DataFrame:
    up = df["high"].diff()
    down = -df["low"].diff()

    plus_dm = ((up > down) & (up > 0.0)) * up
    minus_dm = ((down > up) & (down > 0.0)) * down

    atr_smoothed = true_range(df).ewm(alpha=1.0 / length, adjust=False).mean()
    plus_smoothed = plus_dm.ewm(alpha=1.0 / length, adjust=False).mean()
    minus_smoothed = minus_dm.ewm(alpha=1.0 / length, adjust=False).mean()

    plus_di = 100.0 * plus_smoothed / atr_smoothed.replace(0.0, np.nan)
    minus_di = 100.0 * minus_smoothed / atr_smoothed.replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    adx_line = dx.ewm(alpha=1.0 / length, adjust=False).mean()

    return pd.DataFrame(
        {"adx": adx_line, "di_pos": plus_di, "di_neg": minus_di}
    )


def bollinger(series: pd.Series, length: int = 20, mult: float = 2.0) -> pd.DataFrame:
    mid = sma(series, length)
    std = series.rolling(length, min_periods=length).std(ddof=0)
    return pd.DataFrame(
        {
            "bb_mid": mid,
            "bb_upper": mid + mult * std,
            "bb_lower": mid - mult * std,
            "bb_width": (mult * 2 * std) / mid.replace(0.0, np.nan),
        }
    )


def stochastic(df: pd.DataFrame, length: int = 14, smooth: int = 3) -> pd.DataFrame:
    lowest = df["low"].rolling(length, min_periods=length).min()
    highest = df["high"].rolling(length, min_periods=length).max()
    k = 100.0 * (df["close"] - lowest) / (highest - lowest).replace(0.0, np.nan)
    d = k.rolling(smooth, min_periods=smooth).mean()
    return pd.DataFrame({"stoch_k": k, "stoch_d": d})


# ---------------------------------------------------------------------------
# Structural features (causal)
# ---------------------------------------------------------------------------

def confirmed_swings(
    df: pd.DataFrame, lookback: int = 5
) -> pd.DataFrame:
    """
    Return swing prices that are confirmed *at the current bar*.

    A bar i is a swing high when high[i] is the maximum of the window
    [i-lookback, i+lookback].  At time t we can only know pivots with
    i <= t-lookback, so the series is shifted right by `lookback`.
    """
    window = 2 * lookback + 1
    roll_max = df["high"].rolling(window, min_periods=window).max()
    roll_min = df["low"].rolling(window, min_periods=window).min()

    pivot_high = df["high"].shift(lookback) == roll_max
    pivot_low = df["low"].shift(lookback) == roll_min

    return pd.DataFrame(
        {
            "swing_high": df["high"].shift(lookback).where(pivot_high),
            "swing_low": df["low"].shift(lookback).where(pivot_low),
        }
    )


def swing_bias(df: pd.DataFrame, lookback: int = 5, count: int = 6) -> pd.Series:
    """
    Causal swing-structure score in [-1, +1].

    Compares the most recent confirmed swing highs/lows.  Implemented with
    plain Python lists so it stays O(n * count) instead of paying pandas
    slicing overhead on every bar.
    """
    swings = confirmed_swings(df, lookback)
    highs = swings["swing_high"].to_numpy(dtype=float)
    lows = swings["swing_low"].to_numpy(dtype=float)
    n = len(df)

    out = np.zeros(n, dtype=float)
    hi_hist: list[float] = []
    lo_hist: list[float] = []

    for i in range(n):
        if not np.isnan(highs[i]):
            hi_hist.append(highs[i])
            if len(hi_hist) > count:
                hi_hist.pop(0)
        if not np.isnan(lows[i]):
            lo_hist.append(lows[i])
            if len(lo_hist) > count:
                lo_hist.pop(0)

        s = 0.0
        if len(hi_hist) >= 2:
            s += float(np.sign(np.diff(hi_hist)).sum())
        if len(lo_hist) >= 2:
            s += float(np.sign(np.diff(lo_hist)).sum())

        denom = max(1, (len(hi_hist) - 1) + (len(lo_hist) - 1))
        out[i] = float(np.clip(s / denom, -1.0, 1.0))

    return pd.Series(out, index=df.index)


def candlestick_patterns(df: pd.DataFrame) -> pd.DataFrame:
    """Add causal candlestick-pattern flags used by the strategy."""
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    po, pc = o.shift(1), c.shift(1)

    body = (c - o).abs()
    rng = (h - l).replace(0.0, np.nan)
    upper = h - pd.concat([o, c], axis=1).max(axis=1)
    lower = pd.concat([o, c], axis=1).min(axis=1) - l

    bull_engulf = (c > o) & (pc < po) & (c >= po) & (o <= pc)
    bear_engulf = (c < o) & (pc > po) & (c <= po) & (o >= pc)

    hammer = (lower >= 2.0 * body) & (upper <= body) & (body > 0)
    shooting = (upper >= 2.0 * body) & (lower <= body) & (body > 0)
    inside = (h < h.shift(1)) & (l > l.shift(1))
    doji = body <= 0.1 * rng

    return pd.DataFrame(
        {
            "pattern_bull_engulf": bull_engulf.fillna(False),
            "pattern_bear_engulf": bear_engulf.fillna(False),
            "pattern_hammer": hammer.fillna(False),
            "pattern_shooting": shooting.fillna(False),
            "pattern_inside": inside.fillna(False),
            "pattern_doji": doji.fillna(False),
            "body": body,
            "range": h - l,
            "upper_wick": upper,
            "lower_wick": lower,
            "body_pct": (body / rng).fillna(0.0),
        }
    )


def support_resistance(
    df: pd.DataFrame,
    lookback: int = 5,
    max_levels: int = 20,
    fallback_window: int = 50,
) -> pd.DataFrame:
    """
    Causal nearest support/resistance that is always on the correct side.

    ``sr_support`` is the highest confirmed swing low *below* the current
    close; ``sr_resistance`` is the lowest confirmed swing high *above* it.
    When no confirmed swing exists on the required side, a rolling extreme is
    used.  This matters because the old implementation simply forward-filled
    the last swing, so ~18% of bars had "support" above price and vice versa,
    which made the proximity filter block perfectly good trades.
    """
    swings = confirmed_swings(df, lookback)
    high_pivots = swings["swing_high"].to_numpy(dtype=float)
    low_pivots = swings["swing_low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)

    rolling_low = (
        df["low"].rolling(fallback_window, min_periods=10).min().to_numpy(dtype=float)
    )
    rolling_high = (
        df["high"].rolling(fallback_window, min_periods=10).max().to_numpy(dtype=float)
    )

    n = len(df)
    support = np.full(n, np.nan, dtype=float)
    resistance = np.full(n, np.nan, dtype=float)

    high_history: deque[float] = deque(maxlen=max_levels)
    low_history: deque[float] = deque(maxlen=max_levels)

    for i in range(n):
        if not np.isnan(high_pivots[i]):
            high_history.append(high_pivots[i])
        if not np.isnan(low_pivots[i]):
            low_history.append(low_pivots[i])

        price = close[i]
        below = [level for level in low_history if level < price]
        above = [level for level in high_history if level > price]

        support[i] = max(below) if below else rolling_low[i]
        resistance[i] = min(above) if above else rolling_high[i]

    return pd.DataFrame(
        {"sr_support": support, "sr_resistance": resistance}, index=df.index
    )


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def add_indicators(df: pd.DataFrame, swing_lookback: int = 5) -> pd.DataFrame:
    """Return a copy of *df* with every indicator/feature column added."""
    if df is None or df.empty:
        return df

    out = df.copy().sort_index()
    out.columns = [str(c).lower() for c in out.columns]

    # Trend
    for length in DEFAULT_EMA:
        out[f"ema{length}"] = ema(out["close"], length)

    # Momentum
    out["rsi"] = rsi(out["close"], DEFAULT_RSI)
    out = out.join(macd(out["close"], *DEFAULT_MACD))
    out = out.join(stochastic(out))

    # Volatility
    out["atr"] = atr(out, DEFAULT_ATR)
    out["atr_pct"] = out["atr"] / out["close"]
    out["atr_percentile"] = (
        out["atr"].rolling(100, min_periods=20).rank(pct=True)
    )
    out = out.join(bollinger(out["close"]))

    # Trend strength
    out = out.join(adx(out, DEFAULT_ADX))
    out["adx_rising"] = out["adx"] > out["adx"].shift(3)

    # Structure / levels
    out = out.join(confirmed_swings(out, swing_lookback))
    out["swing_bias"] = swing_bias(out, swing_lookback)
    out = out.join(support_resistance(out, swing_lookback))

    # Patterns
    out = out.join(candlestick_patterns(out))

    # Simple session columns (index is UTC).
    if isinstance(out.index, pd.DatetimeIndex):
        out["hour"] = out.index.hour
        out["weekday"] = out.index.weekday

    return out


__all__ = [
    "add_indicators",
    "ema",
    "sma",
    "rsi",
    "macd",
    "true_range",
    "atr",
    "adx",
    "bollinger",
    "stochastic",
    "confirmed_swings",
    "swing_bias",
    "candlestick_patterns",
    "support_resistance",
]
