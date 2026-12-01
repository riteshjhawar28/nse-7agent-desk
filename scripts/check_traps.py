from data_fetcher import fetch_ohlcv
import json
from datetime import datetime, timedelta
import pandas as pd
try:
    from openchart import NSEData
except ImportError:
    NSEData = None

def fetch_15m(nse, symbol: str):
    if nse is None:
        try:
            nse = NSEData()
        except Exception:
            return None
    if nse is None:
        return None

    end = datetime.now()
    start = end - timedelta(days=5)
    try:
        return fetch_ohlcv(f"{symbol}-EQ".replace("-EQ", ""), interval="15m", days=5)
    except TypeError:
        try:
            return fetch_ohlcv(symbol.replace("-EQ", ""), interval="15m", days=5)
        except Exception:
            return None
    except Exception:
        return None

def analyze_trap(nse: NSEData, symbol: str) -> dict:
    df = fetch_15m(nse, symbol)
    if df is None or len(df) < 22:
        return {"symbol": symbol, "verdict": "INSUFFICIENT_DATA"}
    df = df.reset_index()
    df.columns = [c.lower() for c in df.columns]
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    df["vwap"] = (tp * df["volume"]).cumsum() / df["volume"].cumsum()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - df["close"].shift()).abs(), (df["low"] - df["close"].shift()).abs()], axis=1).max(axis=1)
    df["atr14"] = tr.ewm(alpha=1/14, adjust=False).mean()
    df["vol_ratio"] = df["volume"] / df["volume"].rolling(20).mean()

    last, prev = df.iloc[-1], df.iloc[-2]
    rng = max(float(last["high"] - last["low"]), 0.05)
    up_wick = round((last["high"] - max(last["open"], last["close"])) / rng * 100, 1)
    dn_wick = round((min(last["open"], last["close"]) - last["low"]) / rng * 100, 1)
    stretch = round(abs(last["close"] - last["vwap"]) / max(last["atr14"], 0.05), 2)

    traps = []
    if last["high"] > prev["high"] and last["close"] <= prev["high"] and up_wick >= 45:
        traps.append(f"BULL_TRAP_WICK ({up_wick}%)")
    if last["low"] < prev["low"] and last["close"] >= prev["low"] and dn_wick >= 45:
        traps.append(f"BEAR_TRAP_WICK ({dn_wick}%)")
    if last["vol_ratio"] < 1.3:
        traps.append(f"LOW_VOLUME ({round(float(last['vol_ratio']), 2)}x)")
    if stretch > 1.5:
        traps.append(f"OVEREXTENDED_VWAP ({stretch}x ATR)")
    return {"symbol": symbol, "verdict": "TRAP_DETECTED" if traps else "CLEAN_BREAKOUT", "traps_found": traps}

if __name__ == "__main__":
    nse = NSEData()
    with open("state/candidates.json", encoding="utf-8") as f:
        print(json.dumps([analyze_trap(nse, c["symbol"]) for c in json.load(f)], indent=2))
