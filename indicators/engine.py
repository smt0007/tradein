import sys
sys.path.insert(0, r"C:\PTM")

import sqlite3
import pandas as pd
import pandas_ta as ta

DB_PATH = r"C:\PTM\database\forex.db"


def load_candles(symbol, timeframe, limit=500):
    """
    Load the most recent N candles for a symbol/timeframe from SQLite.
    Fetches newest first (DESC), then reverses to chronological order (ASC).
    """
    conn = sqlite3.connect(DB_PATH)

    # Fetch newest rows first, then reverse — so we always get the most recent data
    query = """
        SELECT timestamp, open, high, low, close, volume
        FROM candles
        WHERE symbol = ? AND timeframe = ?
        ORDER BY timestamp DESC
        LIMIT ?
    """
    df = pd.read_sql_query(query, conn, params=(symbol, timeframe, limit * 2))
    conn.close()

    if df.empty:
        print(f"  ⚠️  No candles found for {symbol} {timeframe}")
        return df

    # Fix: use format='mixed' to handle timestamps with and without microseconds
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='mixed')
    df = df.sort_values('timestamp')           # reverse back to ASC
    df = df.drop_duplicates(subset='timestamp') # remove any duplicate timestamps
    df = df.tail(limit)                         # keep only the requested count
    df = df.set_index('timestamp')

    # Ensure numeric columns
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    df = df.dropna(subset=['open', 'high', 'low', 'close'])
    return df


def calculate_indicators(df):
    """
    Calculate technical indicators using pandas_ta.
    Adds: ema20, ema50, ema200, rsi, macd, macd_signal, macd_hist, atr, adx, di_pos, di_neg
    """
    if df.empty or len(df) < 30:
        print("  ⚠️  Not enough candles to calculate indicators (need at least 30)")
        return df

    # EMA
    df['ema20']  = df.ta.ema(length=20)
    df['ema50']  = df.ta.ema(length=50)
    df['ema200'] = df.ta.ema(length=200)

    # RSI
    df['rsi'] = df.ta.rsi(length=14)

    # MACD
    macd = df.ta.macd(fast=12, slow=26, signal=9)
    if macd is not None and not macd.empty:
        df['macd']        = macd.iloc[:, 0]   # MACD line
        df['macd_signal'] = macd.iloc[:, 1]   # Signal line
        df['macd_hist']   = macd.iloc[:, 2]   # Histogram

    # ATR
    df['atr'] = df.ta.atr(length=14)

    # ADX
    adx = df.ta.adx(length=14)
    if adx is not None and not adx.empty:
        df['adx']    = adx.iloc[:, 0]   # ADX
        df['di_pos'] = adx.iloc[:, 1]   # +DI
        df['di_neg'] = adx.iloc[:, 2]   # -DI

    return df


def get_analysis(symbol, timeframe, limit=500):
    """
    Main entry point: load candles + calculate all indicators.
    Returns enriched DataFrame with most recent candles.
    """
    df = load_candles(symbol, timeframe, limit)
    if df.empty:
        return df
    df = calculate_indicators(df)
    return df