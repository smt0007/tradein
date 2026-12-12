# =============================================================================
# scripts/check_oanda.py
# Verify OANDA demo credentials, instrument metadata, pricing and sizing.
#
# Run:
#   python scripts/check_oanda.py
# =============================================================================

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brokers.oanda import OandaClient, OandaError
from config.secrets import OANDA_ACCOUNT_ID, OANDA_API_TOKEN
from config.settings import OANDA_INSTRUMENT, RISK_PCT
from core.risk import calculate_units


def main() -> int:
    if not OANDA_ACCOUNT_ID or not OANDA_API_TOKEN:
        print("Missing OANDA credentials.")
        print("1. Create a free practice account at https://www.oanda.com/")
        print("2. Generate a personal API token (Manage API Access).")
        print("3. Copy .env.example to .env and fill OANDA_ACCOUNT_ID / OANDA_API_TOKEN.")
        return 2

    try:
        client = OandaClient()
        summary = client.get_account_summary()
        info = client.get_instrument(OANDA_INSTRUMENT)
        pricing = client.get_pricing(OANDA_INSTRUMENT)
        candles = client.get_candles(OANDA_INSTRUMENT, "H1", count=5)
    except OandaError as exc:
        print(f"OANDA error: {exc}")
        return 1

    print("=" * 60)
    print("  OANDA CONNECTION OK")
    print("=" * 60)
    print(f"Environment     : {client.env}")
    print(f"Account         : {summary.account_id}")
    print(f"Currency        : {summary.currency}")
    print(f"Balance         : {summary.balance:,.2f}")
    print(f"NAV             : {summary.nav:,.2f}")
    print(f"Margin available: {summary.margin_available:,.2f}")
    print(f"Open trades     : {summary.open_trade_count}")
    print("-" * 60)
    print(f"Instrument      : {info.name} ({info.display_name})")
    print(f"Pip size        : {info.pip_size}")
    print(f"Display decimal : {info.display_precision}")
    print(f"Bid / Ask       : {pricing['bid']} / {pricing['ask']}")
    print(f"Spread          : {pricing['spread'] / info.pip_size:.2f} pips")
    print("-" * 60)
    print("Last H1 candles (completed):")
    print(candles.tail(5).to_string())
    print("-" * 60)

    stop_distance = 0.0030  # 30 pips on GBP_USD
    quote_currency = OANDA_INSTRUMENT.split("_")[1]
    account_to_quote = client.get_conversion_rate(summary.currency, quote_currency)
    sizing = calculate_units(
        equity=summary.nav or summary.balance,
        risk_pct=RISK_PCT,
        entry=pricing["ask"],
        stop_loss=pricing["ask"] - stop_distance,
        account_to_quote=account_to_quote,
    )
    print(
        f"Conversion      : 1 {summary.currency} = {account_to_quote:.5f} "
        f"{quote_currency}"
    )
    print(
        f"Example size at {RISK_PCT}% risk / 30-pip stop: "
        f"{sizing.units:,} units "
        f"(risk {sizing.risk_usd:,.2f} {quote_currency} = "
        f"{(summary.nav or summary.balance) * RISK_PCT / 100:,.2f} {summary.currency})"
    )
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
