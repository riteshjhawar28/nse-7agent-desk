import json, logging
import numpy as np
import pandas as pd
import yfinance as yf

logging.getLogger("yfinance").setLevel(logging.CRITICAL)
SYMBOL_MAP = {"TATAMOTORS": "TMPV"}

def detect_chart_patterns(df: pd.DataFrame) -> list[dict]:
    """Detects classical breakout/breakdown chart patterns on 15m swing pivots."""
    if len(df) < 35:
        return []
    sub = df.iloc[-40:].reset_index(drop=True)
    highs = sub["high"].values
    lows = sub["low"].values
    closes = sub["close"].values
    last_close = float(closes[-1])
    prev_close = float(closes[-2])

    # Local swing highs and lows (window=2)
    sh_idx = [i for i in range(2, len(sub) - 2) if highs[i] == max(highs[i-2:i+3])]
    sl_idx = [i for i in range(2, len(sub) - 2) if lows[i] == min(lows[i-2:i+3])]
    patterns = []

    # 1. Double Bottom (Bullish Breakout above neckline)
    if len(sl_idx) >= 2 and len(sh_idx) >= 1:
        b1, b2 = lows[sl_idx[-2]], lows[sl_idx[-1]]
        mid_peaks = [highs[k] for k in sh_idx if sl_idx[-2] < k < sl_idx[-1]]
        if mid_peaks and abs(b1 - b2) / max(b1, 1) <= 0.006:
            neckline = max(mid_peaks)
            if last_close > neckline and prev_close <= neckline:
                patterns.append({"name": "Double Bottom Breakout", "dir": "BUY", "level": round(float(neckline), 2)})

    # 2. Double Top (Bearish Breakdown below neckline)
    if len(sh_idx) >= 2 and len(sl_idx) >= 1:
        t1, t2 = highs[sh_idx[-2]], highs[sh_idx[-1]]
        mid_troughs = [lows[k] for k in sl_idx if sh_idx[-2] < k < sh_idx[-1]]
        if mid_troughs and abs(t1 - t2) / max(t1, 1) <= 0.006:
            neckline = min(mid_troughs)
            if last_close < neckline and prev_close >= neckline:
                patterns.append({"name": "Double Top Breakdown", "dir": "SELL", "level": round(float(neckline), 2)})

    # 3. Head & Shoulders / Inverse H&S
    if len(sh_idx) >= 3:
        ls, hd, rs = highs[sh_idx[-3]], highs[sh_idx[-2]], highs[sh_idx[-1]]
        if hd > ls and hd > rs and abs(ls - rs) / max(hd, 1) <= 0.012:
            neck = min(lows[sh_idx[-3]:sh_idx[-1]+1])
            if last_close < neck and prev_close >= neck:
                patterns.append({"name": "Head & Shoulders Breakdown", "dir": "SELL", "level": round(float(neck), 2)})
    if len(sl_idx) >= 3:
        ls, hd, rs = lows[sl_idx[-3]], lows[sl_idx[-2]], lows[sl_idx[-1]]
        if hd < ls and hd < rs and abs(ls - rs) / max(abs(hd), 1) <= 0.012:
            neck = max(highs[sl_idx[-3]:sl_idx[-1]+1])
            if last_close > neck and prev_close <= neck:
                patterns.append({"name": "Inverse H&S Breakout", "dir": "BUY", "level": round(float(neck), 2)})

    # 4. Ascending / Descending / Symmetrical Triangles (last 18 bars)
    if len(sh_idx) >= 2 and len(sl_idx) >= 2:
        h1, h2 = highs[sh_idx[-2]], highs[sh_idx[-1]]
        l1, l2 = lows[sl_idx[-2]], lows[sl_idx[-1]]
        flat_top = abs(h2 - h1) / max(h1, 1) <= 0.004
        flat_bot = abs(l2 - l1) / max(l1, 1) <= 0.004
        if flat_top and l2 > l1 and last_close > max(h1, h2) and prev_close <= max(h1, h2):
            patterns.append({"name": "Ascending Triangle Breakout", "dir": "BUY", "level": round(float(max(h1, h2)), 2)})
        elif flat_bot and h2 < h1 and last_close < min(l1, l2) and prev_close >= min(l1, l2):
            patterns.append({"name": "Descending Triangle Breakdown", "dir": "SELL", "level": round(float(min(l1, l2)), 2)})
        elif h2 < h1 and l2 > l1:
            if last_close > h2 and prev_close <= h2:
                patterns.append({"name": "Symmetrical Triangle Breakout", "dir": "BUY", "level": round(float(h2), 2)})
            elif last_close < l2 and prev_close >= l2:
                patterns.append({"name": "Symmetrical Triangle Breakdown", "dir": "SELL", "level": round(float(l2), 2)})

    # 5. Bullish / Bearish Flag or Pennant (strong prior 8-bar impulse + tight 5-bar consolidation breakout)
    prior_move = (closes[-6] - closes[-14]) / max(closes[-14], 1)
    cons_high = float(np.max(highs[-6:-1]))
    cons_low = float(np.min(lows[-6:-1]))
    if prior_move >= 0.012 and (cons_high - cons_low) / max(last_close, 1) <= 0.008 and last_close > cons_high:
        patterns.append({"name": "Bull Flag / Pennant Breakout", "dir": "BUY", "level": round(cons_high, 2)})
    elif prior_move <= -0.012 and (cons_high - cons_low) / max(last_close, 1) <= 0.008 and last_close < cons_low:
        patterns.append({"name": "Bear Flag / Pennant Breakdown", "dir": "SELL", "level": round(cons_low, 2)})

    # 6. Rounding Bottom / Cup & Handle (U-shape recovery over 25 bars)
    u_window = closes[-25:-1]
    mid_min = float(np.min(u_window[5:19]))
    left_rim = float(np.max(u_window[:6]))
    right_rim = float(np.max(u_window[18:]))
    if mid_min < left_rim * 0.988 and abs(left_rim - right_rim) / max(left_rim, 1) <= 0.006:
        rim = max(left_rim, right_rim)
        if last_close > rim and prev_close <= rim:
            patterns.append({"name": "Cup & Handle / Rounding Bottom Breakout", "dir": "BUY", "level": round(rim, 2)})

    return patterns

