# =============================================================================
# live/state.py
# Durable runtime state for the demo trader (separate from market data).
#
# Tables
# ------
#   signals  every evaluated setup (acted / skipped)
#   trades   broker orders mirrored locally
#   equity   balance/NAV snapshots
#   kv       small key/value store (day-start equity, last bar, ...)
# =============================================================================

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import RUNTIME_PATH


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: str | Path = RUNTIME_PATH) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def session(db_path: str | Path = RUNTIME_PATH):
    """Commit on success, roll back on error, always close the connection."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_state(db_path: str | Path = RUNTIME_PATH) -> None:
    with session(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS signals (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at  TEXT NOT NULL,
                symbol      TEXT NOT NULL,
                timeframe   TEXT NOT NULL,
                bar_time    TEXT NOT NULL,
                signal      TEXT NOT NULL,
                score       REAL,
                entry       REAL,
                stop_loss   REAL,
                take_profit REAL,
                risk_pips   REAL,
                rr          REAL,
                reasons     TEXT,
                acted       INTEGER DEFAULT 0,
                UNIQUE(symbol, timeframe, bar_time)
            );

            CREATE TABLE IF NOT EXISTS trades (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                broker      TEXT NOT NULL,
                trade_id    TEXT,
                order_id    TEXT,
                symbol      TEXT NOT NULL,
                signal      TEXT NOT NULL,
                units       REAL NOT NULL,
                entry       REAL NOT NULL,
                stop_loss   REAL,
                take_profit REAL,
                opened_at   TEXT NOT NULL,
                closed_at   TEXT,
                exit_price  REAL,
                pnl_usd     REAL,
                outcome     TEXT,
                client_tag  TEXT,
                status      TEXT DEFAULT 'open'
            );

            CREATE TABLE IF NOT EXISTS equity (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                ts        TEXT NOT NULL,
                balance   REAL NOT NULL,
                nav       REAL,
                open_trades INTEGER
            );

            CREATE TABLE IF NOT EXISTS kv (
                key   TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )
        conn.commit()


# ---------------------------------------------------------------------------
# Signal log
# ---------------------------------------------------------------------------

def record_signal(
    symbol: str,
    timeframe: str,
    bar_time,
    plan,
    acted: bool = False,
    db_path: str | Path = RUNTIME_PATH,
) -> int | None:
    reasons = json.dumps(list(plan.reasons))
    with session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO signals
                (created_at, symbol, timeframe, bar_time, signal, score,
                 entry, stop_loss, take_profit, risk_pips, rr, reasons, acted)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _now(), symbol, timeframe, str(bar_time), plan.signal,
                plan.score, plan.entry, plan.stop_loss, plan.take_profit,
                plan.risk_pips, plan.rr, reasons, int(acted),
            ),
        )
        conn.commit()
        return cur.lastrowid


def mark_signal_acted(bar_time, symbol: str, db_path: str | Path = RUNTIME_PATH) -> None:
    with session(db_path) as conn:
        conn.execute(
            "UPDATE signals SET acted=1 WHERE symbol=? AND bar_time=?",
            (symbol, str(bar_time)),
        )
        conn.commit()


# ---------------------------------------------------------------------------
# Trades
# ---------------------------------------------------------------------------

def record_trade_open(
    broker: str,
    trade_id: str | None,
    order_id: str | None,
    symbol: str,
    signal: str,
    units: float,
    entry: float,
    stop_loss: float | None,
    take_profit: float | None,
    client_tag: str | None = None,
    opened_at: str | None = None,
    db_path: str | Path = RUNTIME_PATH,
) -> int:
    with session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO trades
                (broker, trade_id, order_id, symbol, signal, units, entry,
                 stop_loss, take_profit, opened_at, client_tag, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open')
            """,
            (
                broker, str(trade_id) if trade_id else None, order_id, symbol,
                signal, float(units), float(entry), stop_loss, take_profit,
                opened_at or _now(), client_tag,
            ),
        )
        conn.commit()
        return cur.lastrowid


