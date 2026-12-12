# =============================================================================
# confluence/confluence_engine.py
# Confluence engine for Sprint 6.
#
# Combines the trend + structure, S/R, and momentum engines into a single
# trade signal with risk parameters.
#
# Two public functions:
#   score_confluence(structure, sr, momentum) -> dict
#   get_confluence(symbol, timeframe, limit=500) -> dict
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from market_structure.structure import analyse_structure
from momentum.momentum_engine import get_momentum_analysis
from support_resistance.sr_engine import get_sr_levels


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Above this price we treat the pair as JPY-quoted (1 pip = 0.01).
JPY_PRICE_THRESHOLD = 50.0

# BUY / SELL / WAIT thresholds on the normalized 0-100 score.
BUY_THRESHOLD = 65
SELL_THRESHOLD = 35


# ---------------------------------------------------------------------------
# FUNCTION 1: score_confluence
# ---------------------------------------------------------------------------

def score_confluence(structure: dict, sr: dict, momentum: dict) -> dict:
    """
    Combine the three engines' dicts into one weighted score with reasons.

    The raw score is the sum of weighted contributions from each component,
    then mapped to a 0-100 normalized score.
    """

    trend = structure.get("trend", {}) or {}
    trend_str = trend.get("trend")
    ema_align = trend.get("ema_alignment")
    trend_strength = trend.get("trend_strength")

    rsi = momentum.get("rsi", {}) or {}
    macd = momentum.get("macd", {}) or {}
    vol = momentum.get("volatility", {}) or {}

    components: dict[str, int] = {}
    reasons: list[str] = []
    raw_score = 0

    def _add(name: str, value: int, label: str) -> None:
        nonlocal raw_score
        components[name] = value
        raw_score += value
        if value > 0:
            reasons.append(f"\u2705 {name}: {label} (+{value})")
        elif value < 0:
            reasons.append(f"\u274c {name}: {label} ({value})")
        else:
            reasons.append(f"\u26a0\ufe0f  {name}: {label} (+0)")

    # --- Trend (max +/-25) ---------------------------------------------------
    if trend_str == "Bullish":
        _add("Trend", 25, "Bullish")
    elif trend_str == "Bearish":
        _add("Trend", -25, "Bearish")
    elif trend_str == "Ranging":
        # Spec: +10 for ranging as a small positive neutral.
        _add("Trend", 10, "Ranging")
    else:
        _add("Trend", 0, "Unknown")

    # --- EMA alignment (max +/-15) ------------------------------------------
    if ema_align == "Bullish":
        _add("EMA", 15, "Bullish")
    elif ema_align == "Bearish":
        _add("EMA", -15, "Bearish")
    else:
        _add("EMA", 0, "Mixed")

    # --- Trend strength (max +10) -------------------------------------------
    if trend_strength == "Strong":
        _add("Strength", 10, "Strong")
    else:
        _add("Strength", 0, "Weak")

    # --- Momentum overall (max +/-20) ---------------------------------------
    momentum_overall = momentum.get("overall")
    if momentum_overall == "Bullish":
        _add("Momentum", 20, "Bullish")
    elif momentum_overall == "Bearish":
        _add("Momentum", -20, "Bearish")
    else:
        _add("Momentum", 0, "Neutral")

    # --- MACD (base +/-10 + bonus +/-5) -------------------------------------
    macd_mom = macd.get("momentum")
    macd_cross = macd.get("crossover")
    if macd_mom == "Bullish":
        _add("MACD", 10, "Bullish")
    elif macd_mom == "Bearish":
        _add("MACD", -10, "Bearish")
    else:
        _add("MACD", 0, "Mixed")

    if macd_cross == "Bullish":
        _add("MACD Crossover", 5, "Bullish crossover")
    elif macd_cross == "Bearish":
        _add("MACD Crossover", -5, "Bearish crossover")
    else:
        _add("MACD Crossover", 0, "None")

    # --- RSI (max +/-10) ----------------------------------------------------
    rsi_signal = rsi.get("signal")
    if rsi_signal == "Bullish":
        _add("RSI", 10, "Bullish")
    elif rsi_signal == "Bearish":
        _add("RSI", -10, "Bearish")
    else:
        _add("RSI", 0, "Neutral")

    # --- Divergence (max +/-10) ---------------------------------------------
    divergence = rsi.get("divergence")
    if divergence == "Bullish":
        _add("Divergence", 10, "Bullish")
    elif divergence == "Bearish":
        _add("Divergence", -10, "Bearish")
    else:
        _add("Divergence", 0, "None")

    # --- Volatility (max +5, min -10) ---------------------------------------
    vol_state = vol.get("volatility")
    if vol_state == "Normal":
        _add("Volatility", 5, "Normal")
    elif vol_state == "High":
        _add("Volatility", 3, "High")
    elif vol_state == "Low":
        _add("Volatility", -10, "Low")
    else:
        _add("Volatility", 0, "Unknown")

    # --- Price near support / resistance ------------------------------------
    sup_pips = sr.get("support_distance_pips")
    res_pips = sr.get("resistance_distance_pips")
    near_support = sup_pips is not None and sup_pips < 20
    near_resistance = res_pips is not None and res_pips < 20
    if near_support and not near_resistance:
        _add("S/R Proximity", 10, f"Near support ({sup_pips} pips)")
    elif near_resistance and not near_support:
        _add("S/R Proximity", -10, f"Near resistance ({res_pips} pips)")
    elif near_support and near_resistance:
        _add("S/R Proximity", 0, "Between nearby levels")
    else:
        _add("S/R Proximity", 0, "Mid-range")

    # --- Normalize to 0-100 -------------------------------------------------
    # raw_score lives in [-105, +105]; map linearly to [0, 100].
    normalized = int((raw_score + 105) / 210 * 100)
    normalized = max(0, min(100, normalized))

    if normalized >= BUY_THRESHOLD:
        signal = "BUY"
    elif normalized <= SELL_THRESHOLD:
        signal = "SELL"
    else:
        signal = "WAIT"

    return {
        "signal": signal,
        "confidence": normalized,
        "raw_score": raw_score,
        "reasons": reasons,
        "components": components,
    }


