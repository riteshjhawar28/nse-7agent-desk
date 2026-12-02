import os
import re
import json
import time
import math
import datetime as dt
import numpy as np
import pandas as pd
import yfinance as yf
import requests

try:
    from curl_cffi import requests as cffi_requests
    HAS_CFFI = True
except ImportError:
    HAS_CFFI = False

TELEGRAM_BOT_TOKEN = (os.getenv("GTF_TELEGRAM_BOT_TOKEN") or (os.getenv("ASSISTANT_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or "").strip() or os.getenv("ASSISTANT_BOT_TOKEN") or "").strip().strip()
TELEGRAM_CHAT_ID = (os.getenv("GTF_TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID") or "731410702").strip().strip()

MIN_GTF_SCORE = float(os.getenv("MIN_GTF_SCORE", "7.0"))
MAX_DAILY_ALERTS = int(os.getenv("MAX_DAILY_ALERTS", "5"))
RISK_PER_TRADE_INR = float(os.getenv("RISK_PER_TRADE_INR", "1000"))
MAX_CAPITAL_INR = float(os.getenv("MAX_CAPITAL_INR", "30000"))

STATE_FILE = os.path.join("state", "gtf_alerts_sent.json")
SYMBOLS_FILE = os.path.join("data", "fno_symbols.txt")

DEFAULT_SYMBOLS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS",
    "SBIN.NS", "BHARTIARTL.NS", "ITC.NS", "LT.NS", "AXISBANK.NS",
    "KOTAKBANK.NS", "BAJFINANCE.NS", "MARUTI.NS", "TATAMOTORS.NS", "SUNPHARMA.NS",
    "M&M.NS", "NTPC.NS", "POWERGRID.NS", "TATASTEEL.NS", "HINDALCO.NS",
    "JSWSTEEL.NS", "ADANIENT.NS", "ADANIPORTS.NS", "COALINDIA.NS", "ONGC.NS",
    "WIPRO.NS", "HCLTECH.NS", "TECHM.NS", "DRREDDY.NS", "CIPLA.NS",
    "DIVISLAB.NS", "EICHERMOT.NS", "HEROMOTOCO.NS", "TVSMOTOR.NS", "ASHOKLEY.NS",
    "BANKBARODA.NS", "CANBK.NS", "PNB.NS", "UNIONBANK.NS", "FEDERALBNK.NS",
    "IDFCFIRSTB.NS", "INDUSINDBK.NS", "AUBANK.NS", "PFC.NS", "RECLTD.NS",
    "CHOLAFIN.NS", "SHRIRAMFIN.NS", "MUTHOOTFIN.NS", "DLF.NS", "GODREJPROP.NS"
]

SECTOR_MAP = {
    "SBIN": "^CNXPSUBANK", "BANKBARODA": "^CNXPSUBANK", "CANBK": "^CNXPSUBANK", "PNB": "^CNXPSUBANK",
    "UNIONBANK": "^CNXPSUBANK", "INDIANB": "^CNXPSUBANK", "BANKINDIA": "^CNXPSUBANK", "MAHABANK": "^CNXPSUBANK",
    "HDFCBANK": "^NSEBANK", "ICICIBANK": "^NSEBANK", "KOTAKBANK": "^NSEBANK", "AXISBANK": "^NSEBANK",
    "INDUSINDBK": "^NSEBANK", "FEDERALBNK": "^NSEBANK", "IDFCFIRSTB": "^NSEBANK", "AUBANK": "^NSEBANK",
    "BAJFINANCE": "NIFTY_FIN_SERVICE.NS", "BAJAJFINSV": "NIFTY_FIN_SERVICE.NS", "CHOLAFIN": "NIFTY_FIN_SERVICE.NS",
    "SHRIRAMFIN": "NIFTY_FIN_SERVICE.NS", "MUTHOOTFIN": "NIFTY_FIN_SERVICE.NS", "PFC": "NIFTY_FIN_SERVICE.NS",
    "RECLTD": "NIFTY_FIN_SERVICE.NS", "SBILIFE": "NIFTY_FIN_SERVICE.NS", "HDFCLIFE": "NIFTY_FIN_SERVICE.NS",
    "TCS": "^CNXIT", "INFY": "^CNXIT", "WIPRO": "^CNXIT", "HCLTECH": "^CNXIT", "TECHM": "^CNXIT",
    "LTIM": "^CNXIT", "COFORGE": "^CNXIT", "PERSISTENT": "^CNXIT", "MPHASIS": "^CNXIT",
    "TATAMOTORS": "^CNXAUTO", "M&M": "^CNXAUTO", "MARUTI": "^CNXAUTO", "BAJAJ-AUTO": "^CNXAUTO",
    "EICHERMOT": "^CNXAUTO", "HEROMOTOCO": "^CNXAUTO", "TVSMOTOR": "^CNXAUTO", "ASHOKLEY": "^CNXAUTO",
    "SUNPHARMA": "^CNXPHARMA", "CIPLA": "^CNXPHARMA", "DRREDDY": "^CNXPHARMA", "DIVISLAB": "^CNXPHARMA",
    "LUPIN": "^CNXPHARMA", "AUROPHARMA": "^CNXPHARMA", "TORNTPHARM": "^CNXPHARMA", "ZYDUSLIFE": "^CNXPHARMA",
    "TATASTEEL": "^CNXMETAL", "HINDALCO": "^CNXMETAL", "JSWSTEEL": "^CNXMETAL", "VEDL": "^CNXMETAL",
    "JINDALSTEL": "^CNXMETAL", "NMDC": "^CNXMETAL", "SAIL": "^CNXMETAL", "NATIONALUM": "^CNXMETAL",
    "HINDUNILVR": "^CNXFMCG", "ITC": "^CNXFMCG", "NESTLEIND": "^CNXFMCG", "BRITANNIA": "^CNXFMCG",
    "TATACONSUM": "^CNXFMCG", "GODREJCP": "^CNXFMCG", "DABUR": "^CNXFMCG", "MARICO": "^CNXFMCG",
    "RELIANCE": "^CNXENERGY", "ONGC": "^CNXENERGY", "NTPC": "^CNXENERGY", "POWERGRID": "^CNXENERGY",
    "COALINDIA": "^CNXENERGY", "BPCL": "^CNXENERGY", "IOC": "^CNXENERGY", "GAIL": "^CNXENERGY",
    "DLF": "^CNXREALTY", "GODREJPROP": "^CNXREALTY", "OBEROIRLTY": "^CNXREALTY", "LODHA": "^CNXREALTY",
    "PRESTIGE": "^CNXREALTY", "PHOENIXLTD": "^CNXREALTY"
}


def ist_now() -> dt.datetime:
    return dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)


def load_symbols() -> list:
    if os.path.exists(SYMBOLS_FILE):
        with open(SYMBOLS_FILE, "r", encoding="utf-8") as f:
            syms = [line.strip() for line in f if line.strip() and not line.startswith("#")]
        if syms:
            return [s if s.endswith(".NS") or s.startswith("^") else f"{s}.NS" for s in syms]
    return DEFAULT_SYMBOLS


def load_state() -> dict:
    today_str = ist_now().strftime("%Y-%m-%d")
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("date") == today_str:
                return data
        except Exception:
            pass
    return {"date": today_str, "sent_keys": [], "count": 0}


def save_state(state: dict):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    rng = (df["High"] - df["Low"]).replace(0, np.nan)
    body = (df["Close"] - df["Open"]).abs()
    body_pct = (body / rng).fillna(0.0)

    df["is_base"] = body_pct <= 0.50
    df["is_exciting"] = body_pct > 0.50
    df["is_green"] = df["Close"] > df["Open"]
    df["is_red"] = df["Close"] < df["Open"]
    df["ema20"] = df["Close"].ewm(span=20, adjust=False).mean()
    df["ema50"] = df["Close"].ewm(span=50, adjust=False).mean()
    df["sma50"] = df["Close"].rolling(50, min_periods=20).mean()
    df["vol_ma20"] = df["Volume"].rolling(20, min_periods=5).mean().replace(0, np.nan)

    # Episode-19: RSI(14) & Stochastic(14,3,3)
    delta = df["Close"].diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi14"] = (100 - (100 / (1 + rs))).fillna(50.0)

    low14 = df["Low"].rolling(14, min_periods=14).min()
    high14 = df["High"].rolling(14, min_periods=14).max()
    denom = (high14 - low14).replace(0, np.nan)
    df["stoch_k"] = (((df["Close"] - low14) / denom) * 100).fillna(50.0)
    return df


def is_zone_fresh(df_after: pd.DataFrame, side: str, proximal: float) -> bool:
    if df_after.empty:
        return True
    if side == "DEMAND":
        return float(df_after["Low"].min()) > proximal
    return float(df_after["High"].max()) < proximal


def detect_gtf_zones(df: pd.DataFrame, max_base: int = 4, lookback: int = 80) -> list:
    zones = []
    if len(df) < 15:
        return zones

    sub = df.tail(lookback).copy()
    n = len(sub)

    for b_end in range(2, n - 1):
        leg_out = sub.iloc[b_end + 1]
        if not leg_out["is_exciting"]:
            continue

        base_count = 0
        idx = b_end
        while idx >= 1 and sub.iloc[idx]["is_base"] and base_count < max_base:
            base_count += 1
            idx -= 1

        if base_count == 0 or idx < 0:
            continue

        leg_in = sub.iloc[idx]
        if not leg_in["is_exciting"]:
            continue

        b_start = idx + 1
        base_slice = sub.iloc[b_start:b_end + 1]
        after_slice = sub.iloc[b_end + 2:]

        # Count consecutive exciting leg-out candles
        legout_bars = 1
        k = b_end + 2
        while k < n and sub.iloc[k]["is_exciting"] and (sub.iloc[k]["is_green"] == leg_out["is_green"]):
            legout_bars += 1
            k += 1

        vol_ratio = float(leg_out["Volume"] / leg_out["vol_ma20"]) if pd.notna(leg_out["vol_ma20"]) else 1.0
        pre_bar = sub.iloc[max(0, b_start - 1)]

        # DEMAND ZONE (DBR or RBR)
        if leg_out["is_green"]:
            proximal = float(base_slice[["Open", "Close"]].max().max())
            base_low = float(base_slice["Low"].min())
            legout_low = float(leg_out["Low"])
            legin_low = float(leg_in["Low"])
            # Episode-4 Exceptional Distal Rule
            if leg_in["is_red"]:
                distal = min(base_low, legin_low, legout_low)
            else:
                distal = min(base_low, legout_low)

            if proximal <= distal:
                continue
            if not is_zone_fresh(after_slice, "DEMAND", proximal):
                continue

            # Episode-6 Closing Concept
            if float(leg_out["Close"]) <= float(base_slice["High"].max()):
                continue

            pattern = "DBR" if leg_in["is_red"] else "RBR"
            score = 3.0  # Freshness = 3
            tags = [pattern, "Fresh"]

            has_gap = float(leg_out["Open"]) > float(base_slice["High"].max())
            if legout_bars >= 2 or has_gap:
                score += 2.0
                tags.append("2+LegOut" if legout_bars >= 2 else "GapOut")
            else:
                score += 1.0

            if base_count <= 2:
                score += 2.0
                tags.append(f"{base_count}Base")
            elif base_count <= 4:
                score += 1.0
                tags.append(f"{base_count}Base")

            # Episode-12 & 13: EMA20/50 Crossover & Trending EMA20 Support
            ema20 = float(leg_out["ema20"])
            ema50 = float(leg_out["ema50"])
            pre_idx = max(0, b_start - 1)
            pre_ema20 = float(sub["ema20"].iloc[pre_idx])
            pre_ema50 = float(sub["ema50"].iloc[pre_idx])

            if pre_ema20 <= pre_ema50 and ema20 > ema50:
                score += 1.0
                tags.append("GoldenCross")

            if ema20 > pre_ema20 and float(leg_out["Close"]) > ema20 and (distal * 0.997 <= ema20 <= proximal * 1.003):
                score += 1.0
                tags.append("EMA20-Support")

            is_pro_gap = bool(has_gap and pre_bar["Close"] < pre_bar["Open"])
            win_edge = round(float(min(leg_out["Open"], leg_out["Low"])), 2) if float(leg_out["Open"]) > proximal else round(proximal, 2)

            zones.append({
                "type": "DEMAND",
                "proximal": round(proximal, 2),
                "distal": round(distal, 2),
                "window_edge": win_edge,
                "is_pro_gap": is_pro_gap,
                "score": round(score, 1),
                "tags": tags,
                "end_idx": b_end,
                "legout_vol_ratio": round(vol_ratio, 2),
            })

        # SUPPLY ZONE (RBD or DBD)
        elif leg_out["is_red"]:
            proximal = float(base_slice[["Open", "Close"]].min().min())
            base_high = float(base_slice["High"].max())
            legout_high = float(leg_out["High"])
            legin_high = float(leg_in["High"])
            if leg_in["is_green"]:
                distal = max(base_high, legin_high, legout_high)
            else:
                distal = max(base_high, legout_high)

            if proximal >= distal:
                continue
            if not is_zone_fresh(after_slice, "SUPPLY", proximal):
                continue

            if float(leg_out["Close"]) >= float(base_slice["Low"].min()):
                continue

            pattern = "RBD" if leg_in["is_green"] else "DBD"
            score = 3.0
            tags = [pattern, "Fresh"]

            has_gap = float(leg_out["Open"]) < float(base_slice["Low"].min())
            if legout_bars >= 2 or has_gap:
                score += 2.0
                tags.append("2+LegOut" if legout_bars >= 2 else "GapOut")
            else:
                score += 1.0

            if base_count <= 2:
                score += 2.0
                tags.append(f"{base_count}Base")
            elif base_count <= 4:
                score += 1.0
                tags.append(f"{base_count}Base")

            ema20 = float(leg_out["ema20"])
            ema50 = float(leg_out["ema50"])
            pre_idx = max(0, b_start - 1)
            pre_ema20 = float(sub["ema20"].iloc[pre_idx])
            pre_ema50 = float(sub["ema50"].iloc[pre_idx])

            if pre_ema20 >= pre_ema50 and ema20 < ema50:
                score += 1.0
                tags.append("DeathCross")

            if ema20 < pre_ema20 and float(leg_out["Close"]) < ema20 and (proximal * 0.997 <= ema20 <= distal * 1.003):
                score += 1.0
                tags.append("EMA20-Support")

            is_pro_gap = bool(has_gap and pre_bar["Close"] > pre_bar["Open"])
            win_edge = round(float(max(leg_out["Open"], leg_out["High"])), 2) if float(leg_out["Open"]) < proximal else round(proximal, 2)

            zones.append({
                "type": "SUPPLY",
                "proximal": round(proximal, 2),
                "distal": round(distal, 2),
                "window_edge": win_edge,
                "is_pro_gap": is_pro_gap,
                "score": round(score, 1),
                "tags": tags,
                "end_idx": b_end,
                "legout_vol_ratio": round(vol_ratio, 2),
            })

    return zones


def merge_lotl_zones(zones: list) -> list:
    """Episode-19 LOTL: Merge adjacent same-direction zones & protect against hidden origin traps."""
    if len(zones) < 2:
        return zones
    merged = []
    skip_indices = set()
    for i, z1 in enumerate(zones):
        if i in skip_indices:
            continue
        best = dict(z1)
        best["tags"] = list(z1["tags"])
        span1 = max(abs(z1["proximal"] - z1["distal"]), 0.05)
        for j, z2 in enumerate(zones):
            if i == j or j in skip_indices or z1["type"] != z2["type"]:
                continue
            if z1["type"] == "DEMAND" and z2["distal"] < z1["distal"] and (z1["distal"] - z2["proximal"]) <= 1.2 * span1:
                best["distal"] = z2["distal"]
                best["lotl_mid"] = round((z1["proximal"] + z2["distal"]) / 2.0, 2)
                if "LOTL-Merged" not in best["tags"]:
                    best["tags"].append("LOTL-Merged")
                skip_indices.add(j)
            elif z1["type"] == "SUPPLY" and z2["distal"] > z1["distal"] and (z2["proximal"] - z1["distal"]) <= 1.2 * span1:
                best["distal"] = z2["distal"]
                best["lotl_mid"] = round((z1["proximal"] + z2["distal"]) / 2.0, 2)
                if "LOTL-Merged" not in best["tags"]:
                    best["tags"].append("LOTL-Merged")
                skip_indices.add(j)
        merged.append(best)
    return merged


def get_itf_trend(df_75m: pd.DataFrame) -> str:
    """Episode-13 GTF Advanced Trend Analysis (Zone Violation) with SMA50 fallback."""
    if len(df_75m) < 30:
        return "SIDEWAYS"

    sub = df_75m.tail(80).copy()
    n = len(sub)
    state = "SIDEWAYS"
    active_dz = []
    active_sz = []

    for idx in range(2, n):
        bar = sub.iloc[idx]
        prev = sub.iloc[idx - 1]
        prev2 = sub.iloc[idx - 2]

        if prev["is_base"] and prev2["is_exciting"] and bar["is_exciting"]:
            if bar["is_green"] and bar["Close"] > prev["High"]:
                active_dz.append(float(min(prev["Low"], prev2["Low"], bar["Low"])))
            elif bar["is_red"] and bar["Close"] < prev["Low"]:
                active_sz.append(float(max(prev["High"], prev2["High"], bar["High"])))

        breached_sz = [s for s in active_sz if bar["Close"] > s]
        if breached_sz:
            active_sz = [s for s in active_sz if bar["Close"] <= s]
            distinct_sz = []
            for s in sorted(breached_sz):
                if not distinct_sz or abs(s - distinct_sz[-1]) / s > 0.005:
                    distinct_sz.append(s)
            for _ in distinct_sz:
                if state == "DOWN":
                    state = "SIDEWAYS"
                elif state == "SIDEWAYS":
                    state = "UP"

        breached_dz = [d for d in active_dz if bar["Close"] < d]
        if breached_dz:
            active_dz = [d for d in active_dz if bar["Close"] >= d]
            distinct_dz = []
            for d in sorted(breached_dz, reverse=True):
                if not distinct_dz or abs(d - distinct_dz[-1]) / d > 0.005:
                    distinct_dz.append(d)
            for _ in distinct_dz:
                if state == "UP":
                    state = "SIDEWAYS"
                elif state == "SIDEWAYS":
                    state = "DOWN"

    if state != "SIDEWAYS":
        return state

    if len(df_75m) < 57:
        return "SIDEWAYS"
    sma_now = float(df_75m["sma50"].iloc[-1])
    sma_7 = float(df_75m["sma50"].iloc[-7])
    pct_chg = (sma_now - sma_7) / sma_7 * 100
    if pct_chg >= 0.35:
        return "UP"
    elif pct_chg <= -0.35:
        return "DOWN"
    return "SIDEWAYS"


def get_htf_curve(df_daily: pd.DataFrame, cmp: float) -> str:
    """Episode-7 Curve Analysis on Daily HTF."""
    if len(df_daily) < 30:
        return "EQUILIBRIUM"
    d_zones = detect_gtf_zones(df_daily, max_base=5, lookback=160)
    dz_list = [z["proximal"] for z in d_zones if z["type"] == "DEMAND" and z["proximal"] <= cmp * 1.01]
    sz_list = [z["proximal"] for z in d_zones if z["type"] == "SUPPLY" and z["proximal"] >= cmp * 0.99]

    low_bound = max(dz_list) if dz_list else float(df_daily["Low"].tail(90).min())
    high_bound = min(sz_list) if sz_list else float(df_daily["High"].tail(90).max())
    span = high_bound - low_bound
    if span <= 0:
        return "EQUILIBRIUM"

    pos = (cmp - low_bound) / span
    if pos <= 0.15:
        return "VERY_LOW"
    elif pos <= 0.38:
        return "LOW"
    elif pos >= 0.85:
        return "VERY_HIGH"
    elif pos >= 0.62:
        return "HIGH"
    return "EQUILIBRIUM"


def has_opposing_obstacle(zones: list, side: str, entry: float, target: float) -> bool:
    for z in zones:
        if side == "DEMAND" and z["type"] == "SUPPLY":
            if entry < z["proximal"] < target:
                return True
        elif side == "SUPPLY" and z["type"] == "DEMAND":
            if target < z["proximal"] < entry:
                return True
    return False


def check_sector_alignment(clean_sym: str, allowed_dir: str, sector_cache: dict) -> tuple:
    """Episode-16 Sectoral Analysis: returns (is_aligned_plus2, is_blocked_by_opposing_sector)."""
    tickers_to_check = ["^NSEI"]
    sec_ticker = SECTOR_MAP.get(clean_sym)
    if sec_ticker and sec_ticker not in tickers_to_check:
        tickers_to_check.append(sec_ticker)

    aligned = False
    blocked = False
    opposing_dir = "SUPPLY" if allowed_dir == "DEMAND" else "DEMAND"

    for idx_sym in tickers_to_check:
        try:
            if idx_sym not in sector_cache:
                df_s15 = yf.download(idx_sym, period="20d", interval="15m", progress=False, auto_adjust=True)
                df_s1d = yf.download(idx_sym, period="1y", interval="1d", progress=False, auto_adjust=True)
                if isinstance(df_s15.columns, pd.MultiIndex):
                    df_s15.columns = df_s15.columns.get_level_values(0)
                if isinstance(df_s1d.columns, pd.MultiIndex):
                    df_s1d.columns = df_s1d.columns.get_level_values(0)
                if df_s15.empty:
                    sector_cache[idx_sym] = None
                    continue
                df_s15 = add_indicators(df_s15)
                df_s75 = df_s15.resample("75min").agg({
                    "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
                }).dropna()
                zones_all = detect_gtf_zones(df_s15, lookback=80)
                if len(df_s75) >= 25:
                    zones_all += detect_gtf_zones(add_indicators(df_s75), lookback=70)
                if not df_s1d.empty and len(df_s1d) >= 30:
                    zones_all += detect_gtf_zones(add_indicators(df_s1d), lookback=120)
                sector_cache[idx_sym] = (float(df_s15["Close"].iloc[-1]), zones_all)

            cached = sector_cache.get(idx_sym)
            if not cached:
                continue
            s_cmp, s_zones = cached
            for sz in s_zones:
                low_z, high_z = min(sz["proximal"], sz["distal"]), max(sz["proximal"], sz["distal"])
                if low_z * 0.996 <= s_cmp <= high_z * 1.004:
                    if sz["type"] == allowed_dir:
                        aligned = True
                    elif sz["type"] == opposing_dir and idx_sym != "^NSEI":
                        blocked = True
        except Exception:
            continue

    return aligned, blocked


def fetch_nse_option_spread(clean_sym: str, side: str, cmp: float) -> str:
    """Fetches live NSE option chain via curl_cffi and builds a <= Rs 30,000 Bull Call or Bear Put Spread."""
    if not HAS_CFFI:
        return "NIL (curl_cffi unavailable)"
    try:
        sess = cffi_requests.Session(impersonate="chrome120")
        sess.get("https://www.nseindia.com", timeout=8)
        url = f"https://www.nseindia.com/api/option-chain-equities?symbol={clean_sym}"
        resp = sess.get(url, timeout=10)
        if resp.status_code != 200:
            return "NIL"
        data = resp.json()
        records = data.get("records", {})
        expiry_dates = records.get("expiryDates", [])
        raw_data = records.get("data", [])
        if not expiry_dates or not raw_data:
            return "NIL"

        near_exp = expiry_dates[0]
        rows = [r for r in raw_data if r.get("expiryDate") == near_exp]
        if not rows:
            return "NIL"

        opt_key = "CE" if side == "DEMAND" else "PE"
        lot_size = 0
        chain = []
        for r in rows:
            leg = r.get(opt_key)
            if not leg:
                continue
            ltp = float(leg.get("lastPrice") or 0)
            oi = int(leg.get("openInterest") or 0)
            if not lot_size:
                lot_size = int(leg.get("marketLot") or 0)
            if ltp > 0 and oi > 0:
                chain.append((float(r["strikePrice"]), ltp, oi))

        if not chain or lot_size <= 0:
            return "NIL"

        chain.sort(key=lambda x: x[0])
        atm_idx = min(range(len(chain)), key=lambda i: abs(chain[i][0] - cmp))

        if side == "DEMAND":
            for i in range(max(0, atm_idx - 1), min(len(chain) - 1, atm_idx + 2)):
                buy_k, buy_p, _ = chain[i]
                for j in range(i + 1, min(len(chain), i + 4)):
                    sell_k, sell_p, _ = chain[j]
                    net_debit = round(buy_p - sell_p, 2)
                    if net_debit <= 0:
                        continue
                    max_loss = round(net_debit * lot_size, 0)
                    max_prof = round(((sell_k - buy_k) - net_debit) * lot_size, 0)
                    if max_loss <= MAX_CAPITAL_INR and max_prof >= max_loss:
                        return f"Bull Call Spread ({near_exp}): BUY {int(buy_k)} CE @ {buy_p} / SELL {int(sell_k)} CE @ {sell_p} | Lot {lot_size} | Max Risk Rs {int(max_loss)} | Max Profit Rs {int(max_prof)}"
        else:
            for i in range(min(len(chain) - 1, atm_idx + 1), max(0, atm_idx - 2), -1):
                buy_k, buy_p, _ = chain[i]
                for j in range(i - 1, max(-1, i - 4), -1):
                    sell_k, sell_p, _ = chain[j]
                    net_debit = round(buy_p - sell_p, 2)
                    if net_debit <= 0:
                        continue
                    max_loss = round(net_debit * lot_size, 0)
                    max_prof = round(((buy_k - sell_k) - net_debit) * lot_size, 0)
                    if max_loss <= MAX_CAPITAL_INR and max_prof >= max_loss:
                        return f"Bear Put Spread ({near_exp}): BUY {int(buy_k)} PE @ {buy_p} / SELL {int(sell_k)} PE @ {sell_p} | Lot {lot_size} | Max Risk Rs {int(max_loss)} | Max Profit Rs {int(max_prof)}"
    except Exception:
        return "NIL"
    return "NIL"


def analyze_single_symbol(symbol: str, sector_cache: dict, force: bool = False) -> list:
    results = []
    clean_sym = symbol.replace(".NS", "").upper()

    try:
        df_15m = yf.download(symbol, period="15d", interval="15m", progress=False, auto_adjust=True)
        df_daily = yf.download(symbol, period="1y", interval="1d", progress=False, auto_adjust=True)
        if isinstance(df_15m.columns, pd.MultiIndex):
            df_15m.columns = df_15m.columns.get_level_values(0)
        if isinstance(df_daily.columns, pd.MultiIndex):
            df_daily.columns = df_daily.columns.get_level_values(0)

        if df_15m.empty or df_daily.empty or len(df_15m) < 40:
            return results

        df_15m = add_indicators(df_15m)
        df_daily = add_indicators(df_daily)

        df_75m = df_15m.resample("75min").agg({
            "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
        }).dropna()
        if len(df_75m) < 25:
            return results
        df_75m = add_indicators(df_75m)

        df_weekly = df_daily.resample("W-FRI").agg({
            "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
        }).dropna()
        weekly_zones = detect_gtf_zones(add_indicators(df_weekly), max_base=5, lookback=104) if len(df_weekly) >= 25 else []

        cmp = float(df_15m["Close"].iloc[-1])
        itf_trend = get_itf_trend(df_75m)
        curve_bias = get_htf_curve(df_daily, cmp)

        # Episode-7 & Episode-14 Curve x Trend Matrix (with counter-trend HTF Confirmation)
        htf_confirm_dir = None
        if curve_bias in ("VERY_LOW", "LOW") and itf_trend == "DOWN":
            allowed_dir = "DEMAND"
            htf_confirm_dir = "DEMAND"
        elif curve_bias in ("VERY_HIGH", "HIGH") and itf_trend == "UP":
            allowed_dir = "SUPPLY"
            htf_confirm_dir = "SUPPLY"
        elif curve_bias == "VERY_LOW":
            allowed_dir = "DEMAND"
        elif curve_bias == "VERY_HIGH":
            allowed_dir = "SUPPLY"
        elif curve_bias == "LOW":
            allowed_dir = "DEMAND" if itf_trend == "UP" else ("BOTH" if force else None)
        elif curve_bias == "HIGH":
            allowed_dir = "SUPPLY" if itf_trend == "DOWN" else ("BOTH" if force else None)
        else:
            if itf_trend == "UP":
                allowed_dir = "DEMAND"
            elif itf_trend == "DOWN":
                allowed_dir = "SUPPLY"
            else:
                allowed_dir = "BOTH" if force else None

        if not allowed_dir:
            return results

        sector_aligned, sector_blocked = (False, False)
        if allowed_dir in ("DEMAND", "SUPPLY"):
            sector_aligned, sector_blocked = check_sector_alignment(clean_sym, allowed_dir, sector_cache)
        if not force and sector_blocked:
            return results

        ltf_zones = merge_lotl_zones(detect_gtf_zones(df_15m, lookback=80))
        itf_zones = detect_gtf_zones(df_75m, lookback=80)

        # Episode-11 Top-Down HTF Opposing Rejection Guard (75m & Weekly)
        recent_20 = df_15m.tail(20)
        recent_high = float(recent_20["High"].max())
        recent_low = float(recent_20["Low"].min())
        hit_htf_supply = (
            any(iz["type"] == "SUPPLY" and recent_high >= iz["proximal"] for iz in itf_zones)
            or any(wz["type"] == "SUPPLY" and recent_high >= wz["proximal"] for wz in weekly_zones)
        )
        hit_htf_demand = (
            any(iz["type"] == "DEMAND" and recent_low <= iz["proximal"] for iz in itf_zones)
            or any(wz["type"] == "DEMAND" and recent_low <= wz["proximal"] for wz in weekly_zones)
        )

        last_bar = df_15m.iloc[-1]
        prev_bar = df_15m.iloc[-2]
        sub_80 = df_15m.tail(80)

        for z in ltf_zones:
            if allowed_dir != "BOTH" and z["type"] != allowed_dir:
                continue

            # Episode-20: Skip stale 15m zones older than 65 intraday bars
            if not force and z["end_idx"] < (len(sub_80) - 65):
                continue

            if not force and z["type"] == "DEMAND" and hit_htf_supply:
                continue
            if not force and z["type"] == "SUPPLY" and hit_htf_demand:
                continue

            # Episode-8 Coinciding Level Check (Arjun inside Shri Krishna = +1.0 pt)
            htf_supported = any(
                iz["type"] == z["type"]
                and min(iz["proximal"], iz["distal"]) <= z["proximal"] <= max(iz["proximal"], iz["distal"])
                for iz in itf_zones
            )
            if htf_supported and "Coinciding-75m" not in z["tags"]:
                z["score"] = round(z["score"] + 1.0, 1)
                z["tags"].append("Coinciding-75m")

            # Episode-14 Counter-Trend Confirmation: require leg-out to violate opposing 75m/15m zone
            if not force and htf_confirm_dir == z["type"]:
                z_legout_close = float(sub_80["Close"].iloc[min(len(sub_80) - 1, z["end_idx"] + 1)])
                if z["type"] == "DEMAND":
                    broke_opposing = any(
                        oz["type"] == "SUPPLY" and oz["end_idx"] < z["end_idx"] and z_legout_close > oz["distal"]
                        for oz in ltf_zones
                    ) or any(
                        iz["type"] == "SUPPLY" and z_legout_close > iz["distal"]
                        for iz in itf_zones
                    )
                else:
                    broke_opposing = any(
                        oz["type"] == "DEMAND" and oz["end_idx"] < z["end_idx"] and z_legout_close < oz["distal"]
                        for oz in ltf_zones
                    ) or any(
                        iz["type"] == "DEMAND" and z_legout_close < iz["distal"]
                        for iz in itf_zones
                    )
                if not broke_opposing:
                    continue
                if "HTF-Confirm" not in z["tags"]:
                    z["score"] = round(z["score"] + 1.0, 1)
                    z["tags"].append("HTF-Confirm")

            if sector_aligned and "Sector-Aligned" not in z["tags"]:
                z["score"] = round(z["score"] + 2.0, 1)
                z["tags"].append("Sector-Aligned")

            buffer = round(max(0.05, cmp * 0.0005), 2)
            zone_span = abs(z["proximal"] - z["distal"])
            win_edge = z.get("lotl_mid") if z.get("lotl_mid") else z.get("window_edge", z["proximal"])

            if z["type"] == "DEMAND":
                use_win = (win_edge > z["proximal"]) and ((win_edge - z["proximal"]) <= 0.5 * max(zone_span, 0.05))
                base_entry = win_edge if use_win else z["proximal"]
                entry = round(base_entry + buffer, 2)
                sl = round(z["distal"] - buffer, 2)
                risk_ps = entry - sl
                if risk_ps <= 0:
                    continue
                target = round(entry + (2.0 * risk_ps), 2)
                if use_win and "WindowGap" not in z["tags"]:
                    z["tags"].append("WindowGap")

                # Episode-18: Novice Gap down into Demand Zone / Pro Gap
                if last_bar["Open"] < prev_bar["Low"] and last_bar["Low"] <= entry:
                    if z.get("is_pro_gap") and "Novice-Into-ProGap" not in z["tags"]:
                        z["score"] = round(z["score"] + 1.5, 1)
                        z["tags"].append("Novice-Into-ProGap")
                    elif "NoviceGap-In" not in z["tags"]:
                        z["score"] = round(z["score"] + 1.0, 1)
                        z["tags"].append("NoviceGap-In")

                # Episode-17: Hammer / Rejection inside zone
                lower_wick = min(last_bar["Open"], last_bar["Close"]) - last_bar["Low"]
                body_sz = abs(last_bar["Close"] - last_bar["Open"])
                if last_bar["Low"] <= entry and last_bar["Close"] > last_bar["Open"] and lower_wick >= 1.5 * max(body_sz, 0.01):
                    if "Candle-Confirm" not in z["tags"]:
                        z["score"] = round(z["score"] + 0.5, 1)
                        z["tags"].append("Candle-Confirm")
            else:
                use_win = (win_edge < z["proximal"]) and ((z["proximal"] - win_edge) <= 0.5 * max(zone_span, 0.05))
                base_entry = win_edge if use_win else z["proximal"]
                entry = round(base_entry - buffer, 2)
                sl = round(z["distal"] + buffer, 2)
                risk_ps = sl - entry
                if risk_ps <= 0:
                    continue
                target = round(entry - (2.0 * risk_ps), 2)
                if use_win and "WindowGap" not in z["tags"]:
                    z["tags"].append("WindowGap")

                if last_bar["Open"] > prev_bar["High"] and last_bar["High"] >= entry:
                    if z.get("is_pro_gap") and "Novice-Into-ProGap" not in z["tags"]:
                        z["score"] = round(z["score"] + 1.5, 1)
                        z["tags"].append("Novice-Into-ProGap")
                    elif "NoviceGap-In" not in z["tags"]:
                        z["score"] = round(z["score"] + 1.0, 1)
                        z["tags"].append("NoviceGap-In")

                upper_wick = last_bar["High"] - max(last_bar["Open"], last_bar["Close"])
                body_sz = abs(last_bar["Close"] - last_bar["Open"])
                if last_bar["High"] >= entry and last_bar["Close"] < last_bar["Open"] and upper_wick >= 1.5 * max(body_sz, 0.01):
                    if "Candle-Confirm" not in z["tags"]:
                        z["score"] = round(z["score"] + 0.5, 1)
                        z["tags"].append("Candle-Confirm")

            # Episode-19: RSI(14) Divergence or Stochastic(14,3,3) OS/OB inside zone (+1.0 pt max)
            rsi_now = float(df_15m["rsi14"].iloc[-1])
            rsi_prev_min = float(df_15m["rsi14"].tail(25).iloc[:-3].min()) if len(df_15m) >= 25 else rsi_now
            rsi_prev_max = float(df_15m["rsi14"].tail(25).iloc[:-3].max()) if len(df_15m) >= 25 else rsi_now
            price_prev_min = float(df_15m["Low"].tail(25).iloc[:-3].min()) if len(df_15m) >= 25 else float(last_bar["Low"])
            price_prev_max = float(df_15m["High"].tail(25).iloc[:-3].max()) if len(df_15m) >= 25 else float(last_bar["High"])
            stoch_now = float(df_15m["stoch_k"].iloc[-1])

            if z["type"] == "DEMAND":
                pos_div = (last_bar["Low"] <= price_prev_min * 1.002) and (rsi_now > rsi_prev_min + 2.0)
                if pos_div and "RSI-Div" not in z["tags"]:
                    z["score"] = round(z["score"] + 1.0, 1)
                    z["tags"].append("RSI-Div")
                elif stoch_now <= 25.0 and "Stoch-OS" not in z["tags"]:
                    z["score"] = round(z["score"] + 1.0, 1)
                    z["tags"].append("Stoch-OS")
            else:
                neg_div = (last_bar["High"] >= price_prev_max * 0.998) and (rsi_now < rsi_prev_max - 2.0)
                if neg_div and "RSI-Div" not in z["tags"]:
                    z["score"] = round(z["score"] + 1.0, 1)
                    z["tags"].append("RSI-Div")
                elif stoch_now >= 75.0 and "Stoch-OB" not in z["tags"]:
                    z["score"] = round(z["score"] + 1.0, 1)
                    z["tags"].append("Stoch-OB")

            # Episode-20: High-conviction (>=9.0) setups unlock 3:1 + 75m Trailing SL
            if z["score"] >= 9.0:
                target = round(entry + (3.0 * risk_ps), 2) if z["type"] == "DEMAND" else round(entry - (3.0 * risk_ps), 2)
                if "Trail-75m-3R" not in z["tags"]:
                    z["tags"].append("Trail-75m-3R")

            # Episode-8 & Episode-13 Target Clearance Check
            d_ema20 = float(df_daily["ema20"].iloc[-1])
            d_ema20_prev = float(df_daily["ema20"].iloc[-4]) if len(df_daily) >= 4 else d_ema20
            d_cmp = float(df_daily["Close"].iloc[-1])
            daily_ema_blocks = False
            if z["type"] == "DEMAND" and d_cmp < d_ema20 and d_ema20 < d_ema20_prev and (entry < d_ema20 < target):
                daily_ema_blocks = True
            elif z["type"] == "SUPPLY" and d_cmp > d_ema20 and d_ema20 > d_ema20_prev and (target < d_ema20 < entry):
                daily_ema_blocks = True

            if not force and (
                daily_ema_blocks
                or has_opposing_obstacle(ltf_zones, z["type"], entry, target)
                or has_opposing_obstacle(itf_zones, z["type"], entry, target)
            ):
                continue

            if not force and z["score"] < MIN_GTF_SCORE:
                continue

            # Proximity check: CMP within 1.5% of Entry
            dist_pct = abs(cmp - entry) / cmp * 100
            if not force and dist_pct > 1.5:
                continue

            # Episode-10: Capital-Aware Position Sizing (Rs 1,000 SL cap & Rs 30,000 Max Capital)
            qty_by_risk = max(1, int(RISK_PER_TRADE_INR // risk_ps))
            qty_by_cap = max(1, int(MAX_CAPITAL_INR // entry))
            qty = min(qty_by_risk, qty_by_cap)
            cap_used = round(qty * entry, 0)
            actual_risk = round(qty * risk_ps, 0)

            results.append({
                "symbol": clean_sym,
                "cmp": round(cmp, 2),
                "side": z["type"],
                "entry": entry,
                "sl": sl,
                "target": target,
                "qty": qty,
                "cap_used": int(cap_used),
                "actual_risk": int(actual_risk),
                "score": z["score"],
                "tags": z["tags"],
                "itf_trend": itf_trend,
                "curve_bias": curve_bias,
                "dist_pct": round(dist_pct, 2),
                "htf_supported": htf_supported,
            })

    except Exception as e:
        print(f"[GTF] Error scanning {symbol}: {e}")

    results.sort(key=lambda x: (x["htf_supported"], x["score"], -x["dist_pct"]), reverse=True)
    return results


try:
    from scripts.gtf_chart_helper import send_gtf_chart_alert
except ImportError:
    from gtf_chart_helper import send_gtf_chart_alert

def send_telegram(text: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print(text)
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "Markdown"}, timeout=10)
    except Exception as e:
        print(f"[GTF] Telegram send failed: {e}")


def format_alert(item: dict, spread_text: str) -> str:
    side_label = "LONG (DEMAND ZONE)" if item["side"] == "DEMAND" else "SHORT (SUPPLY ZONE | Intraday/Spread Only)"
    tags_str = ", ".join(item["tags"])
    rr_label = "3:1 (Trail 75m)" if "Trail-75m-3R" in item["tags"] else "2:1"
    return (
        f"🎯 *GTF MASTER DESK ALERT — {item['symbol']}*\n"
        f"• *Setup:* {side_label}\n"
        f"• *GTF Score:* `{item['score']}/14` ({tags_str})\n"
        f"• *Top-Down:* 75m Trend `{item['itf_trend']}` | Daily Curve `{item['curve_bias']}`\n"
        f"• *CMP:* `₹{item['cmp']}` (`{item['dist_pct']}%` from Entry)\n"
        f"• *Entry:* `₹{item['entry']}` | *SL:* `₹{item['sl']}` | *Target ({rr_label}):* `₹{item['target']}`\n"
        f"• *Cash Equity Size:* `{item['qty']} qty` (Capital `₹{item['cap_used']}` | Max SL `₹{item['actual_risk']}`)\n"
        f"• *F&O Spread (≤₹30k):* `{spread_text}`"
    )


def run_gtf_scan(target_symbol: str = None):
    sector_cache = {}
    if target_symbol:
        sym = target_symbol if target_symbol.endswith(".NS") else f"{target_symbol.upper()}.NS"
        hits = analyze_single_symbol(sym, sector_cache, force=True)
        if not hits:
            return f"ℹ️ No fresh GTF zone found on `{target_symbol.upper()}` right now."
        best = hits[0]
        spread_txt = fetch_nse_option_spread(best["symbol"], best["side"], best["cmp"])
        return format_alert(best, spread_txt)

    state = load_state()
    if state["count"] >= MAX_DAILY_ALERTS:
        print(f"[GTF] Daily sniper cap ({MAX_DAILY_ALERTS}) already reached today.")
        return ""

    target_sym = os.getenv("GTF_TARGET_SYMBOL", "").strip().upper()

    if target_sym:

        norm_sym = target_sym if target_sym.endswith(".NS") or target_sym.startswith("^") else f"{target_sym}.NS"

        symbols = [norm_sym]

    else:

        symbols = load_symbols()
    candidates = []
    for sym in symbols:
        hits = analyze_single_symbol(sym, sector_cache, force=False)
        for h in hits:
            dedup_key = f"{h['symbol']}_{h['side']}_{h['entry']}"
            if target_sym or dedup_key not in state["sent_keys"]:
                candidates.append(h)

    candidates.sort(key=lambda x: (x["htf_supported"], x["score"], -x["dist_pct"]), reverse=True)

    sent_now = 0
    for item in candidates:
        if state["count"] >= MAX_DAILY_ALERTS:
            break
        spread_txt = fetch_nse_option_spread(item["symbol"], item["side"], item["cmp"])
        msg = format_alert(item, spread_txt)
        send_gtf_chart_alert(msg, symbol=item.get("symbol", ""), prices=item.get("closes") or item.get("prices"), entry=item.get("entry"), sl=item.get("sl"), target=item.get("target"))
        dedup_key = f"{item['symbol']}_{item['side']}_{item['entry']}"
        state["sent_keys"].append(dedup_key)
        state["count"] += 1
        sent_now += 1
        time.sleep(0.5)

    if target_sym and sent_now == 0:

        send_telegram(f"Agent-GTF ({target_sym}): No active Demand/Supply setup met score >= 6.0 right now.")

    save_state(state)
    print(f"[GTF] Scan complete. Candidates: {len(candidates)} | Sent: {sent_now}")
    return f"GTF Scan complete. Sent {sent_now} alerts."



# GTF_MANUAL_STATUS_PATCH_V2
try:
    _event = os.getenv("GITHUB_EVENT_NAME", "")
    _sym = (os.getenv("GTF_TARGET_SYMBOL") or "").strip()
    if (_event == "workflow_dispatch" or _sym) and globals().get("sent_now", 0) == 0:
        _lbl = _sym if _sym else "Full NSE F&O Universe"
        send_telegram(f"✅ *Agent-GTF Scan Complete ({_lbl})*\n• Status: 0 setups met score ≥ 6.0 near CMP right now.")
except Exception as _e:
    print(f"[GTF] Status notify skipped: {_e}")
if __name__ == "__main__":
    import sys
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    out = run_gtf_scan(arg)
    if out:
        print(out)