def record_trade_close(
    trade_id: str,
    exit_price: float,
    pnl_usd: float,
    outcome: str,
    closed_at: str | None = None,
    db_path: str | Path = RUNTIME_PATH,
) -> None:
    with session(db_path) as conn:
        conn.execute(
            """
            UPDATE trades
            SET status='closed', closed_at=?, exit_price=?, pnl_usd=?, outcome=?
            WHERE trade_id=? AND status='open'
            """,
            (closed_at or _now(), exit_price, pnl_usd, outcome, str(trade_id)),
        )
        conn.commit()


def update_trade_stop(
    trade_id: str,
    stop_loss: float,
    db_path: str | Path = RUNTIME_PATH,
) -> None:
    with session(db_path) as conn:
        conn.execute(
            "UPDATE trades SET stop_loss=? WHERE trade_id=? AND status='open'",
            (float(stop_loss), str(trade_id)),
        )
        conn.commit()


def get_open_trade(db_path: str | Path = RUNTIME_PATH) -> dict[str, Any] | None:
    with session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM trades WHERE status='open' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def get_trade(trade_id: str, db_path: str | Path = RUNTIME_PATH) -> dict[str, Any] | None:
    with session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM trades WHERE trade_id=?", (str(trade_id),)
        ).fetchone()
    return dict(row) if row else None


def get_closed_trades(db_path: str | Path = RUNTIME_PATH) -> list[dict[str, Any]]:
    with session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM trades WHERE status='closed' ORDER BY closed_at"
        ).fetchall()
    return [dict(r) for r in rows]


def trades_opened_today(
    day: str | None = None, db_path: str | Path = RUNTIME_PATH
) -> int:
    day = day or datetime.now(timezone.utc).date().isoformat()
    with session(db_path) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM trades WHERE date(opened_at)=?",
            (day,),
        ).fetchone()
    return int(row["n"]) if row else 0


def daily_realized_pnl(
    day: str | None = None, db_path: str | Path = RUNTIME_PATH
) -> float:
    day = day or datetime.now(timezone.utc).date().isoformat()
    with session(db_path) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(pnl_usd), 0.0) AS pnl "
            "FROM trades WHERE status='closed' AND date(closed_at)=?",
            (day,),
        ).fetchone()
    return float(row["pnl"]) if row else 0.0


# ---------------------------------------------------------------------------
# Equity / key-value
# ---------------------------------------------------------------------------

def record_equity(
    balance: float,
    nav: float | None = None,
    open_trades: int | None = None,
    db_path: str | Path = RUNTIME_PATH,
) -> None:
    with session(db_path) as conn:
        conn.execute(
            "INSERT INTO equity (ts, balance, nav, open_trades) VALUES (?, ?, ?, ?)",
            (_now(), float(balance), nav, open_trades),
        )
        conn.commit()


def get_kv(key: str, db_path: str | Path = RUNTIME_PATH) -> str | None:
    with session(db_path) as conn:
        row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_kv(key: str, value: Any, db_path: str | Path = RUNTIME_PATH) -> None:
    with session(db_path) as conn:
        conn.execute(
            "INSERT INTO kv (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )
        conn.commit()


def performance_summary(
    initial_equity: float, db_path: str | Path = RUNTIME_PATH
) -> dict[str, Any]:
    trades = get_closed_trades(db_path)
    total = len(trades)
    wins = [t for t in trades if (t.get("pnl_usd") or 0) > 0]
    losses = [t for t in trades if (t.get("pnl_usd") or 0) <= 0]
    gross_win = sum(t["pnl_usd"] for t in wins)
    gross_loss = abs(sum(t["pnl_usd"] for t in losses))
    pf = gross_win / gross_loss if gross_loss > 0 else (999.0 if gross_win > 0 else 0.0)
    equity = initial_equity + sum((t.get("pnl_usd") or 0) for t in trades)
    return {
        "trades": total,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(len(wins) / total * 100, 1) if total else 0.0,
        "profit_factor": round(pf, 2),
        "realized_pnl": round(equity - initial_equity, 2),
        "equity": round(equity, 2),
    }


__all__ = [
    "connect",
    "init_state",
    "record_signal",
    "mark_signal_acted",
    "record_trade_open",
    "record_trade_close",
    "update_trade_stop",
    "get_open_trade",
    "get_trade",
    "get_closed_trades",
    "trades_opened_today",
    "daily_realized_pnl",
    "record_equity",
    "get_kv",
    "set_kv",
    "performance_summary",
]
