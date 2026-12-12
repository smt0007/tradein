import sys
sys.path.insert(0, r"C:\PTM")
import sqlite3
import os
from datetime import datetime, timezone

DB_PATH = r"C:\PTM\database\forex.db"


def init_tables():
    try:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS paper_trades (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol       TEXT NOT NULL,
                signal       TEXT NOT NULL,
                entry_price  REAL NOT NULL,
                stop_loss    REAL NOT NULL,
                take_profit  REAL NOT NULL,
                lot_size     REAL NOT NULL,
                risk_usd     REAL NOT NULL,
                opened_at    TEXT NOT NULL,
                closed_at    TEXT,
                close_price  REAL,
                profit_usd   REAL,
                profit_pips  REAL,
                outcome      TEXT,
                status       TEXT DEFAULT 'open'
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS paper_stats (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                recorded_at  TEXT NOT NULL,
                balance      REAL NOT NULL,
                total_trades INTEGER NOT NULL,
                wins         INTEGER NOT NULL,
                losses       INTEGER NOT NULL,
                total_pips   REAL NOT NULL,
                profit_factor REAL NOT NULL
            )
        """)
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[paper_store] init_tables error: {e}")


def save_trade(symbol, signal, entry_price,
               stop_loss, take_profit,
               lot_size, risk_usd):
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        opened_at = datetime.now(timezone.utc).isoformat()
        cur.execute("""
            INSERT INTO paper_trades
                (symbol, signal, entry_price, stop_loss, take_profit,
                 lot_size, risk_usd, opened_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open')
        """, (symbol, signal, entry_price, stop_loss, take_profit,
              lot_size, risk_usd, opened_at))
        new_id = cur.lastrowid
        conn.commit()
        conn.close()
        return new_id
    except Exception as e:
        print(f"[paper_store] save_trade error: {e}")
        return None


def close_trade(trade_id, close_price,
                profit_usd, profit_pips, outcome):
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        closed_at = datetime.now(timezone.utc).isoformat()
        cur.execute("""
            UPDATE paper_trades SET
                status='closed',
                closed_at=?,
                close_price=?,
                profit_usd=?,
                profit_pips=?,
                outcome=?
            WHERE id=?
        """, (closed_at, close_price, profit_usd,
              profit_pips, outcome, trade_id))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[paper_store] close_trade error: {e}")


def get_open_trade():
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM paper_trades WHERE status='open' LIMIT 1"
        )
        row = cur.fetchone()
        conn.close()
        if row is None:
            return None
        return dict(row)
    except Exception as e:
        print(f"[paper_store] get_open_trade error: {e}")
        return None


def get_all_closed_trades():
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM paper_trades "
            "WHERE status='closed' ORDER BY closed_at ASC"
        )
        rows = cur.fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception as e:
        print(f"[paper_store] get_all_closed_trades error: {e}")
        return []


def get_daily_pnl():
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("""
            SELECT COALESCE(SUM(profit_usd), 0.0) FROM paper_trades
            WHERE status='closed'
            AND date(closed_at) = date('now')
        """)
        row = cur.fetchone()
        conn.close()
        return float(row[0]) if row else 0.0
    except Exception as e:
        print(f"[paper_store] get_daily_pnl error: {e}")
        return 0.0


def get_performance_summary(current_balance):
    try:
        trades = get_all_closed_trades()
        total_trades = len(trades)
        wins = [t for t in trades if t['outcome'] == 'WIN']
        losses = [t for t in trades if t['outcome'] == 'LOSS']
        win_rate = (len(wins) / total_trades * 100) if total_trades > 0 else 0
        total_pips = sum(t['profit_pips'] for t in trades) if trades else 0
        gross_win = sum(t['profit_usd'] for t in wins) if wins else 0
        gross_loss = abs(sum(t['profit_usd'] for t in losses)) if losses else 0.001
        profit_factor = round(gross_win / gross_loss, 2)
        return {
            "balance": current_balance,
            "total_trades": total_trades,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": round(win_rate, 1),
            "total_pips": round(total_pips, 1),
            "profit_factor": profit_factor
        }
    except Exception as e:
        print(f"[paper_store] get_performance_summary error: {e}")
        return {
            "balance": current_balance,
            "total_trades": 0,
            "wins": 0,
            "losses": 0,
            "win_rate": 0.0,
            "total_pips": 0.0,
            "profit_factor": 0.0
        }
