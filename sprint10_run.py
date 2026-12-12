import sys
sys.path.insert(0, r"C:\PTM")

import time
from datetime import datetime, timezone

from config.settings import (
    ACCOUNT_BALANCE, RISK_PCT, MAX_DAILY_LOSS_PCT,
    ATR_SL_MULTIPLIER, ATR_TP_MULTIPLIER,
    SYMBOL_NAME, CHECK_INTERVAL_SEC
)
from trading.paper_store import (
    init_tables, save_trade, close_trade,
    get_open_trade, get_daily_pnl, get_performance_summary
)
from trading.live_signal import get_live_signal


def calculate_trade_params(signal, close, atr,
                           balance, risk_pct,
                           sl_mult, tp_mult):
    pip_size = 0.0001
    risk_usd = balance * (risk_pct / 100)

    if signal == "BUY":
        sl = close - (atr * sl_mult)
        tp = close + (atr * tp_mult)
    else:
        sl = close + (atr * sl_mult)
        tp = close - (atr * tp_mult)

    sl_pips = abs(close - sl) / pip_size
    if sl_pips < 1:
        sl_pips = 1

    pip_value = 10.0
    lot_size = round(risk_usd / (sl_pips * pip_value), 2)
    lot_size = max(0.01, min(lot_size, 10.0))

    return {
        "sl": round(sl, 5),
        "tp": round(tp, 5),
        "sl_pips": round(sl_pips, 1),
        "tp_pips": round(abs(close - tp) / pip_size, 1),
        "lot_size": lot_size,
        "risk_usd": round(risk_usd, 2)
    }


def check_and_close_trade(trade, current_price):
    entry  = trade['entry_price']
    sl     = trade['stop_loss']
    tp     = trade['take_profit']
    signal = trade['signal']
    pip_size = 0.0001

    hit_sl = False
    hit_tp = False

    if signal == "BUY":
        if current_price <= sl:
            hit_sl = True
        if current_price >= tp:
            hit_tp = True
    else:
        if current_price >= sl:
            hit_sl = True
        if current_price <= tp:
            hit_tp = True

    if hit_tp:
        close_px = tp
        outcome  = "WIN"
    elif hit_sl:
        close_px = sl
        outcome  = "LOSS"
    else:
        return False

    if signal == "BUY":
        profit_pips = (close_px - entry) / pip_size
    else:
        profit_pips = (entry - close_px) / pip_size

    profit_usd = round(profit_pips * trade['lot_size'] * 10, 2)

    close_trade(trade['id'], close_px,
                profit_usd, round(profit_pips, 1), outcome)

    emoji = "✅" if outcome == "WIN" else "❌"
    print(f"  {emoji} Trade CLOSED: {outcome}")
    print(f"     Entry  : {entry:.5f}")
    print(f"     Close  : {close_px:.5f}")
    print(f"     Pips   : {profit_pips:+.1f}")
    print(f"     P&L    : ${profit_usd:+.2f}")
    return True


