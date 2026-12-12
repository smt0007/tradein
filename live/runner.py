# =============================================================================
# live/runner.py
# Automated OANDA demo runner.
#
# Safety defaults
# ---------------
# * Orders are only sent when PTM_EXECUTE_TRADES=1 or --execute is passed.
# * Credentials are read from .env, never hard-coded.
# * A STOP file (or PTM_KILL_SWITCH=1) blocks all new entries.
# * Daily loss and max-trade limits are enforced locally.
#
# Usage
# -----
#   python -m live.runner --check        # validate OANDA credentials
#   python -m live.runner --once         # one evaluation cycle (dry run)
#   python -m live.runner --execute      # fully automatic demo trading
# =============================================================================

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from brokers.oanda import OandaClient, OandaError
from config.secrets import OANDA_API_TOKEN, OANDA_ACCOUNT_ID
from config.settings import (
    BREAKEVEN_AT_R,
    CHECK_INTERVAL_SEC,
    EXECUTE_TRADES,
    KILL_SWITCH_FILE,
    LOG_DIR,
    MAX_DAILY_LOSS_PCT,
    MAX_HOLD_BARS,
    MAX_NOTIONAL_MULTIPLE,
    MAX_OPEN_TRADES,
    MAX_SPREAD_PIPS,
    MAX_TRADES_PER_DAY,
    OANDA_GRANULARITY,
    OANDA_INSTRUMENT,
    RISK_PCT,
    SYMBOL_NAME,
    TIMEFRAME,
)
from core.data import load_candles
from core.risk import daily_loss_limit_hit, size_plan, utc_today
from core.strategy import (
    StrategyConfig,
    build_plan,
    evaluate_row,
    htf_bias_series,
    prepare_frames,
)
from live import state


