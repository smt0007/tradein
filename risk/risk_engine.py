# =============================================================================
# risk/risk_engine.py
# Risk management engine for Sprint 7.
#
# Two public functions:
#   calculate_position_size(account_balance, risk_pct, stop_loss_pips,
#                           pip_value=10.0) -> dict
#   validate_and_build_trade(confluence_result, account_balance=10000.0,
#                            risk_pct=1.0, min_rr=1.5, atr=None) -> dict
# =============================================================================

import sys

PROJECT_ROOT = r"C:\PTM"
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Above this entry price we treat the pair as JPY-quoted (1 pip = 0.01).
JPY_PRICE_THRESHOLD = 50.0

# Minimum stop-loss distance we accept. Anything tighter is rejected
# because position sizing becomes unreliable at sub-pip precision.
MIN_STOP_PIPS = 5.0

# Multiplier applied to ATR when ATR-based TP fallback kicks in.
TP_ATR_MULTIPLIER = 2.0

# Lot-size clamps.
LOT_MIN = 0.01
LOT_MAX = 10.0


# ---------------------------------------------------------------------------
# FUNCTION 1: calculate_position_size
# ---------------------------------------------------------------------------

def calculate_position_size(
    account_balance: float,
    risk_pct: float,
    stop_loss_pips: float,
    pip_value: float = 10.0,
) -> dict:
    """
    Convert a percentage risk budget into a lot size for a given stop
    distance. Assumes standard lot = $10/pip (configurable via pip_value).
    """

    risk_amount = account_balance * (risk_pct / 100.0)

    if stop_loss_pips is None or stop_loss_pips <= 0 or pip_value <= 0:
        lot_size = 0.0
    else:
        lot_size = risk_amount / (stop_loss_pips * pip_value)

    # Clamp to broker-realistic lot bounds and round to 2 decimals.
    lot_size = max(LOT_MIN, min(LOT_MAX, round(lot_size, 2)))

    return {
        "account_balance": account_balance,
        "risk_pct": risk_pct,
        "risk_amount": round(risk_amount, 2),
        "stop_loss_pips": stop_loss_pips,
        "lot_size": lot_size,
        "pip_value": pip_value,
    }


# ---------------------------------------------------------------------------
# FUNCTION 2: validate_and_build_trade
# ---------------------------------------------------------------------------

def validate_and_build_trade(
    confluence_result: dict,
    account_balance: float = 10000.0,
    risk_pct: float = 1.0,
    min_rr: float = 1.5,
    atr: float = None,
) -> dict:
    """
    Validate a confluence trade idea against risk rules, rebuild TP1
    when the natural R/R is below `min_rr`, and produce a complete trade
    plan with position sizing and a quality grade.
    """

    # --- Required fields --------------------------------------------------
    if not confluence_result:
        return {"valid": False, "reason": "No confluence result"}

    signal = confluence_result.get("signal")
    if signal == "WAIT":
        return {"valid": False, "reason": "No signal"}

    entry = confluence_result.get("entry")
    stop_loss = confluence_result.get("stop_loss")
    take_profit_1 = confluence_result.get("take_profit_1")
    take_profit_2 = confluence_result.get("take_profit_2")

    if stop_loss is None:
        return {"valid": False, "reason": "No stop loss"}
    if entry is None:
        return {"valid": False, "reason": "No entry price"}

    # --- Pip-size + risk distance -----------------------------------------
    is_jpy = entry > JPY_PRICE_THRESHOLD
    pip_size = 0.01 if is_jpy else 0.0001
    risk_pips = abs(entry - stop_loss) / pip_size

    if risk_pips < MIN_STOP_PIPS:
        return {
            "valid": False,
            "reason": f"Stop loss too tight ({risk_pips:.1f} pips)",
        }

    # --- Smart TP adjustment to meet minimum R/R --------------------------
    rr_adjusted = False
    notes: list[str] = []

    current_reward_pips = (
        abs(entry - take_profit_1) / pip_size
        if take_profit_1 is not None
        else 0.0
    )

    if current_reward_pips <= 0:
        rr_ratio = 0.0
    else:
        rr_ratio = round(current_reward_pips / risk_pips, 2)

    if take_profit_1 is not None and rr_ratio < min_rr:
        # Rebuild TP1 using ATR (or risk*min_rr fallback if no ATR).
        if atr is not None and atr > 0:
            if signal == "BUY":
                tp1_new = entry + (atr * TP_ATR_MULTIPLIER)
            else:  # SELL
                tp1_new = entry - (atr * TP_ATR_MULTIPLIER)
        else:
            tp1_new = entry + (risk_pips * pip_size * min_rr) * (
                1 if signal == "BUY" else -1
            )

        take_profit_1 = round(tp1_new, 5)
        current_reward_pips = abs(entry - take_profit_1) / pip_size
        rr_ratio = round(current_reward_pips / risk_pips, 2)
        rr_adjusted = True
        notes.append("TP adjusted to meet minimum R/R")

    # --- Final R/R gate ---------------------------------------------------
    if rr_ratio < min_rr:
        return {
            "valid": False,
            "reason": f"R/R {rr_ratio} below minimum {min_rr}",
        }

    # --- Position sizing --------------------------------------------------
    position = calculate_position_size(
        account_balance=account_balance,
        risk_pct=risk_pct,
        stop_loss_pips=risk_pips,
    )

    # --- Trade quality grade ---------------------------------------------
    confidence = confluence_result.get("confidence", 0)
    if confidence >= 80 and rr_ratio >= 2.0:
        quality = "A+"
    elif confidence >= 70 and rr_ratio >= 1.5:
        quality = "A"
    elif confidence >= 60 and rr_ratio >= 1.5:
        quality = "B"
    elif confidence >= 50 and rr_ratio >= 1.5:
        quality = "C"
    else:
        quality = "D"

    return {
        "valid": True,
        "symbol": confluence_result.get("symbol"),
        "timeframe": confluence_result.get("timeframe"),
        "signal": signal,
        "confidence": confidence,
        "quality": quality,
        "entry": entry,
        "stop_loss": stop_loss,
        "take_profit_1": round(take_profit_1, 5) if take_profit_1 is not None else None,
        "take_profit_2": take_profit_2,
        "risk_pips": round(risk_pips, 1),
        "reward_pips": round(current_reward_pips, 1),
        "rr_ratio": rr_ratio,
        "rr_adjusted": rr_adjusted,
        "position": position,
        "reasons": confluence_result.get("reasons", []) or [],
        "notes": notes,
    }