def main():
    init_tables()
    balance = ACCOUNT_BALANCE

    print("=" * 52)
    print("  📈 Forex Intelligence — Paper Trader")
    print(f"  Pair    : {SYMBOL_NAME} H1")
    print(f"  Balance : ${balance:,.2f}")
    print(f"  Risk    : {RISK_PCT}% per trade  (${balance*RISK_PCT/100:.2f})")
    print("=" * 52)

    cycle = 0

    while True:
        try:
            cycle += 1
            now = datetime.now(timezone.utc)
            print(f"\n{'='*52}")
            print(f"  Cycle #{cycle}  |  {now.strftime('%Y-%m-%d %H:%M UTC')}")
            print(f"{'='*52}")

            # Daily loss check
            daily_pnl = get_daily_pnl()
            max_loss = -(balance * MAX_DAILY_LOSS_PCT / 100)
            if daily_pnl < max_loss:
                print(f"  🛑 Daily loss limit hit (${daily_pnl:.2f})")
                print(f"     Trading paused until tomorrow.")
                time.sleep(CHECK_INTERVAL_SEC)
                continue

            # Fetch current price
            signal_result = get_live_signal()
            signal   = signal_result[0]
            last_row = signal_result[1]

            if last_row is None:
                print("  Signal: WAIT — skipping this cycle")
                now = datetime.now(timezone.utc)
                secs = (60 - now.minute) * 60 - now.second
                if secs < 60: secs += 3600
                print(f"  Next check in {secs//60} min")
                time.sleep(secs)
                continue

            current_price = float(last_row['close'])
            atr = float(last_row['atr'])

            # Check open trade
            open_trade = get_open_trade()
            if open_trade:
                print(f"\n  Open trade: {open_trade['signal']} "
                      f"@ {open_trade['entry_price']:.5f}")
                print(f"  Current price: {current_price:.5f}")
                closed = check_and_close_trade(open_trade, current_price)
                if closed:
                    open_trade = None
                    perf = get_performance_summary(balance)
                    print(f"\n  📊 Running stats:")
                    print(f"     Trades : {perf['total_trades']}  "
                          f"({perf['wins']}W / {perf['losses']}L)")
                    print(f"     Win rate: {perf['win_rate']}%")
                    print(f"     Total pips: {perf['total_pips']:+.1f}")
                    print(f"     Profit factor: {perf['profit_factor']}")
                else:
                    entry = open_trade['entry_price']
                    sig   = open_trade['signal']
                    if sig == "BUY":
                        live_pips = (current_price - entry) / 0.0001
                    else:
                        live_pips = (entry - current_price) / 0.0001
                    print(f"  Trade still open — "
                          f"live P&L: {live_pips:+.1f} pips")

            # Open new trade if no open position and signal fires
            if not open_trade and signal in ("BUY", "SELL"):
                params = calculate_trade_params(
                    signal, current_price, atr,
                    balance, RISK_PCT,
                    ATR_SL_MULTIPLIER, ATR_TP_MULTIPLIER
                )
                trade_id = save_trade(
                    SYMBOL_NAME, signal,
                    current_price,
                    params['sl'],
                    params['tp'],
                    params['lot_size'],
                    params['risk_usd']
                )
                print(f"\n  🚀 NEW TRADE OPENED")
                print(f"     Signal  : {signal}")
                print(f"     Entry   : {current_price:.5f}")
                print(f"     Stop    : {params['sl']:.5f}  "
                      f"(-{params['sl_pips']:.1f} pips)")
                print(f"     Target  : {params['tp']:.5f}  "
                      f"(+{params['tp_pips']:.1f} pips)")
                print(f"     Lot size: {params['lot_size']}")
                print(f"     Risk    : ${params['risk_usd']:.2f}")

            elif not open_trade:
                print(f"\n  ⏳ Signal: WAIT — no trade this cycle")

            # Sleep until next hour
            now = datetime.now(timezone.utc)
            secs = (60 - now.minute) * 60 - now.second
            if secs < 60:
                secs += 3600
            next_check = now.hour + 1
            print(f"\n  Next check: ~{next_check:02d}:00 UTC "
                  f"({secs//60} min)")
            time.sleep(secs)
        except KeyboardInterrupt:
            raise
        except Exception as e:
            print(f"  ⚠️  Cycle error: {e}")
            print(f"     Retrying in 60 seconds...")
            time.sleep(60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n  Bot stopped. Final performance:")
        from trading.paper_store import get_performance_summary
        perf = get_performance_summary(ACCOUNT_BALANCE)
        print(f"  Trades: {perf['total_trades']}  "
              f"W:{perf['wins']} L:{perf['losses']}")
        print(f"  Win rate: {perf['win_rate']}%")
        print(f"  Total pips: {perf['total_pips']:+.1f}")
        print(f"  Profit factor: {perf['profit_factor']}")
