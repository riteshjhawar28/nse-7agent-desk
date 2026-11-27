import json, logging
import pandas as pd
import yfinance as yf

logging.getLogger("yfinance").setLevel(logging.CRITICAL)

def run_scan() -> list[dict]:
    with open("state/watchlist.json", encoding="utf-8") as f:
        symbols = json.load(f)

    tickers = [f"{s}.NS" for s in symbols]
    df_all = yf.download(tickers, period="2d", interval="15m", group_by="ticker", progress=False, threads=True)
    if df_all is None or df_all.empty:
        return []

    avail = set(df_all.columns.get_level_values(0)) if isinstance(df_all.columns, pd.MultiIndex) else set()
    candidates = []

    for sym in symbols:
        tkr = f"{sym}.NS"
        if tkr not in avail:
            continue
        df = df_all[tkr].dropna(subset=["Close", "Volume"])
        if len(df) < 10:
            continue

        dt_idx = pd.to_datetime(df.index)
        if dt_idx.tz is not None:
            dt_idx = dt_idx.tz_convert("Asia/Kolkata")
        df = df.copy()
        df["ist_date"] = dt_idx.date
        df["time_str"] = dt_idx.strftime("%H:%M")

        last_day = df["ist_date"].iloc[-1]
        day_df = df[df["ist_date"] == last_day]
        or_bars = day_df[day_df["time_str"].isin(["09:15", "09:30"])]
        if len(or_bars) < 2:
            continue

        or_high = float(or_bars["High"].max())
        or_low = float(or_bars["Low"].min())
        ltp = float(day_df["Close"].iloc[-1])
        tp = (day_df["High"] + day_df["Low"] + day_df["Close"]) / 3.0
        vwap = float((tp * day_df["Volume"]).sum() / max(float(day_df["Volume"].sum()), 1.0))

        if ltp > or_high and ltp > vwap:
            candidates.append({"symbol": sym, "ltp": round(ltp, 2), "vwap": round(vwap, 2), "bias": "BULLISH"})
        elif ltp < or_low and ltp < vwap:
            candidates.append({"symbol": sym, "ltp": round(ltp, 2), "vwap": round(vwap, 2), "bias": "BEARISH"})

    with open("state/candidates.json", "w", encoding="utf-8") as f:
        json.dump(candidates, f, indent=2)
    return candidates

if __name__ == "__main__":
    res = run_scan()
    print(f"Scanned all F&O stocks in seconds -> Found {len(res)} 30m-ORB candidates:")
    print(json.dumps(res[:15], indent=2))