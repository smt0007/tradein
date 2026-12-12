import sqlite3
import os

DB_PATH = r"C:\PTM\database\forex.db"

print("=== STEP 1: Check DB file ===")
print(f"DB exists: {os.path.exists(DB_PATH)}")
print(f"DB size:   {os.path.getsize(DB_PATH)} bytes")

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

print("\n=== STEP 2: Tables ===")
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
print(cursor.fetchall())

print("\n=== STEP 3: Row count ===")
try:
    cursor.execute("SELECT COUNT(*) FROM candle")
    print(f"Rows: {cursor.fetchone()[0]}")
except Exception as e:
    print(f"Error: {e}")

print("\n=== STEP 4: Schema ===")
cursor.execute("PRAGMA table_info(candle)")
for col in cursor.fetchall():
    print(col)

print("\n=== STEP 5: Raw INSERT ===")
try:
    cursor.execute("INSERT OR IGNORE INTO candle (symbol,timeframe,timestamp,open,high,low,close,volume) VALUES ('TEST','H1','2024-01-01',1.1,1.2,1.0,1.15,0)")
    conn.commit()
    print(f"rowcount: {cursor.rowcount}")
    cursor.execute("SELECT COUNT(*) FROM candle")
    print(f"Total rows now: {cursor.fetchone()[0]}")
except Exception as e:
    print(f"INSERT error: {e}")

conn.close()
