# =============================================================================
# core/data.py
# One candle repository for the whole platform.
#
# Design rules
# ------------
# * Timestamps are stored in SQLite as canonical UTC strings:
#       "YYYY-MM-DD HH:MM:SS"
#   This prevents the duplicate-row bug caused by writing both
#   "2026-08-07 21:00:00" and "2026-08-07 21:00:00.000000".
# * There is exactly one UNIQUE(symbol, timeframe, timestamp) index.
# * Reads always return a sorted, de-duplicated DataFrame indexed by a
#   timezone-naive UTC DatetimeIndex.
# =============================================================================

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

from config.settings import DATABASE_PATH


CANONICAL_TS_FORMAT = "%Y-%m-%d %H:%M:%S"
PRICE_COLUMNS = ("open", "high", "low", "close")
OHLCV_COLUMNS = ("open", "high", "low", "close", "volume")


# ---------------------------------------------------------------------------
# Connection / schema
# ---------------------------------------------------------------------------

def connect(db_path: str | Path = DATABASE_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with sane defaults."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


@contextmanager
def session(db_path: str | Path = DATABASE_PATH):
    """Commit on success, roll back on error, always close the connection.

    ``with connect(...)`` only commits; it never closes, which leaks file
    handles in a long-running loop.  Use this instead.
    """
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _create_candles_table(conn: sqlite3.Connection, name: str = "candles") -> None:
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {name} (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol    TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            open      REAL NOT NULL,
            high      REAL NOT NULL,
            low       REAL NOT NULL,
            close     REAL NOT NULL,
            volume    REAL DEFAULT 0,
            UNIQUE(symbol, timeframe, timestamp)
        )
        """
    )
    conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{name}_lookup "
        f"ON {name}(symbol, timeframe, timestamp)"
    )


def init_db(db_path: str | Path = DATABASE_PATH) -> None:
    """Create the candles table and indexes if they do not exist."""
    with session(db_path) as conn:
        _create_candles_table(conn)
        conn.commit()


# ---------------------------------------------------------------------------
# Timestamp helpers
# ---------------------------------------------------------------------------

def normalize_timestamp(value) -> datetime:
    """Return a timezone-naive UTC datetime floored to the second."""
    if isinstance(value, datetime):
        ts = value
        if ts.tzinfo is not None:
            ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
        return ts.replace(microsecond=0)

    if isinstance(value, pd.Timestamp):
        ts = value.to_pydatetime()
        if ts.tzinfo is not None:
            ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
        return ts.replace(microsecond=0)

    # Strings may be "YYYY-MM-DD HH:MM:SS" or ISO with microseconds / offset.
    ts = pd.to_datetime(value, utc=True, format="mixed").to_pydatetime()
    ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
    return ts.replace(microsecond=0)


def timestamp_string(value) -> str:
    return normalize_timestamp(value).strftime(CANONICAL_TS_FORMAT)


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def save_candles(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    db_path: str | Path = DATABASE_PATH,
) -> int:
    """
    Persist OHLCV rows. Duplicate bars are ignored.

    Accepts either a DatetimeIndex or a ``timestamp`` column.  Returns the
    number of rows actually inserted.
    """
    if df is None or len(df) == 0:
        return 0

    frame = df.copy()
    if "timestamp" in frame.columns:
        timestamps = frame["timestamp"]
        frame = frame.drop(columns=["timestamp"])
    else:
        timestamps = pd.Series(frame.index, index=frame.index)

    frame.columns = [str(c).lower() for c in frame.columns]
    missing = [c for c in PRICE_COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError(f"save_candles: missing columns {missing}")

    rows = []
    for idx, (ts, row) in enumerate(zip(timestamps, frame.itertuples(index=False))):
        record = dict(zip(frame.columns, row))
        rows.append(
            (
                symbol,
                timeframe,
                timestamp_string(ts),
                float(record["open"]),
                float(record["high"]),
                float(record["low"]),
                float(record["close"]),
                float(record.get("volume", 0.0) or 0.0),
            )
        )

    if not rows:
        return 0

    init_db(db_path)
    inserted = 0
    with session(db_path) as conn:
        before = conn.total_changes
        conn.executemany(
            """
            INSERT OR IGNORE INTO candles
                (symbol, timeframe, timestamp, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
        inserted = conn.total_changes - before
    return inserted


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

def load_candles(
    symbol: str,
    timeframe: str,
    limit: int | None = None,
    end: str | datetime | None = None,
    db_path: str | Path = DATABASE_PATH,
) -> pd.DataFrame:
    """Load candles in ascending time order, de-duplicated."""
    where = ["symbol = ?", "timeframe = ?"]
    params: list = [symbol, timeframe]

    if end is not None:
        where.append("timestamp <= ?")
        params.append(timestamp_string(end))

    sql = (
        "SELECT timestamp, open, high, low, close, volume FROM candles "
        f"WHERE {' AND '.join(where)} ORDER BY timestamp DESC"
    )
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))

    with session(db_path) as conn:
        frame = pd.read_sql_query(sql, conn, params=params)

    if frame.empty:
        return frame

    frame["timestamp"] = pd.to_datetime(
        frame["timestamp"], utc=True, format="mixed"
    ).dt.tz_localize(None)
    frame = (
        frame.drop_duplicates(subset="timestamp", keep="last")
        .sort_values("timestamp")
        .set_index("timestamp")
    )

    for col in OHLCV_COLUMNS:
        if col in frame.columns:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")

    frame = frame.dropna(subset=list(PRICE_COLUMNS))
    if limit is not None:
        frame = frame.tail(int(limit))
    return frame