# ---------------------------------------------------------------------------
# FUNCTION 2: get_confluence
# ---------------------------------------------------------------------------

def get_confluence(symbol: str, timeframe: str, limit: int = 500) -> dict:
    """
    Run all three engines, score them, and derive a trade setup with
    entry / stop loss / take profit / risk-reward.
    """

    structure = analyse_structure(symbol, timeframe, limit)
    sr = get_sr_levels(symbol, timeframe, limit)
    momentum = get_momentum_analysis(symbol, timeframe, limit)

    # Treat any missing engine result as empty.
    if not structure or not sr or not momentum:
        print(
            f"  [WARN] Empty result from one of the engines for "
            f"{symbol} {timeframe}.",
            flush=True,
        )
        return {}

    score = score_confluence(structure, sr, momentum)
    signal = score["signal"]

    entry = sr.get("current_price")
    atr = sr.get("atr")

    # Default: no trade setup until we have a real signal.
    stop_loss = take_profit_1 = take_profit_2 = None
    risk_pips = reward_pips = None

    if entry is not None and atr is not None:
        is_jpy = entry > JPY_PRICE_THRESHOLD
        pip_size = 0.01 if is_jpy else 0.0001

        support_levels = sr.get("support", []) or []
        resistance_levels = sr.get("resistance", []) or []
        nearest_support = sr.get("nearest_support")
        nearest_resistance = sr.get("nearest_resistance")

        if signal == "BUY":
            stop_loss = round(
                nearest_support - atr * 0.5, 5
            ) if nearest_support is not None else round(entry - atr, 5)
            take_profit_1 = round(nearest_resistance, 5) if nearest_resistance is not None else round(entry + atr, 5)
            take_profit_2 = (
                round(resistance_levels[1], 5)
                if len(resistance_levels) > 1
                else round(entry + atr * 3, 5)
            )

        elif signal == "SELL":
            stop_loss = round(
                nearest_resistance + atr * 0.5, 5
            ) if nearest_resistance is not None else round(entry + atr, 5)
            take_profit_1 = round(nearest_support, 5) if nearest_support is not None else round(entry - atr, 5)
            take_profit_2 = (
                round(support_levels[1], 5)
                if len(support_levels) > 1
                else round(entry - atr * 3, 5)
            )

        # Compute pip distances.
        if stop_loss is not None:
            risk_pips = abs(entry - stop_loss) / pip_size
        if take_profit_1 is not None:
            reward_pips = abs(take_profit_1 - entry) / pip_size

    rr_ratio = (
        round(reward_pips / risk_pips, 2)
        if (risk_pips and reward_pips and risk_pips > 0)
        else None
    )

    def _round_pips(v):
        return round(v, 1) if v is not None else None

    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "signal": signal,
        "confidence": score["confidence"],
        "reasons": score["reasons"],
        "components": score["components"],
        "entry": round(entry, 5) if entry is not None else None,
        "stop_loss": stop_loss,
        "take_profit_1": take_profit_1,
        "take_profit_2": take_profit_2,
        "risk_pips": _round_pips(risk_pips),
        "reward_pips": _round_pips(reward_pips),
        "rr_ratio": rr_ratio,
    }
