import sqlite3
import os
import yfinance as yf
 
# ── Config ────────────────────────────────────────────────────────────
DB_PATH = r"C:\PTM\database\forex.db"
 
SYMBOLS = {
    "EURUSD=X": "EURUSD",
    "GBPUSD=X": "GBPUSD",
    "USDJPY=X": "USDJPY",
    "USDCHF=X": "USDCHF",
    "AUDUSD=X": "AUDUSD",
    "NZDUSD=X": "NZDUSD",
}
 
TIMEFRAMES = {
    "M15": {"interval": "15m", "period": "60d"},
    "H1":  {"interval": "1h",  "period": "730d"},
    "D1":  {"interval": "1d",  "period": "5y"},
}
 
 
# ── Database setup ────────────────────────────────────────────────────
def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS candles (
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
    """)
    conn.commit()
    print(f"✅ Database ready: {DB_PATH}")
    return conn
 
 
# ── Fetch from Yahoo Finance ──────────────────────────────────────────
def fetch_candles(ticker_symbol, interval, period):
    df = yf.download(
        ticker_symbol,
        interval=interval,
        period=period,
        progress=False,
        auto_adjust=True,
    )
    if df.empty:
        return df
 
    # Flatten multi-level columns yfinance sometimes returns
    if isinstance(df.columns, type(df.columns)) and hasattr(df.columns, 'get_level_values'):
        try:
            df.columns = df.columns.get_level_values(0)
        except Exception:
            pass
 
    df.columns = [str(c).lower() for c in df.columns]
    df = df.dropna(subset=["open", "high", "low", "close"])
    return df
 
 
# ── Save to SQLite ────────────────────────────────────────────────────
def save_candles(conn, df, symbol_name, tf_label):
    rows = []
    for ts, row in df.iterrows():
        # Convert timezone-aware timestamp to naive UTC string
        if hasattr(ts, "tzinfo") and ts.tzinfo is not None:
            ts = ts.tz_convert("UTC").tz_localize(None)
        ts_str = ts.strftime("%Y-%m-%d %H:%M:%S")
        rows.append((
            symbol_name,
            tf_label,
            ts_str,
            float(row["open"]),
            float(row["high"]),
            float(row["low"]),
            float(row["close"]),
            float(row["volume"]) if "volume" in row else 0.0,
        ))
 
    cursor = conn.cursor()
    cursor.executemany(
        """INSERT OR IGNORE INTO candles
           (symbol, timeframe, timestamp, open, high, low, close, volume)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    return cursor.rowcount
 
 
# ── Main ──────────────────────────────────────────────────────────────
def main():
    print("=" * 65)
    print("  🚀  Forex Intelligence Platform — Sprint 1")
    print("=" * 65)
 
    print("\n📦 Initialising database ...")
    conn = init_db()
 
    print("\n" + "-" * 65)
    print("  📊 Starting data ingestion")
    print("-" * 65 + "\n")
 
    total_jobs = len(SYMBOLS) * len(TIMEFRAMES)
    counter = 0
    summary = []
 
    for ticker, name in SYMBOLS.items():
        for tf_label, tf_cfg in TIMEFRAMES.items():
            counter += 1
            interval = tf_cfg["interval"]
            period   = tf_cfg["period"]
 
            print(f"[{counter}/{total_jobs}] 🔄  {name}  |  {tf_label} ({interval})  |  {period}")
            print(f"  📥 Fetching ...")
 
            df = fetch_candles(ticker, interval, period)
 
            if df.empty:
                print(f"  ⚠️  No data returned — skipping\n")
                summary.append((name, tf_label, 0))
                continue
 
            print(f"  ✔️  {len(df):,} bars fetched")
            saved = save_candles(conn, df, name, tf_label)
            print(f"  💾 Saved {saved:,} new candles\n")
            summary.append((name, tf_label, saved))
 
    conn.close()
 
    # ── Summary table ─────────────────────────────────────────────────
    print("=" * 65)
    print("  📋  Sprint 1 — Summary")
    print("=" * 65)
    print(f"\n{'Pair':<10} {'Timeframe':<12} {'Candles':>10}")
    print("-" * 36)
    grand_total = 0
    for name, tf, saved in summary:
        print(f"{name:<10} {tf:<12} {saved:>10,}")
        grand_total += saved
    print("-" * 36)
    print(f"{'TOTAL':<22} {grand_total:>10,}")
    print(f"\n✅ Done!")
    print(f"🗄️  Database: {DB_PATH}\n")
 
 
 
if __name__ == "__main__":
    main()