def last_timestamp(
    symbol: str, timeframe: str, db_path: str | Path = DATABASE_PATH
) -> datetime | None:
    with session(db_path) as conn:
        row = conn.execute(
            "SELECT MAX(timestamp) AS ts FROM candles WHERE symbol=? AND timeframe=?",
            (symbol, timeframe),
        ).fetchone()
    if not row or not row["ts"]:
        return None
    return normalize_timestamp(row["ts"])


# ---------------------------------------------------------------------------
# Quality / repair
# ---------------------------------------------------------------------------

def data_quality_report(db_path: str | Path = DATABASE_PATH) -> pd.DataFrame:
    """Per (symbol, timeframe) row counts, unique bars and date range."""
    init_db(db_path)
    with session(db_path) as conn:
        raw = pd.read_sql_query(
            "SELECT symbol, timeframe, timestamp FROM candles", conn
        )
        counts = pd.read_sql_query(
            """
            SELECT symbol, timeframe, COUNT(*) AS raw_rows
            FROM candles GROUP BY symbol, timeframe
            """,
            conn,
        )

    if raw.empty:
        return counts

    parsed = pd.to_datetime(raw["timestamp"], utc=True, format="mixed")
    raw = raw.assign(ts=parsed.dt.tz_localize(None).dt.floor("s"))
    unique = (
        raw.groupby(["symbol", "timeframe"])["ts"]
        .agg(["nunique", "min", "max"])
        .reset_index()
        .rename(columns={"nunique": "unique_bars", "min": "first", "max": "last"})
    )
    report = counts.merge(unique, on=["symbol", "timeframe"], how="left")
    report["duplicates"] = report["raw_rows"] - report["unique_bars"]
    return report.sort_values(["symbol", "timeframe"]).reset_index(drop=True)


def repair_db(db_path: str | Path = DATABASE_PATH) -> dict:
    """
    Rebuild the candles table with canonical timestamps and a UNIQUE index.

    Safe to run repeatedly.  Keeps the latest row when duplicates exist.
    """
    init_db(db_path)
    with session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT symbol, timeframe, timestamp, open, high, low, close, volume
            FROM candles ORDER BY id
            """
        ).fetchall()

        conn.execute("DROP TABLE IF EXISTS candles_repaired")
        _create_candles_table(conn, "candles_repaired")

        seen: set[tuple[str, str, str]] = set()
        batch = []
        for row in rows:
            key = (
                row["symbol"],
                row["timeframe"],
                timestamp_string(row["timestamp"]),
            )
            if key in seen:
                continue
            seen.add(key)
            batch.append(
                (
                    key[0],
                    key[1],
                    key[2],
                    row["open"],
                    row["high"],
                    row["low"],
                    row["close"],
                    row["volume"] if row["volume"] is not None else 0.0,
                )
            )
            if len(batch) >= 5000:
                conn.executemany(
                    "INSERT INTO candles_repaired "
                    "(symbol,timeframe,timestamp,open,high,low,close,volume) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    batch,
                )
                batch.clear()
        if batch:
            conn.executemany(
                "INSERT INTO candles_repaired "
                "(symbol,timeframe,timestamp,open,high,low,close,volume) "
                "VALUES (?,?,?,?,?,?,?,?)",
                batch,
            )

        conn.execute("DROP TABLE candles")
        conn.execute("ALTER TABLE candles_repaired RENAME TO candles")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_candles_lookup "
            "ON candles(symbol, timeframe, timestamp)"
        )
        conn.commit()
        conn.execute("VACUUM")

        after = conn.execute("SELECT COUNT(*) AS n FROM candles").fetchone()["n"]

    return {"before_rows": len(rows), "after_rows": after, "removed": len(rows) - after}


__all__ = [
    "CANONICAL_TS_FORMAT",
    "connect",
    "session",
    "init_db",
    "normalize_timestamp",
    "timestamp_string",
    "save_candles",
    "load_candles",
    "last_timestamp",
    "data_quality_report",
    "repair_db",
]