def extract_indicators(nse, symbol: str) -> dict:
    nse_sym = SYMBOL_MAP.get(symbol, symbol)
    df = yf.download(f"{nse_sym}.NS", period="5d", interval="15m", progress=False, auto_adjust=False)
    if df is None or df.empty or len(df) < 25:
        return {"symbol": nse_sym, "all_conditions_met": False, "reason": "INSUFFICIENT_DATA"}

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.reset_index()
    df.columns = [str(c).lower() for c in df.columns]
    time_col = "datetime" if "datetime" in df.columns else df.columns[0]

    dt_series = pd.to_datetime(df[time_col])
    if dt_series.dt.tz is not None:
        dt_series = dt_series.dt.tz_convert("Asia/Kolkata")
    df["dt"] = dt_series
    df["ist_date"] = df["dt"].dt.date
    df["time_str"] = df["dt"].dt.strftime("%H:%M")
    df = df[(df["time_str"] >= "09:15") & (df["time_str"] <= "15:29")].reset_index(drop=True)

    df["ema9"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema21"] = df["close"].ewm(span=21, adjust=False).mean()
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    df["pv"] = tp * df["volume"]
    df["vwap"] = df.groupby("ist_date")["pv"].cumsum() / df.groupby("ist_date")["volume"].cumsum().replace(0, pd.NA)
    df["vol_ratio"] = df["volume"] / df["volume"].rolling(20).mean()

    today_date = df.iloc[-1]["ist_date"]
    today_df = df[df["ist_date"] == today_date]
    or_bars = today_df[today_df["time_str"].isin(["09:15", "09:30"])]
    or_ready = len(or_bars) >= 2
    or_high = float(or_bars["high"].max()) if or_ready else float(today_df["high"].max())
    or_low = float(or_bars["low"].min()) if or_ready else float(today_df["low"].min())
    last = df.iloc[-1]
    prev = df.iloc[-2]
    price = float(last["close"])
    ema9 = float(last["ema9"])
    ema21 = float(last["ema21"])
    vwap = float(last["vwap"])
    vol_ratio = round(float(last["vol_ratio"]), 2) if pd.notna(last["vol_ratio"]) else 0.0

    patterns = detect_chart_patterns(df)
    bull_patterns = [p["name"] for p in patterns if p["dir"] == "BUY"]
    bear_patterns = [p["name"] for p in patterns if p["dir"] == "SELL"]

    orb_buy = or_ready and (price > or_high and float(prev["close"]) <= or_high)
    orb_sell = or_ready and (price < or_low and float(prev["close"]) >= or_low)

    min_risk, max_risk = price * 0.004, price * 0.015
    side = "NONE"
    triggers = []
    struct_sl = 0.0
    risk_pts = 0.0
    target_1_5r = 0.0

    # STRICT BULLISH GATE: (30m ORB Breakout OR Bullish Chart Pattern) + EMA9 > EMA21 + Close > VWAP + Vol >= 1.3x + Structural Risk Fit
    if (orb_buy or bull_patterns) and ema9 > ema21 and price > vwap and vol_ratio >= 1.3:
        cand_sl = or_low if (price - or_low) <= max_risk else float(min(last["low"], ema21))
        r = price - cand_sl
        if min_risk <= r <= max_risk:
            side = "BUY"
            if orb_buy:
                triggers.append(f"30m ORB Breakout (> â‚¹{round(or_high, 2)})")
            triggers.extend(bull_patterns)
            struct_sl = round(cand_sl, 2)
            risk_pts = round(r, 2)
            target_1_5r = round(price + 1.5 * r, 2)

    # STRICT BEARISH GATE: (30m ORB Breakdown OR Bearish Chart Pattern) + EMA9 < EMA21 + Close < VWAP + Vol >= 1.3x + Structural Risk Fit
    elif (orb_sell or bear_patterns) and ema9 < ema21 and price < vwap and vol_ratio >= 1.3:
        cand_sl = or_high if (or_high - price) <= max_risk else float(max(last["high"], ema21))
        r = cand_sl - price
        if min_risk <= r <= max_risk:
            side = "SELL"
            if orb_sell:
                triggers.append(f"30m ORB Breakdown (< â‚¹{round(or_low, 2)})")
            triggers.extend(bear_patterns)
            struct_sl = round(cand_sl, 2)
            risk_pts = round(r, 2)
            target_1_5r = round(price - 1.5 * r, 2)

    return {
        "symbol": nse_sym,
        "all_conditions_met": side != "NONE",
        "side": side,
        "triggers": triggers,
        "patterns_detected": [p["name"] for p in patterns],
        "close": round(price, 2),
        "or_high": round(or_high, 2),
        "or_low": round(or_low, 2),
        "ema9": round(ema9, 2),
        "ema21": round(ema21, 2),
        "vwap": round(vwap, 2),
        "vol_ratio": vol_ratio,
        "spot_sl": struct_sl,
        "spot_target_1_5r": target_1_5r,
        "risk_pts": risk_pts,
    }

if __name__ == "__main__":
    with open("state/candidates.json", encoding="utf-8") as f:
        print(json.dumps([extract_indicators(None, c["symbol"]) for c in json.load(f)], indent=2))