import yfinance as yf

print("Testing Yahoo Finance connection...")

# Fetch EURUSD hourly data
ticker = yf.Ticker("EURUSD=X")
df = ticker.history(period="5d", interval="1h")

if not df.empty:
    print("✅ Connected! Data is flowing.")
    print(f"   Pair:   EUR/USD")
    print(f"   Rows:   {len(df)} candles")
    print(f"   From:   {df.index[0]}")
    print(f"   To:     {df.index[-1]}")
    print(f"\nLast 3 candles:")
    print(df[['Open','High','Low','Close','Volume']].tail(3))
else:
    print("❌ No data returned. Check internet connection.")