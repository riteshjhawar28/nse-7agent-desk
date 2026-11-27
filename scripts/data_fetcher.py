import pandas as pd
import yfinance as yf

def fetch_ohlcv(symbol: str, interval: str = "15m", days: int = 5):
    try:
        yf_sym = "NIFTYBEES.NS" if symbol == "NIFTY" else f"{symbol}.NS"
        df = yf.download(yf_sym, period=f"{days}d", interval=interval, progress=False, auto_adjust=False)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.rename(columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
        df.index.name = "timestamp"
        return df[["open", "high", "low", "close", "volume"]].dropna()
    except Exception:
        return None
