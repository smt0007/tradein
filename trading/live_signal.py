import sys
sys.path.insert(0, r"C:\PTM")

from datetime import datetime, timezone

import pandas as pd
import numpy as np
import yfinance as yf


def fetch_candles(ticker, interval, period):
    try:
        df = yf.download(
            ticker,
            interval=interval,
            period=period,
            progress=False,
            auto_adjust=True
        )
        if df.empty:
            return df
        # Flatten multi-level columns if present
        if hasattr(df.columns, 'levels'):
            df.columns = [str(c[0]).lower() for c in df.columns]
        else:
            df.columns = [str(c).lower() for c in df.columns]
        # Drop rows with NaN in OHLC
        df = df.dropna(subset=['open', 'high', 'low', 'close'])
        return df
    except Exception as e:
        print(f"[live_signal] fetch_candles error: {e}")
        return pd.DataFrame()


def add_indicators(df):
    if df.empty or len(df) < 30:
        return df

    try:
        # EMA
        df['ema20']  = df['close'].ewm(span=20,  adjust=False).mean()
        df['ema50']  = df['close'].ewm(span=50,  adjust=False).mean()
        df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()

        # RSI
        delta    = df['close'].diff()
        gain     = delta.clip(lower=0)
        loss     = -delta.clip(upper=0)
        avg_gain = gain.ewm(alpha=1/14, adjust=False).mean()
        avg_loss = loss.ewm(alpha=1/14, adjust=False).mean()
        rs       = avg_gain / avg_loss.replace(0, 0.001)
        df['rsi'] = 100 - (100 / (1 + rs))

        # MACD histogram
        ema12 = df['close'].ewm(span=12, adjust=False).mean()
        ema26 = df['close'].ewm(span=26, adjust=False).mean()
        macd  = ema12 - ema26
        sig   = macd.ewm(span=9, adjust=False).mean()
        df['macd_hist'] = macd - sig

        # ATR
        hl  = df['high'] - df['low']
        hc  = (df['high'] - df['close'].shift()).abs()
        lc  = (df['low']  - df['close'].shift()).abs()
        tr  = pd.concat([hl, hc, lc], axis=1).max(axis=1)
        df['atr'] = tr.ewm(span=14, adjust=False).mean()

        # ADX
        up   = df['high'].diff()
        dn   = -df['low'].diff()
        pdm  = up.where((up > dn) & (up > 0), 0.0)
        ndm  = dn.where((dn > up) & (dn > 0), 0.0)
        atr14 = df['atr'].replace(0, 0.0001)
        pdi  = 100 * (pdm.ewm(span=14, adjust=False).mean() / atr14)
        ndi  = 100 * (ndm.ewm(span=14, adjust=False).mean() / atr14)
        denom = (pdi + ndi).replace(0, 0.0001)
        dx   = 100 * (pdi - ndi).abs() / denom
        df['adx'] = dx.ewm(span=14, adjust=False).mean()

        # Drop NaN rows on key columns
        df = df.dropna(subset=['ema20', 'ema50', 'ema200',
                               'rsi', 'macd_hist', 'atr', 'adx'])
        return df
    except Exception as e:
        print(f"[live_signal] add_indicators error: {e}")
        return df


def get_d1_bias(d1_df):
    try:
        last = d1_df.iloc[-1]
        if last['ema20'] > last['ema50'] > last['ema200']:
            return "BULL"
        if last['ema20'] < last['ema50'] < last['ema200']:
            return "BEAR"
        return "NEUTRAL"
    except Exception as e:
        print(f"[live_signal] get_d1_bias error: {e}")
        return "NEUTRAL"


def generate_signal(row):
    try:
        adx    = row['adx']
        ema20  = row['ema20']
        ema50  = row['ema50']
        ema200 = row['ema200']
        close  = row['close']
        rsi    = row['rsi']
        macd_h = row['macd_hist']

        if adx < 25:
            return "WAIT"
        if rsi > 75 or rsi < 25:
            return "WAIT"

        bull_ema = (ema20 > ema50) and (ema50 > ema200)
        bear_ema = (ema20 < ema50) and (ema50 < ema200)

        if bull_ema and close > ema200 and rsi > 62 and macd_h > 0:
            return "BUY"
        if bear_ema and close < ema200 and rsi < 38 and macd_h < 0:
            return "SELL"
        return "WAIT"
    except Exception as e:
        print(f"[live_signal] generate_signal error: {e}")
        return "WAIT"


def get_live_signal():
    print("Fetching GBPUSD live data...")
    try:
        # Fetch H1
        h1 = fetch_candles("GBPUSD=X", "1h", "60d")
        if h1.empty:
            print("  ERROR: no H1 data returned from yfinance")
            return ("WAIT", None, None)
        h1 = add_indicators(h1)
        if h1.empty or len(h1) < 10:
            print("  ERROR: insufficient H1 data after indicators")
            return ("WAIT", None, None)

        # Session filter (7-21 UTC) — use current UTC wall clock time
        from datetime import datetime, timezone
        now_utc = datetime.now(timezone.utc)
        hour    = now_utc.hour
        weekday = now_utc.weekday()

        # Weekend check: 5=Saturday, 6=Sunday
        if weekday >= 5:
            print(f"  Weekend — market closed (day={weekday}) — WAIT")
            return ("WAIT", None, None)

        # Session filter: London + NY only (07:00-21:00 UTC)
        if hour < 7 or hour >= 21:
            print(f"  Outside session (hour={hour} UTC) — WAIT")
            return ("WAIT", None, None)

        # Fetch D1 for bias
        d1 = fetch_candles("GBPUSD=X", "1d", "730d")
        if d1.empty:
            bias = "NEUTRAL"
        else:
            d1 = add_indicators(d1)
            bias = get_d1_bias(d1) if not d1.empty else "NEUTRAL"

        # Generate and filter signal
        last = h1.iloc[-1]
        signal = generate_signal(last)
        if signal == "BUY" and bias != "BULL":
            signal = "WAIT"
        if signal == "SELL" and bias != "BEAR":
            signal = "WAIT"
        if bias == "NEUTRAL":
            signal = "WAIT"

        # Print status
        print(f"  Close  : {last['close']:.5f}")
        print(f"  RSI    : {last['rsi']:.1f}")
        print(f"  ADX    : {last['adx']:.1f}")
        print(f"  D1 bias: {bias}")
        print(f"  Signal : {signal}")

        return (signal, last, h1)
    except Exception as e:
        print(f"[live_signal] get_live_signal error: {e}")
        return ("WAIT", None, None)
