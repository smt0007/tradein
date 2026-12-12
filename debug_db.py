import sqlite3
import os
 
DB_PATH = r"C:\PTM\database\forex.db"
 
print(f"DB exists: {os.path.exists(DB_PATH)}")
print(f"DB size:   {os.path.getsize(DB_PATH)} bytes")
 
conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()
 
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
print(f"Tables: {cursor.fetchall()}")
 
print("\nSchema:")
cursor.execute("PRAGMA table_info(candle)")
for col in cursor.fetchall():
    print(f"  {col}")
 
cursor.execute("SELECT COUNT(*) FROM candle")
print(f"\nRow count: {cursor.fetchone()[0]}")
 
cursor.execute("INSERT OR IGNORE INTO candle (symbol,timeframe,timestamp,open,high,low,close,volume) VALUES ('TEST','H1','2024-01-01',1.1,1.2,1.0,1.15,0)")
conn.commit()
print(f"Test insert rowcount: {cursor.rowcount}")
 
cursor.execute("SELECT COUNT(*) FROM candle")
print(f"Row count after insert: {cursor.fetchone()[0]}")
 
conn.close()
 