log = logging.getLogger("ptm")


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def setup_logging(verbose: bool = False) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    level = logging.DEBUG if verbose else logging.INFO
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S"
    )

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    console.setLevel(level)

    file_handler = RotatingFileHandler(
        LOG_DIR / "demo.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)

    log.setLevel(level)
    log.handlers.clear()
    log.addHandler(console)
    log.addHandler(file_handler)
    log.propagate = False


def kill_switch_active() -> bool:
    if os.getenv("PTM_KILL_SWITCH", "0").lower() in {"1", "true", "yes", "on"}:
        return True
    return KILL_SWITCH_FILE.exists()


def _fmt(value: float | None, digits: int = 5) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def notify(message: str) -> None:
    """Best-effort Telegram notification (optional)."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    try:
        import requests

        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=8,
        )
    except Exception as exc:  # never let alerts break trading
        log.debug("Telegram notify failed: %s", exc)


# ---------------------------------------------------------------------------
# Market data
# ---------------------------------------------------------------------------

def _drop_unclosed_yahoo_bar(df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    if df.empty or timeframe != "H1":
        return df
    now = pd.Timestamp.now(tz="UTC").tz_localize(None)
    last = df.index[-1]
    if last + pd.Timedelta(hours=1) > now:
        return df.iloc[:-1]
    return df


def get_market_data(
    client: OandaClient | None,
    symbol: str,
    timeframe: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if client is not None:
        h1 = client.get_candles(
            OANDA_INSTRUMENT,
            granularity=OANDA_GRANULARITY.get(timeframe, "H1"),
            count=800,
            include_incomplete=False,
        )
        d1 = client.get_candles(
            OANDA_INSTRUMENT,
            granularity=OANDA_GRANULARITY.get("D1", "D"),
            count=400,
            include_incomplete=False,
        )
        return h1, d1

    # Offline / dry-run fallback: use the local candle repository.
    h1 = load_candles(symbol, timeframe, limit=800)
    d1 = load_candles(symbol, "D1", limit=400)
    h1 = _drop_unclosed_yahoo_bar(h1, timeframe)
    return h1, d1


# ---------------------------------------------------------------------------
# Account helpers
# ---------------------------------------------------------------------------

def account_equity(client: OandaClient | None, fallback: float) -> float:
    if client is None:
        return fallback
    summary = client.get_account_summary()
    return float(summary.nav or summary.balance)


def broker_open_trades(client: OandaClient | None) -> list[dict]:
    """Return open broker trades for our instrument (empty when offline)."""
    if client is None:
        return []
    try:
        return [
            trade
            for trade in client.get_open_trades()
            if trade.get("instrument") == OANDA_INSTRUMENT
        ]
    except OandaError as exc:
        log.warning("Could not read open trades: %s", exc)
        # Fail safe: if we cannot confirm, assume something is open.
        return [{"trade_id": "unknown", "instrument": OANDA_INSTRUMENT}]


def reconcile_trades(client: OandaClient | None) -> None:
    """Sync the local open trade with the broker."""
    local = state.get_open_trade()
    if not local:
        return

    if client is None:
        return

    broker_trades = {str(t["trade_id"]): t for t in client.get_open_trades()}
    if str(local.get("trade_id")) in broker_trades:
        broker_trade = broker_trades[str(local["trade_id"])]
        log.info(
            "Open trade %s %s units=%s entry=%s uPL=$%.2f",
            local["trade_id"], local["signal"], local["units"],
            _fmt(float(local["entry"])), broker_trade["unrealized_pl"],
        )
        return

    # Not open at the broker: query the closed trade record.
    try:
        trade = client.get_trade(str(local["trade_id"]))
    except OandaError as exc:
        log.warning("Could not reconcile trade %s: %s", local["trade_id"], exc)
        return

    if str(trade.get("state", "")).upper() == "CLOSED":
        pnl = float(trade.get("realizedPL", 0.0))
        exit_price = float(trade.get("averageClosePrice", 0.0) or 0.0)
        state.record_trade_close(
            trade_id=str(local["trade_id"]),
            exit_price=exit_price,
            pnl_usd=pnl,
            outcome="WIN" if pnl > 0 else "LOSS",
            closed_at=trade.get("closeTime"),
        )
        log.info(
            "Trade %s closed at broker: exit=%s P&L=$%.2f",
            local["trade_id"], _fmt(exit_price), pnl,
        )
        notify(f"PTM demo trade closed: {local['signal']} P&L ${pnl:.2f}")


def manage_time_exit(client: OandaClient | None, h1: pd.DataFrame) -> bool:
    """
    Close a position that has been held for MAX_HOLD_BARS H1 bars.

    This mirrors the backtester's TIME exit so live and backtest agree.
    Returns True when a position was closed.
    """
    if client is None or MAX_HOLD_BARS <= 0 or h1.empty:
        return False

    local = state.get_open_trade()
    if not local or not local.get("trade_id") or not local.get("opened_at"):
        return False

    try:
        opened = pd.Timestamp(local["opened_at"])
        if opened.tzinfo is None:
            opened = opened.tz_localize("UTC")
        last_bar = h1.index[-1]
        if last_bar.tzinfo is None:
            last_bar = last_bar.tz_localize("UTC")
        held_bars = int((last_bar - opened).total_seconds() // 3600)
    except (TypeError, ValueError):
        return False

    if held_bars < MAX_HOLD_BARS:
        return False

    try:
        fill = client.close_trade(str(local["trade_id"]))
    except OandaError as exc:
        log.warning("Time exit failed for %s: %s", local["trade_id"], exc)
        return False

    pnl = float(fill.get("pl", 0.0))
    state.record_trade_close(
        trade_id=str(local["trade_id"]),
        exit_price=float(fill.get("price", 0.0) or 0.0),
        pnl_usd=pnl,
        outcome="WIN" if pnl > 0 else "LOSS",
        closed_at=fill.get("time"),
    )
    log.info(
        "TIME EXIT after %d bars: %s P&L=$%.2f",
        held_bars, local["trade_id"], pnl,
    )
    notify(f"PTM demo time exit {local['signal']} after {held_bars} bars: ${pnl:.2f}")
    return True


def manage_breakeven(client: OandaClient | None, pricing: dict | None) -> None:
    if client is None or pricing is None or BREAKEVEN_AT_R <= 0:
        return
    local = state.get_open_trade()
    if not local or not local.get("trade_id"):
        return

    entry = float(local["entry"])
    stop = float(local["stop_loss"]) if local.get("stop_loss") is not None else None
    if stop is None:
        return
    risk = abs(entry - stop)
    if risk <= 0:
        return

    price = pricing["mid"]
    reached = (
        price >= entry + BREAKEVEN_AT_R * risk
        if local["signal"] == "BUY"
        else price <= entry - BREAKEVEN_AT_R * risk
    )
    if not reached:
        return

    key = f"breakeven:{local['trade_id']}"
    if state.get_kv(key) == "1":
        return

    try:
        client.set_trade_orders(str(local["trade_id"]), stop_loss_price=entry)
        state.update_trade_stop(str(local["trade_id"]), entry)
        state.set_kv(key, "1")
        log.info("Moved stop to breakeven for trade %s at %s", local["trade_id"], _fmt(entry))
    except OandaError as exc:
        log.warning("Breakeven update failed for %s: %s", local["trade_id"], exc)


# ---------------------------------------------------------------------------
# Signal cycle
# ---------------------------------------------------------------------------

def trading_halted_today(equity: float) -> bool:
    today = utc_today().isoformat()
    key = f"day_start_equity:{today}"
    start = state.get_kv(key)
    if start is None:
        state.set_kv(key, equity)
        return False
    hit, loss_pct = daily_loss_limit_hit(float(start), equity, MAX_DAILY_LOSS_PCT)
    if hit:
        log.warning(
            "Daily loss limit hit (%.2f%% >= %.2f%%). No new entries today.",
            loss_pct, MAX_DAILY_LOSS_PCT,
        )
    return hit


def run_cycle(
    client: OandaClient | None,
    execute: bool,
    strategy_cfg: StrategyConfig,
    fallback_equity: float,
    instrument_info=None,
    account_to_quote: float = 1.0,
) -> None:
    dry_run = not execute
    now = datetime.now(timezone.utc)
    state.set_kv("runner_mode", "EXECUTE" if execute else "DRY-RUN")
    state.set_kv("runner_heartbeat", now.strftime("%Y-%m-%d %H:%M:%S UTC"))
    log.info("Cycle start | %s | mode=%s", now.strftime("%Y-%m-%d %H:%M UTC"),
             "EXECUTE" if execute else "DRY-RUN")

    if kill_switch_active():
        log.warning("Kill switch active — no new entries.")
        return

    # Sync broker state first.
    reconcile_trades(client)
    broker_open = broker_open_trades(client)

    equity = account_equity(client, fallback_equity)
    log.info("Equity: $%.2f", equity)
    open_count = len(broker_open) if broker_open else (1 if state.get_open_trade() else 0)
    state.record_equity(equity, nav=equity, open_trades=open_count)

    if trading_halted_today(equity):
        return

    h1, d1 = get_market_data(client, SYMBOL_NAME, TIMEFRAME)
    if h1 is None or h1.empty:
        log.warning("No market data available.")
        return

    # Match the backtester's maximum holding period before evaluating entries.
    if manage_time_exit(client, h1):
        return

    # Optional breakeven management for an existing position.
    if BREAKEVEN_AT_R > 0 and client is not None and (
        state.get_open_trade() or broker_open
    ):
        try:
            manage_breakeven(client, client.get_pricing(OANDA_INSTRUMENT))
        except OandaError as exc:
            log.debug("Breakeven pricing unavailable: %s", exc)

    last_bar = h1.index[-1]
    bar_key = f"last_evaluated_bar:{SYMBOL_NAME}:{TIMEFRAME}"
    if state.get_kv(bar_key) == str(last_bar):
        log.debug("Bar %s already evaluated.", last_bar)
        return

    h1, d1 = prepare_frames(h1, d1)
    bias_series = htf_bias_series(d1, h1.index)
    bias = str(bias_series.iloc[-1])

    signal, score, reasons = evaluate_row(
        h1, len(h1) - 1, bias, strategy_cfg, pip_size=instrument_info.pip_size if instrument_info else 0.0001
    )
    state.set_kv(bar_key, str(last_bar))
    log.info(
        "Bar %s | close=%s | bias=%s | signal=%s | score=%.0f",
        last_bar,
        _fmt(float(h1['close'].iloc[-1])),
        bias,
        signal,
        score,
    )

    if signal == "WAIT":
        return

    pricing = None
    if client is not None:
        pricing = client.get_pricing(OANDA_INSTRUMENT)
        pip = instrument_info.pip_size if instrument_info else 0.0001
        spread_pips = pricing["spread"] / pip
        log.info(
            "Pricing: bid=%s ask=%s spread=%.2f pips",
            _fmt(pricing["bid"]), _fmt(pricing["ask"]), spread_pips,
        )
        if spread_pips > MAX_SPREAD_PIPS:
            log.warning("Spread %.2f pips > %.2f — skipping entry.", spread_pips, MAX_SPREAD_PIPS)
            return
        entry_price = pricing["ask"] if signal == "BUY" else pricing["bid"]
    else:
        entry_price = float(h1["close"].iloc[-1])

    plan = build_plan(
        h1, len(h1) - 1, signal, score, reasons, strategy_cfg,
        pip_size=instrument_info.pip_size if instrument_info else 0.0001,
        entry_price=entry_price,
    )
    if plan is None:
        log.info("Setup rejected by stop/target construction rules.")
        return

    log.info(
        "Plan: %s entry=%s SL=%s TP=%s risk=%.1f pips R/R=%.2f",
        plan.signal, _fmt(plan.entry), _fmt(plan.stop_loss),
        _fmt(plan.take_profit), plan.risk_pips, plan.rr,
    )

    if state.get_open_trade() or broker_open:
        log.info("Position already open — signal logged, no new order.")
        state.record_signal(SYMBOL_NAME, TIMEFRAME, last_bar, plan, acted=False)
        return

    if state.trades_opened_today() >= MAX_TRADES_PER_DAY:
        log.info("Max trades/day (%d) reached.", MAX_TRADES_PER_DAY)
        state.record_signal(SYMBOL_NAME, TIMEFRAME, last_bar, plan, acted=False)
        return

    if MAX_OPEN_TRADES < 1:
        log.info("MAX_OPEN_TRADES=0 — entries disabled.")
        return

    sizing = size_plan(
        plan, equity=equity, risk_pct=RISK_PCT,
        max_notional_multiple=MAX_NOTIONAL_MULTIPLE,
        account_to_quote=account_to_quote,
    )
    if not sizing.valid:
        log.warning("Position sizing rejected: %s", sizing.reason)
        state.record_signal(SYMBOL_NAME, TIMEFRAME, last_bar, plan, acted=False)
        return

    log.info(
        "Sizing: %d units | risk $%.2f | notional $%.2f %s",
        sizing.units, sizing.risk_usd, sizing.notional, sizing.reason,
    )

    if dry_run:
        log.info("DRY-RUN: order not sent. Add --execute / PTM_EXECUTE_TRADES=1 to trade.")
        state.record_signal(SYMBOL_NAME, TIMEFRAME, last_bar, plan, acted=False)
        return

    if client is None:
        log.error("Execute requested but no OANDA client is configured.")
        return

    units = sizing.units if plan.signal == "BUY" else -sizing.units
    client_tag = f"ptm-{SYMBOL_NAME}-{pd.Timestamp(last_bar).strftime('%Y%m%d%H%M')}"

    try:
        fill = client.create_market_order(
            instrument=OANDA_INSTRUMENT,
            units=units,
            stop_loss_price=plan.stop_loss,
            take_profit_price=plan.take_profit,
            client_tag=client_tag,
            comment=f"{plan.signal} score={plan.score:.0f} rr={plan.rr}",
        )
    except OandaError as exc:
        log.error("Order failed: %s", exc)
        state.record_signal(SYMBOL_NAME, TIMEFRAME, last_bar, plan, acted=False)
        return

    state.record_signal(SYMBOL_NAME, TIMEFRAME, last_bar, plan, acted=True)
    state.record_trade_open(
        broker="oanda",
        trade_id=fill.get("trade_id"),
        order_id=fill.get("order_id"),
        symbol=SYMBOL_NAME,
        signal=plan.signal,
        units=abs(units),
        entry=fill.get("price", plan.entry),
        stop_loss=plan.stop_loss,
        take_profit=plan.take_profit,
        client_tag=client_tag,
        opened_at=fill.get("time"),
    )
    log.info(
        "ORDER FILLED: %s %d units @ %s | trade_id=%s | balance=$%.2f",
        plan.signal, units, _fmt(fill.get("price")), fill.get("trade_id"),
        fill.get("account_balance", 0.0),
    )
    notify(
        f"PTM demo {plan.signal} {SYMBOL_NAME} {units}u @ {_fmt(fill.get('price'))} "
        f"SL {_fmt(plan.stop_loss)} TP {_fmt(plan.take_profit)}"
    )


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="PTM OANDA demo runner")
    parser.add_argument("--check", action="store_true", help="check credentials and exit")
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    parser.add_argument("--execute", action="store_true", help="send demo orders")
    parser.add_argument("--dry-run", action="store_true", help="force dry run")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    setup_logging(args.verbose)
    state.init_state()

    execute = EXECUTE_TRADES
    if args.execute:
        execute = True
    if args.dry_run:
        execute = False

    client: OandaClient | None = None
    instrument_info = None
    account_to_quote = 1.0

    if OANDA_ACCOUNT_ID and OANDA_API_TOKEN:
        try:
            client = OandaClient()
            instrument_info = client.get_instrument(OANDA_INSTRUMENT)
            summary = client.get_account_summary()
            quote_currency = OANDA_INSTRUMENT.split("_")[1]
            account_to_quote = client.get_conversion_rate(
                summary.currency, quote_currency
            )
            log.info(
                "OANDA connected | env=%s | account=%s | %s | balance=%s%.2f | margin=%s%.2f",
                client.env, summary.account_id, summary.currency,
                summary.currency, summary.balance,
                summary.currency, summary.margin_available,
            )
            log.info(
                "Conversion: 1 %s = %.5f %s (sizing uses this rate)",
                summary.currency, account_to_quote, quote_currency,
            )
            if args.check:
                pricing = client.get_pricing(OANDA_INSTRUMENT)
                log.info(
                    "Instrument %s pip=%s | pricing bid=%s ask=%s spread=%s",
                    instrument_info.name, instrument_info.pip_size,
                    _fmt(pricing["bid"]), _fmt(pricing["ask"]),
                    _fmt(pricing["spread"] * 10 ** instrument_info.display_precision, 1),
                )
                print("OANDA check OK")
                return 0
        except OandaError as exc:
            log.error("OANDA connection failed: %s", exc)
            if args.check:
                return 2
    else:
        log.warning(
            "No OANDA credentials found (.env OANDA_ACCOUNT_ID / OANDA_API_TOKEN). "
            "Running in offline dry-run mode."
        )
        if args.check:
            print("Missing OANDA credentials in .env")
            return 2

    strategy_cfg = StrategyConfig(
        target_rr=float(os.getenv("PTM_TARGET_RR", "2.0")),
        min_rr=float(os.getenv("PTM_MIN_RR", "1.5")),
        breakeven_at_r=BREAKEVEN_AT_R,
    )

    fallback_equity = float(os.getenv("PTM_ACCOUNT_BALANCE", "10000"))

    if args.once:
        try:
            run_cycle(
                client, execute, strategy_cfg, fallback_equity,
                instrument_info, account_to_quote,
            )
        except Exception as exc:
            log.exception("Cycle failed: %s", exc)
            return 1
        return 0

    log.info(
        "Starting demo loop | symbol=%s %s | risk=%.2f%%/trade | daily_loss=%.2f%% | execute=%s",
        SYMBOL_NAME, TIMEFRAME, RISK_PCT, MAX_DAILY_LOSS_PCT, execute,
    )

    while True:
        try:
            run_cycle(
                client, execute, strategy_cfg, fallback_equity,
                instrument_info, account_to_quote,
            )
        except KeyboardInterrupt:
            log.info("Stopped by user.")
            return 0
        except Exception as exc:
            log.exception("Cycle error: %s", exc)

        try:
            time.sleep(max(5, CHECK_INTERVAL_SEC))
        except KeyboardInterrupt:
            log.info("Stopped by user.")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
