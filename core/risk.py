# =============================================================================
# core/risk.py
# Position sizing and account-level risk guards.
# =============================================================================

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone

from core.strategy import TradePlan


@dataclass(frozen=True)
class PositionSize:
    units: int
    risk_usd: float
    stop_distance: float
    notional: float
    risk_pct: float
    valid: bool
    reason: str = ""


def calculate_units(
    equity: float,
    risk_pct: float,
    entry: float,
    stop_loss: float,
    max_notional_multiple: float = 10.0,
    min_units: int = 1,
    account_to_quote: float = 1.0,
) -> PositionSize:
    """
    Size a position so a stop-out loses ``risk_pct`` of *account* equity.

    ``account_to_quote`` converts one unit of account currency into the
    instrument's quote currency (e.g. AUD→USD ≈ 0.65 for a GBP_USD trade on
    an AUD account).  P&L for XXX/YYY is (units × price change) in YYY, so the
    risk amount must be expressed in YYY before dividing by the stop distance.
    """
    stop_distance = abs(float(entry) - float(stop_loss))
    equity = float(equity)
    account_to_quote = float(account_to_quote)

    # Risk budget expressed in the quote currency.
    risk_quote = equity * float(risk_pct) / 100.0 * account_to_quote

    if (
        equity <= 0 or entry <= 0 or stop_distance <= 0
        or account_to_quote <= 0
    ):
        return PositionSize(
            0, risk_quote, stop_distance, 0.0, risk_pct, False, "invalid inputs"
        )

    raw_units = risk_quote / stop_distance
    max_units = (equity * max_notional_multiple * account_to_quote) / entry
    units = int(round(min(raw_units, max_units)))

    if units < min_units:
        return PositionSize(
            units, risk_quote, stop_distance, units * entry, risk_pct, False,
            f"size {units} below minimum {min_units}",
        )

    notional = units * entry
    reason = ""
    if raw_units > max_units:
        reason = "capped by max notional exposure"

    return PositionSize(
        units=units,
        risk_usd=round(risk_quote, 2),  # quote-currency risk
        stop_distance=stop_distance,
        notional=round(notional, 2),
        risk_pct=risk_pct,
        valid=True,
        reason=reason,
    )


def size_plan(
    plan: TradePlan,
    equity: float,
    risk_pct: float,
    max_notional_multiple: float = 10.0,
    min_units: int = 1,
    account_to_quote: float = 1.0,
) -> PositionSize:
    return calculate_units(
        equity=equity,
        risk_pct=risk_pct,
        entry=plan.entry,
        stop_loss=plan.stop_loss,
        max_notional_multiple=max_notional_multiple,
        min_units=min_units,
        account_to_quote=account_to_quote,
    )


def daily_loss_limit_hit(
    day_start_equity: float,
    current_equity: float,
    max_daily_loss_pct: float,
) -> tuple[bool, float]:
    """Return (hit, loss_pct) for the current UTC day."""
    if day_start_equity <= 0:
        return False, 0.0
    loss_pct = (day_start_equity - current_equity) / day_start_equity * 100.0
    return loss_pct >= max_daily_loss_pct, round(loss_pct, 2)


def utc_today() -> date:
    return datetime.now(timezone.utc).date()


__all__ = [
    "PositionSize",
    "calculate_units",
    "size_plan",
    "daily_loss_limit_hit",
    "utc_today",
]
