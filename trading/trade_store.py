import sys
sys.path.insert(0, r"C:\PTM")

import sqlite3
import os
from datetime import datetime


DB_PATH = r"C:\PTM\database\forex.db"


def _now_utc():
    return datetime.utcnow().isoformat(timespec="seconds")


def _connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_trade_table():
    try:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS live_trades (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    contract_id  TEXT NOT NULL,
                    signal       TEXT NOT NULL,
                    opened_at    TEXT NOT NULL,
                    closed_at    TEXT,
                    buy_price    REAL,
                    profit_usd   REAL,
                    status       TEXT DEFAULT 'open'
                )
                """
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print(f"init_trade_table failed: {e}")


def save_trade(contract_id, signal, buy_price):
    try:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO live_trades
                    (contract_id, signal, opened_at, buy_price, status)
                VALUES (?, ?, ?, ?, 'open')
                """,
                (str(contract_id), signal, _now_utc(), float(buy_price)),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print(f"save_trade failed: {e}")


def close_trade(contract_id, profit_usd):
    try:
        conn = _connect()
        try:
            conn.execute(
                """
                UPDATE live_trades
                SET status='closed',
                    closed_at=?,
                    profit_usd=?
                WHERE contract_id=? AND status='open'
                """,
                (_now_utc(), float(profit_usd), str(contract_id)),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print(f"close_trade failed: {e}")


def get_open_trade():
    try:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT * FROM live_trades WHERE status='open' LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            return {key: row[key] for key in row.keys()}
        finally:
            conn.close()
    except Exception as e:
        print(f"get_open_trade failed: {e}")
        return None


def get_daily_pnl():
    try:
        conn = _connect()
        try:
            row = conn.execute(
                """
                SELECT SUM(profit_usd) AS total
                FROM live_trades
                WHERE status='closed'
                  AND date(closed_at) = date('now')
                """
            ).fetchone()
            if row is None or row["total"] is None:
                return 0.0
            return float(row["total"])
        finally:
            conn.close()
    except Exception as e:
        print(f"get_daily_pnl failed: {e}")
        return 0.0