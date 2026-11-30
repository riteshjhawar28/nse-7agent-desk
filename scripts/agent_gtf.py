import os
import io
import csv
import json
import time
import calendar
import requests
import pandas as pd
import numpy as np
import yfinance as yf
import mplfinance as mpf
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from datetime import datetime, date, timezone, timedelta

try:
    from nsepython import nse_optionchain_scrapper, fnolist
    NSEPYTHON_AVAILABLE = True
except Exception:
    NSEPYTHON_AVAILABLE = False

IST = timezone(timedelta(hours=5, minutes=30))

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
RISK_PER_TRADE_INR = float(os.getenv("RISK_PER_TRADE_INR", "1000"))
MAX_CAPITAL_INR = float(os.getenv("MAX_CAPITAL_INR", "30000"))

STATE_FILE = "gtf_alerted_zones.json"
ACTIVE_TRADES_FILE = "gtf_active_trades.json"
JOURNAL_FILE = "gtf_trade_journal.csv"
EOD_SUMMARY_STATE = "gtf_eod_sent.json"

SECTOR_MAP = {
    "HDFCBANK": "^NSEBANK", "ICICIBANK": "^NSEBANK", "SBIN": "^NSEBANK",
    "AXISBANK": "^NSEBANK", "KOTAKBANK": "^NSEBANK", "INDUSINDBK": "^NSEBANK",
    "BANKBARODA": "^NSEBANK", "PNB": "^NSEBANK", "FEDERALBNK": "^NSEBANK",
    "IDFCFIRSTB": "^NSEBANK", "AUBANK": "^NSEBANK", "BANDHANBNK": "^NSEBANK",
    "INFY": "^CNXIT", "TCS": "^CNXIT", "WIPRO": "^CNXIT", "HCLTECH": "^CNXIT",
    "TECHM": "^CNXIT", "LTIM": "^CNXIT", "PERSISTENT": "^CNXIT", "COFORGE": "^CNXIT",
    "MPHASIS": "^CNXIT", "KPITTECH": "^CNXIT",
    "MARUTI": "^CNXAUTO", "TATAMOTORS": "^CNXAUTO", "M&M": "^CNXAUTO",
    "BAJAJ-AUTO": "^CNXAUTO", "EICHERMOT": "^CNXAUTO", "HEROMOTOCO": "^CNXAUTO",
    "TVSMOTOR": "^CNXAUTO", "ASHOKLEY": "^CNXAUTO", "BHARATFORG": "^CNXAUTO",
    "TATASTEEL": "^CNXMETAL", "HINDALCO": "^CNXMETAL", "JSWSTEEL": "^CNXMETAL",
    "VEDL": "^CNXMETAL", "NMDC": "^CNXMETAL", "SAIL": "^CNXMETAL", "NATIONALUM": "^CNXMETAL",
    "JINDALSTEL": "^CNXMETAL", "APLAPOLLO": "^CNXMETAL", "HINDZINC": "^CNXMETAL",
    "SUNPHARMA": "^CNXPHARMA", "CIPLA": "^CNXPHARMA", "DRREDDY": "^CNXPHARMA",
    "DIVISLAB": "^CNXPHARMA", "LUPIN": "^CNXPHARMA", "AUROPHARMA": "^CNXPHARMA",
    "BIOCON": "^CNXPHARMA", "ZYDUSLIFE": "^CNXPHARMA", "TORNTPHARM": "^CNXPHARMA",
    "ITC": "^CNXFMCG", "HINDUNILVR": "^CNXFMCG", "NESTLEIND": "^CNXFMCG",
    "BRITANNIA": "^CNXFMCG", "TATACONSUM": "^CNXFMCG", "DABUR": "^CNXFMCG",
    "MARICO": "^CNXFMCG", "COLPAL": "^CNXFMCG", "GODREJCP": "^CNXFMCG", "VBL": "^CNXFMCG",
    "RELIANCE": "^CNXENERGY", "NTPC": "^CNXENERGY", "POWERGRID": "^CNXENERGY",
    "ONGC": "^CNXENERGY", "BPCL": "^CNXENERGY", "TATAPOWER": "^CNXENERGY",
    "IOC": "^CNXENERGY", "HINDPETRO": "^CNXENERGY", "GAIL": "^CNXENERGY",
    "DLF": "^CNXREALTY", "GODREJPROP": "^CNXREALTY", "OBEROIRLTY": "^CNXREALTY",
    "PHOENIXLTD": "^CNXREALTY", "PRESTIGE": "^CNXREALTY", "LODHA": "^CNXREALTY"
}

FALLBACK_FNO_SYMBOLS = [
    "RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "AXISBANK",
    "KOTAKBANK", "LT", "BAJFINANCE", "MARUTI", "TATAMOTORS", "M&M",
    "SUNPHARMA", "APOLLOHOSP", "TATASTEEL", "HINDALCO", "JSWSTEEL",
    "NTPC", "POWERGRID", "BEL", "HAL", "TRENT", "BHARTIARTL", "ADANIENT",
    "DLF", "ITC", "HINDUNILVR", "WIPRO", "HCLTECH", "BAJAJ-AUTO", "CIPLA"
]


def load_full_fno_universe() -> list[str]:
    raw_symbols = []
    for candidate_file in ("fno_symbols.json", "symbols.json", "fno_symbols.txt", "fno_list.txt"):
        if os.path.exists(candidate_file):
            try:
                with open(candidate_file, "r") as f:
                    if candidate_file.endswith(".json"):
                        data = json.load(f)
                        raw_symbols = data if isinstance(data, list) else data.get("symbols", [])
                    else:
                        raw_symbols = [line.strip() for line in f if line.strip()]
                if raw_symbols:
                    break
            except Exception:
                pass

    if not raw_symbols and NSEPYTHON_AVAILABLE:
        try:
            raw_symbols = fnolist()
        except Exception:
            raw_symbols = []

    if not raw_symbols:
        raw_symbols = FALLBACK_FNO_SYMBOLS

    ban_set = fetch_nse_fo_ban_list()
    excluded = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"} | ban_set

    cleaned = []
    seen = set()
    for s in raw_symbols:
        sym = str(s).replace(".NS", "").strip().upper()
        if sym and sym not in excluded and sym not in seen:
            seen.add(sym)
            cleaned.append(sym)
    return cleaned


def fetch_nse_fo_ban_list() -> set[str]:
    try:
        url = "https://nsearchives.nseindia.com/content/fo/fo_secban.csv"
        headers = {"User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code == 200:
            banned = set()
            for line in resp.text.splitlines()[1:]:
                parts = [p.strip().upper() for p in line.split(",") if p.strip()]
                if len(parts) >= 2:
                    banned.add(parts[1])
            return banned
    except Exception:
        pass
    return set()


def get_last_tuesday_expiry(ref_date: date | None = None) -> str:
    d = ref_date or datetime.now(IST).date()
    year, month = d.year, d.month
    last_day = calendar.monthrange(year, month)[1]
    dt = date(year, month, last_day)
    while dt.weekday() != 1:
        dt -= timedelta(days=1)
    if dt < d:
        month += 1
        if month > 12:
            month = 1
            year += 1
        last_day = calendar.monthrange(year, month)[1]
        dt = date(year, month, last_day)
        while dt.weekday() != 1:
            dt -= timedelta(days=1)
    return dt.strftime("%d-%b-%Y")


def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def save_json(path: str, data) -> None:
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def append_journal(row: dict) -> None:
    file_exists = os.path.exists(JOURNAL_FILE)
    fieldnames = [
        "date", "time_ist", "symbol", "side", "pattern", "score",
        "entry", "sl", "target", "qty", "status", "pnl_inr"
    ]
    with open(JOURNAL_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


def send_telegram_alert(caption: str, chart_buf: io.BytesIO | None = None) -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[GTF AGENT] Telegram credentials missing:\n", caption)
        return

    try:
        if chart_buf is not None:
            chart_buf.seek(0)
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
            files = {"photo": ("gtf_setup.png", chart_buf, "image/png")}
            data = {
                "chat_id": TELEGRAM_CHAT_ID,
                "caption": caption[:1020],
                "parse_mode": "HTML"
            }
            resp = requests.post(url, data=data, files=files, timeout=20)
            if resp.status_code == 200:
                return

        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": caption,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }
        requests.post(url, json=payload, timeout=15)
    except Exception as e:
        print(f"[GTF AGENT] Telegram delivery error: {e}")


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    rng = (df["High"] - df["Low"]).replace(0, np.nan)
    body = (df["Close"] - df["Open"]).abs()
    df["body_pct"] = (body / rng).fillna(0)
    df["is_green"] = df["Close"] > df["Open"]
    df["is_red"] = df["Close"] < df["Open"]
    df["body_size"] = body
    tr = pd.concat([
        (df["High"] - df["Low"]),
        (df["High"] - df["Close"].shift(1)).abs(),
        (df["Low"] - df["Close"].shift(1)).abs()
    ], axis=1).max(axis=1)
    df["atr14"] = tr.rolling(14).mean().bfill().fillna(rng)
    df["is_exciting"] = (df["body_pct"] > 0.50) & (df["body_size"] >= 0.85 * df["atr14"])
    df["is_base"] = ~df["is_exciting"]

    df["ema20"] = df["Close"].ewm(span=20, adjust=False).mean()
    df["ema50"] = df["Close"].ewm(span=50, adjust=False).mean()
    df["sma50"] = df["Close"].rolling(50).mean()

    delta = df["Close"].diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi"] = (100 - (100 / (1 + rs))).fillna(50)

    low14 = df["Low"].rolling(14).min()
    high14 = df["High"].rolling(14).max()
    df["stoch_k"] = (((df["Close"] - low14) / (high14 - low14).replace(0, np.nan)) * 100).fillna(50)
    df["stoch_d"] = df["stoch_k"].rolling(3).mean().fillna(50)
    return df


def resample_to_75m(df_15m: pd.DataFrame) -> pd.DataFrame:
    df = df_15m.copy()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC").tz_convert(IST)
    else:
        df.index = df.index.tz_convert(IST)

    df_75 = df.resample("75min", offset="15min").agg({
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
        "Volume": "sum"
    }).dropna()
    return add_indicators(df_75)


def get_itf_trend(df_itf: pd.DataFrame) -> str:
    if len(df_itf) < 58:
        return "SIDEWAYS"
    sma_now = df_itf["sma50"].iloc[-1]
    sma_7_back = df_itf["sma50"].iloc[-8]
    price_now = df_itf["Close"].iloc[-1]
    if pd.isna(sma_now) or pd.isna(sma_7_back) or price_now == 0:
        return "SIDEWAYS"

    pct_slope = ((sma_now - sma_7_back) / price_now) * 100
    if pct_slope > 0.12:
        return "UP"
    elif pct_slope < -0.12:
        return "DOWN"
    return "SIDEWAYS"


def detect_gtf_zones(df: pd.DataFrame, max_base: int = 5, lookback: int = 120) -> list:
    raw_zones = []
    sub = df.tail(lookback).copy()
    n = len(sub)
    if n < 20:
        return raw_zones

    i = 1
    while i < n - 1:
        if not sub["is_exciting"].iloc[i]:
            i += 1
            continue

        leg_in = sub.iloc[i]
        b_start = i + 1
        b_end = b_start
        while b_end < n - 1 and sub["is_base"].iloc[b_end] and (b_end - b_start) < max_base:
            b_end += 1

        base_count = b_end - b_start
        if b_end >= n:
            i += 1
            continue

        leg_out = sub.iloc[b_end]
        if not leg_out["is_exciting"]:
            i = max(i + 1, b_end)
            continue

        # Episode-4: Support both standard (1-5 base candles) and 0-base explosive reversal pairs
        if base_count == 0:
            is_valid_zero_base = (
                (leg_in["is_red"] and leg_out["is_green"] and leg_out["Close"] > leg_in["High"])
                or (leg_in["is_green"] and leg_out["is_red"] and leg_out["Close"] < leg_in["Low"])
            )
            if not is_valid_zero_base:
                i += 1
                continue

        base_slice = sub.iloc[b_start:b_end] if base_count > 0 else sub.iloc[i:b_end + 1]
        post_slice = sub.iloc[b_end + 1:]

        if leg_out["is_green"] and leg_out["Close"] > max(leg_in["Open"], leg_in["Close"]):
            if leg_out["body_size"] < 0.9 * leg_in["body_size"]:
                i = max(i + 1, b_end)
                continue
            pattern = "DBR" if leg_in["is_red"] else "RBR"
            is_explosive = leg_out["body_size"] >= (1.8 * leg_out["atr14"])

            if base_count == 0:
                proximal = float(min(leg_in["Close"], leg_out["Open"]))
                distal = float(min(leg_in["Low"], leg_out["Low"]))
            else:
                # Episode-4/5: Wick-to-Wick proximal for narrow 1-base explosive zones; Body-to-Wick otherwise
                base_range = float(base_slice["High"].max() - base_slice["Low"].min())
                if base_count == 1 and is_explosive and base_range <= 0.85 * float(leg_out["atr14"]):
                    proximal = float(base_slice["High"].max())
                else:
                    proximal = float(base_slice[["Open", "Close"]].max().max())

                # Episode-4 Exceptional Marking: Reversal checks Leg-In+Base+Leg-Out; Continuous checks Base+Leg-Out
                if pattern == "DBR":
                    distal = float(min(base_slice["Low"].min(), leg_in["Low"], leg_out["Low"]))
                else:
                    distal = float(min(base_slice["Low"].min(), leg_out["Low"]))

            if proximal > distal:
                if len(post_slice) > 0 and post_slice["Low"].min() < distal:
                    i = max(i + 1, b_end)
                    continue
                touches = int((post_slice["Low"] <= proximal).sum()) if len(post_slice) > 0 else 0
                if touches == 0:
                    eff_base = max(1, base_count)
                    score, tags = score_zone(sub, b_end, eff_base, touches, proximal, distal, "DEMAND")
                    if base_count == 0:
                        tags.append("2-Candle")
                    if pattern == "DBR":
                        score = round(score + 0.5, 1)
                        tags.append("Reversal")
                    raw_zones.append({
                        "type": "DEMAND",
                        "pattern": pattern,
                        "proximal": round(proximal, 2),
                        "distal": round(distal, 2),
                        "touches": touches,
                        "base_count": base_count,
                        "score": score,
                        "tags": tags,
                        "end_idx": b_end,
                        "time": str(sub.index[b_end])
                    })

        elif leg_out["is_red"] and leg_out["Close"] < min(leg_in["Open"], leg_in["Close"]):
            if leg_out["body_size"] < 0.9 * leg_in["body_size"]:
                i = max(i + 1, b_end)
                continue
            pattern = "RBD" if leg_in["is_green"] else "DBD"
            is_explosive = leg_out["body_size"] >= (1.8 * leg_out["atr14"])

            if base_count == 0:
                proximal = float(max(leg_in["Close"], leg_out["Open"]))
                distal = float(max(leg_in["High"], leg_out["High"]))
            else:
                base_range = float(base_slice["High"].max() - base_slice["Low"].min())
                if base_count == 1 and is_explosive and base_range <= 0.85 * float(leg_out["atr14"]):
                    proximal = float(base_slice["Low"].min())
                else:
                    proximal = float(base_slice[["Open", "Close"]].min().min())

                if pattern == "RBD":
                    distal = float(max(base_slice["High"].max(), leg_in["High"], leg_out["High"]))
                else:
                    distal = float(max(base_slice["High"].max(), leg_out["High"]))

            if distal > proximal:
                if len(post_slice) > 0 and post_slice["High"].max() > distal:
                    i = max(i + 1, b_end)
                    continue
                touches = int((post_slice["High"] >= proximal).sum()) if len(post_slice) > 0 else 0
                if touches == 0:
                    eff_base = max(1, base_count)
                    score, tags = score_zone(sub, b_end, eff_base, touches, proximal, distal, "SUPPLY")
                    if base_count == 0:
                        tags.append("2-Candle")
                    if pattern == "RBD":
                        score = round(score + 0.5, 1)
                        tags.append("Reversal")
                    raw_zones.append({
                        "type": "SUPPLY",
                        "pattern": pattern,
                        "proximal": round(proximal, 2),
                        "distal": round(distal, 2),
                        "touches": touches,
                        "base_count": base_count,
                        "score": score,
                        "tags": tags,
                        "end_idx": b_end,
                        "time": str(sub.index[b_end])
                    })

        i = max(i + 1, b_end)

    return merge_lotl_zones(raw_zones)


def merge_lotl_zones(zones: list) -> list:
    if len(zones) < 2:
        return zones
    merged = []
    for z in zones:
        if not merged:
            merged.append(z)
            continue
        prev = merged[-1]
        if prev["type"] == z["type"] and z["end_idx"] - prev["end_idx"] <= 6:
            if z["type"] == "DEMAND" and z["distal"] <= prev["proximal"] * 1.003:
                prev["proximal"] = max(prev["proximal"], z["proximal"])
                prev["distal"] = min(prev["distal"], z["distal"])
                prev["pattern"] = f"{prev['pattern']}+{z['pattern']}(LOTL)"
                prev["score"] = max(prev["score"], z["score"])
                if "LOTL" not in prev["tags"]:
                    prev["tags"].append("LOTL")
                continue
            elif z["type"] == "SUPPLY" and z["distal"] >= prev["proximal"] * 0.997:
                prev["proximal"] = min(prev["proximal"], z["proximal"])
                prev["distal"] = max(prev["distal"], z["distal"])
                prev["pattern"] = f"{prev['pattern']}+{z['pattern']}(LOTL)"
                prev["score"] = max(prev["score"], z["score"])
                if "LOTL" not in prev["tags"]:
                    prev["tags"].append("LOTL")
                continue
        merged.append(z)
    return merged


def score_zone(
    df: pd.DataFrame, leg_out_idx: int, base_count: int, touches: int,
    proximal: float, distal: float, zone_type: str
) -> tuple[float, list]:
    tags = []
    freshness = 3.0 if touches == 0 else (1.5 if touches == 1 else 0.0)
    if touches == 0:
        tags.append("Fresh")

    strength = 1.0
    leg_out = df.iloc[leg_out_idx]
    prev_c = df.iloc[leg_out_idx - 1]
    has_gap = (leg_out["Low"] > prev_c["High"]) if zone_type == "DEMAND" else (leg_out["High"] < prev_c["Low"])
    has_2_exc = (
        leg_out_idx + 1 < len(df)
        and df["is_exciting"].iloc[leg_out_idx + 1]
        and df["is_green"].iloc[leg_out_idx + 1] == leg_out["is_green"]
    )
    is_explosive_single = leg_out["body_size"] >= (1.8 * leg_out["atr14"])
    if has_gap:
        strength = 2.0
        tags.append("ProGap")
    elif has_2_exc:
        strength = 2.0
        tags.append("2xExciting")
    elif is_explosive_single:
        strength = 2.0
        tags.append("ExplosiveLegOut")

    time_base = 2.0 if base_count <= 3 else (1.0 if base_count <= 5 else 0.0)

    low_z, high_z = min(proximal, distal), max(proximal, distal)
    ema_hit = (low_z <= leg_out["ema20"] <= high_z) or (low_z <= leg_out["ema50"] <= high_z)
    ema_pts = 1.0 if ema_hit else 0.0
    if ema_hit:
        tags.append("EMA")

    curr = df.iloc[-1]
    osc_pts = 0.0
    if zone_type == "DEMAND" and (curr["rsi"] <= 38 or (curr["stoch_k"] <= 25 and curr["stoch_k"] > curr["stoch_d"])):
        osc_pts = 1.0
        tags.append("RSI/Stoch")
    elif zone_type == "SUPPLY" and (curr["rsi"] >= 62 or (curr["stoch_k"] >= 75 and curr["stoch_k"] < curr["stoch_d"])):
        osc_pts = 1.0
        tags.append("RSI/Stoch")

    return round(freshness + strength + time_base + ema_pts + osc_pts, 1), tags


def check_sector_alignment(clean_sym: str, allowed_dir: str, sector_cache: dict) -> tuple[bool, bool]:
    """Episode-16 Sectoral Analysis: returns (is_aligned_plus2, is_blocked_by_opposing_sector)."""
    sector_map = {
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
    tickers_to_check = ["^NSEI"]
    sec_ticker = sector_map.get(clean_sym)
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
                zones_all = detect_gtf_zones(df_s15, lookback=100)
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



def get_nse_session():
    global _NSE_SESSION
    if _NSE_SESSION is not None:
        return _NSE_SESSION
    try:
        from curl_cffi import requests as cffi_req
        sess = cffi_req.Session(impersonate="chrome")
    except Exception:
        sess = requests.Session()
    sess.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.nseindia.com/option-chain"
    })
    try:
        sess.get("https://www.nseindia.com", timeout=8)
        sess.get("https://www.nseindia.com/option-chain", timeout=8)
    except Exception:
        pass
    _NSE_SESSION = sess
    return sess


def fetch_lot_sizes() -> dict:
    global _LOT_SIZE_CACHE
    if _LOT_SIZE_CACHE:
        return _LOT_SIZE_CACHE
    try:
        url = "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv"
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        if resp.status_code == 200:
            for line in resp.text.splitlines()[1:]:
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 3:
                    sym = parts[1].upper()
                    for val in parts[2:]:
                        if val.isdigit() and int(val) > 0:
                            _LOT_SIZE_CACHE[sym] = int(val)
                            break
    except Exception:
        pass
    return _LOT_SIZE_CACHE


def build_fno_spread_suggestion(clean_sym: str, cmp: float, side: str) -> str:
    expiry = get_last_tuesday_expiry()
    lot_map = fetch_lot_sizes()
    lot_size = lot_map.get(clean_sym, 0)

    try:
        sess = get_nse_session()
        url = f"https://www.nseindia.com/api/option-chain-equities?symbol={clean_sym}"
        resp = sess.get(url, timeout=8)
        if resp.status_code != 200:
            return f"🧾 <b>F&O Spread ({expiry}):</b> NIL"

        records = resp.json().get("records", {}).get("data", [])
        exp_rows = [r for r in records if r.get("expiryDate") == expiry]
        if not exp_rows:
            return f"🧾 <b>F&O Spread ({expiry}):</b> NIL"

        strikes = sorted({r["strikePrice"] for r in exp_rows})
        if not strikes:
            return f"🧾 <b>F&O Spread ({expiry}):</b> NIL"

        atm = min(strikes, key=lambda s: abs(s - cmp))
        idx = strikes.index(atm)

        def get_leg_ltp(strike_val: float, opt_type: str) -> float:
            for r in exp_rows:
                if r.get("strikePrice") == strike_val and opt_type in r:
                    ltp = float(r[opt_type].get("lastPrice") or 0)
                    if ltp <= 0:
                        bid = float(r[opt_type].get("bidprice") or 0)
                        ask = float(r[opt_type].get("askPrice") or 0)
                        if bid > 0 and ask > 0:
                            ltp = round((bid + ask) / 2, 2)
                    return ltp
            return 0.0

        if side == "DEMAND" and idx + 1 < len(strikes):
            otm = strikes[idx + 1]
            buy_ltp = get_leg_ltp(atm, "CE")
            sell_ltp = get_leg_ltp(otm, "CE")
            net_debit = round(buy_ltp - sell_ltp, 2)
            if buy_ltp > 0 and sell_ltp > 0 and net_debit > 0:
                total_cost = round(net_debit * lot_size, 0) if lot_size > 0 else 0
                if lot_size > 0 and total_cost <= MAX_CAPITAL_INR:
                    return (
                        f"🧾 <b>F&O Bull Call Spread ({expiry} | Lot {lot_size}):</b>\n"
                        f"   • BUY <b>{int(atm)} CE</b> @ ₹{buy_ltp:.2f} | SELL <b>{int(otm)} CE</b> @ ₹{sell_ltp:.2f}\n"
                        f"   • Net Debit: ₹{net_debit:.2f}/sh | Total Capital & Max Risk: <b>₹{int(total_cost)}</b>"
                    )
                elif lot_size == 0:
                    return (
                        f"🧾 <b>F&O Bull Call Spread ({expiry}):</b>\n"
                        f"   • BUY <b>{int(atm)} CE</b> @ ₹{buy_ltp:.2f} | SELL <b>{int(otm)} CE</b> @ ₹{sell_ltp:.2f} (Net Debit: ₹{net_debit:.2f}/sh)"
                    )

        elif side == "SUPPLY" and idx - 1 >= 0:
            otm = strikes[idx - 1]
            buy_ltp = get_leg_ltp(atm, "PE")
            sell_ltp = get_leg_ltp(otm, "PE")
            net_debit = round(buy_ltp - sell_ltp, 2)
            if buy_ltp > 0 and sell_ltp > 0 and net_debit > 0:
                total_cost = round(net_debit * lot_size, 0) if lot_size > 0 else 0
                if lot_size > 0 and total_cost <= MAX_CAPITAL_INR:
                    return (
                        f"🧾 <b>F&O Bear Put Spread ({expiry} | Lot {lot_size}):</b>\n"
                        f"   • BUY <b>{int(atm)} PE</b> @ ₹{buy_ltp:.2f} | SELL <b>{int(otm)} PE</b> @ ₹{sell_ltp:.2f}\n"
                        f"   • Net Debit: ₹{net_debit:.2f}/sh | Total Capital & Max Risk: <b>₹{int(total_cost)}</b>"
                    )
                elif lot_size == 0:
                    return (
                        f"🧾 <b>F&O Bear Put Spread ({expiry}):</b>\n"
                        f"   • BUY <b>{int(atm)} PE</b> @ ₹{buy_ltp:.2f} | SELL <b>{int(otm)} PE</b> @ ₹{sell_ltp:.2f} (Net Debit: ₹{net_debit:.2f}/sh)"
                    )
    except Exception:
        pass

    return f"🧾 <b>F&O Spread ({expiry}):</b> NIL"


def render_gtf_chart(
    df_15m: pd.DataFrame, clean_sym: str, zone: dict,
    entry: float, sl: float, target: float, itf_trend: str
) -> io.BytesIO:
    plot_df = df_15m.tail(75).copy()
    if plot_df.index.tz is not None:
        plot_df.index = plot_df.index.tz_convert(IST).tz_localize(None)

    mc = mpf.make_marketcolors(
        up="#26a69a", down="#ef5350",
        edge="inherit", wick="inherit", volume="in"
    )
    style = mpf.make_mpf_style(
        base_mpf_style="nightclouds",
        marketcolors=mc,
        gridstyle=":",
        gridcolor="#2a2e39",
        facecolor="#131722",
        figcolor="#131722"
    )

    apds = [
        mpf.make_addplot(plot_df["ema20"], color="#2962ff", width=1.1),
        mpf.make_addplot(plot_df["ema50"], color="#ff9800", width=1.3),
    ]
    hlines = dict(
        hlines=[entry, sl, target],
        colors=["#00e676", "#ff1744", "#00b0ff"],
        linestyle=["--", "-", "-."],
        linewidths=[1.4, 1.4, 1.4]
    )

    fig, axes = mpf.plot(
        plot_df,
        type="candle",
        style=style,
        addplot=apds,
        hlines=hlines,
        volume=True,
        figsize=(11, 6.2),
        returnfig=True,
        tight_layout=True
    )

    ax = axes[0]
    n_bars = len(plot_df)
    z_low = min(zone["proximal"], zone["distal"])
    z_height = abs(zone["proximal"] - zone["distal"])
    z_color = "#00e676" if zone["type"] == "DEMAND" else "#ff5252"

    rect = Rectangle(
        (max(0, n_bars - 35), z_low),
        35,
        z_height,
        linewidth=1.2,
        edgecolor=z_color,
        facecolor=z_color,
        alpha=0.22
    )
    ax.add_patch(rect)

    x_pos = n_bars - 1
    ax.text(x_pos, entry, f"  ENTRY ₹{entry:.2f}", color="#00e676", fontsize=8.5, fontweight="bold", va="center")
    ax.text(x_pos, sl, f"  SL ₹{sl:.2f}", color="#ff1744", fontsize=8.5, fontweight="bold", va="center")
    ax.text(x_pos, target, f"  TGT (2:1) ₹{target:.2f}", color="#00b0ff", fontsize=8.5, fontweight="bold", va="center")
    ax.text(
        max(1, n_bars - 34),
        z_low + (z_height / 2),
        f"GTF {zone['type']} ({zone['pattern']}) | Prox ₹{zone['proximal']} - Dist ₹{zone['distal']}",
        color="#ffffff",
        fontsize=8,
        fontweight="bold",
        va="center"
    )

    ax.set_title(
        f"Trade from GTF Agent | {clean_sym} (15m) | Score: {zone['score']}/7 | 75m Trend: {itf_trend}",
        color="#ffffff",
        fontsize=11.5,
        fontweight="bold",
        pad=12
    )

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="#131722")
    plt.close(fig)
    buf.seek(0)
    return buf


def get_htf_curve(df_daily: pd.DataFrame, cmp: float) -> tuple[str, str]:
    daily_zones = detect_gtf_zones(df_daily, max_base=5, lookback=180)
    dzs = [z for z in daily_zones if z["type"] == "DEMAND" and z["proximal"] <= cmp]
    szs = [z for z in daily_zones if z["type"] == "SUPPLY" and z["proximal"] >= cmp]

    if not dzs or not szs:
        return "EQUILIBRIUM", "Equilibrium (Follow 75m Trend)"

    nearest_dz = max(dzs, key=lambda z: z["proximal"])["proximal"]
    nearest_sz = min(szs, key=lambda z: z["proximal"])["proximal"]
    span = nearest_sz - nearest_dz
    if span <= 0:
        return "EQUILIBRIUM", "Equilibrium"

    pos = (cmp - nearest_dz) / span
    if pos <= 0.333:
        return "BUY", f"Low on Curve ({pos*100:.0f}%)"
    elif pos >= 0.667:
        return "SELL", f"High on Curve ({pos*100:.0f}%)"
    return "EQUILIBRIUM", f"Equilibrium ({pos*100:.0f}%)"


def update_active_trades_and_trail(latest_prices: dict, latest_dfs: dict, active_trades: dict) -> None:
    now_ist = datetime.now(IST)
    today_str = now_ist.strftime("%Y-%m-%d")

    for zone_id, trade in list(active_trades.items()):
        if trade.get("status") != "OPEN":
            continue
        sym = trade["symbol"]
        cmp = latest_prices.get(sym)
        if cmp is None:
            continue

        side = trade["side"]
        entry = trade["entry"]
        sl = trade["sl"]
        target = trade["target"]
        qty = trade["qty"]

        if side == "DEMAND":
            if cmp >= target:
                pnl = round((target - entry) * qty, 2)
                trade["status"] = "TARGET_HIT"
                trade["pnl_inr"] = pnl
                trade["closed_date"] = today_str
                send_telegram_alert(f"🎯 <b>GTF Agent — 2:1 TARGET HIT: {sym}</b>\nExit: ₹{target:.2f} | Est. P&L: +₹{pnl:.0f}")
                append_journal({**trade, "date": today_str, "time_ist": now_ist.strftime("%H:%M")})
                continue
            elif cmp <= sl:
                pnl = round((sl - entry) * qty, 2)
                trade["status"] = "SL_HIT"
                trade["pnl_inr"] = pnl
                trade["closed_date"] = today_str
                send_telegram_alert(f"🛑 <b>GTF Agent — STOP-LOSS HIT: {sym}</b>\nExit: ₹{sl:.2f} | Est. P&L: ₹{pnl:.0f}")
                append_journal({**trade, "date": today_str, "time_ist": now_ist.strftime("%H:%M")})
                continue

            df_15m = latest_dfs.get(sym)
            if df_15m is not None:
                new_zones = [z for z in detect_gtf_zones(df_15m, lookback=30) if z["type"] == "DEMAND"]
                for nz in new_zones:
                    new_trail_sl = round(nz["distal"] * 0.999, 2)
                    if new_trail_sl > sl and cmp > nz["proximal"]:
                        trade["sl"] = new_trail_sl
                        send_telegram_alert(
                            f"📈 <b>GTF Trailing SL Updated: {sym}</b>\n"
                            f"New {nz['pattern']} formed → Trail SL moved from ₹{sl:.2f} to <b>₹{new_trail_sl:.2f}</b>"
                        )
                        break

        elif side == "SUPPLY":
            if cmp <= target:
                pnl = round((entry - target) * qty, 2)
                trade["status"] = "TARGET_HIT"
                trade["pnl_inr"] = pnl
                trade["closed_date"] = today_str
                send_telegram_alert(f"🎯 <b>GTF Agent — 2:1 TARGET HIT: {sym}</b>\nExit: ₹{target:.2f} | Est. P&L: +₹{pnl:.0f}")
                append_journal({**trade, "date": today_str, "time_ist": now_ist.strftime("%H:%M")})
                continue
            elif cmp >= sl:
                pnl = round((entry - sl) * qty, 2)
                trade["status"] = "SL_HIT"
                trade["pnl_inr"] = pnl
                trade["closed_date"] = today_str
                send_telegram_alert(f"🛑 <b>GTF Agent — STOP-LOSS HIT: {sym}</b>\nExit: ₹{sl:.2f} | Est. P&L: ₹{pnl:.0f}")
                append_journal({**trade, "date": today_str, "time_ist": now_ist.strftime("%H:%M")})
                continue

            df_15m = latest_dfs.get(sym)
            if df_15m is not None:
                new_zones = [z for z in detect_gtf_zones(df_15m, lookback=30) if z["type"] == "SUPPLY"]
                for nz in new_zones:
                    new_trail_sl = round(nz["distal"] * 1.001, 2)
                    if new_trail_sl < sl and cmp < nz["proximal"]:
                        trade["sl"] = new_trail_sl
                        send_telegram_alert(
                            f"📉 <b>GTF Trailing SL Updated: {sym}</b>\n"
                            f"New {nz['pattern']} formed → Trail SL moved from ₹{sl:.2f} to <b>₹{new_trail_sl:.2f}</b>"
                        )
                        break


def send_daily_eod_summary(active_trades: dict, eod_watchlist: list[str]) -> None:
    now_ist = datetime.now(IST)
    today_str = now_ist.strftime("%Y-%m-%d")
    eod_state = load_json(EOD_SUMMARY_STATE, {})
    if eod_state.get("last_sent_date") == today_str:
        return

    todays_trades = [t for t in active_trades.values() if t.get("opened_date") == today_str]
    closed_today = [t for t in active_trades.values() if t.get("closed_date") == today_str]
    open_trades = [t for t in active_trades.values() if t.get("status") == "OPEN"]

    wins = sum(1 for t in closed_today if t.get("status") == "TARGET_HIT")
    losses = sum(1 for t in closed_today if t.get("status") == "SL_HIT")
    net_pnl = sum(float(t.get("pnl_inr", 0)) for t in closed_today)

    watchlist_str = "\n".join(eod_watchlist[:8]) if eod_watchlist else "• No ≥6.0 fresh closing zones queued"

    summary_msg = (
        f"📊 <b>GTF Agent — End-of-Day Summary ({today_str})</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🔔 <b>New GTF Alerts Today:</b> {len(todays_trades)}\n"
        f"✅ <b>Targets Hit (2:1):</b> {wins} | 🛑 <b>SL Hit:</b> {losses}\n"
        f"📂 <b>Still Open (Carrying/Trailing):</b> {len(open_trades)}\n"
        f"💰 <b>Realized Est. P&L:</b> {'+' if net_pnl >= 0 else ''}₹{net_pnl:.0f}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🌅 <b>Tomorrow 9:15 AM Fresh Watchlist (Score ≥6):</b>\n"
        f"{watchlist_str}"
    )
    send_telegram_alert(summary_msg)
    eod_state["last_sent_date"] = today_str
    save_json(EOD_SUMMARY_STATE, eod_state)


def analyze_single_symbol(
    clean_sym: str, alerted_state: dict, sector_cache: dict,
    latest_prices: dict | None = None, latest_dfs: dict | None = None,
    eod_watchlist: list | None = None, force: bool = False
) -> list:
    ticker = f"{clean_sym}.NS"
    results = []

    try:
        df_daily = yf.download(ticker, period="1y", interval="1d", progress=False, auto_adjust=True)
        df_15m = yf.download(ticker, period="30d", interval="15m", progress=False, auto_adjust=True)
        if df_daily.empty or df_15m.empty or len(df_15m) < 60:
            return results

        if isinstance(df_daily.columns, pd.MultiIndex):
            df_daily.columns = df_daily.columns.get_level_values(0)
        if isinstance(df_15m.columns, pd.MultiIndex):
            df_15m.columns = df_15m.columns.get_level_values(0)

        df_daily = add_indicators(df_daily)
        df_15m = add_indicators(df_15m)
        df_75m = resample_to_75m(df_15m)

        cmp = float(df_15m["Close"].iloc[-1])
        if latest_prices is not None:
            latest_prices[clean_sym] = cmp
        if latest_dfs is not None:
            latest_dfs[clean_sym] = df_15m

        curve_bias, curve_desc = get_htf_curve(df_daily, cmp)
        itf_trend = get_itf_trend(df_75m)

        if curve_bias == "BUY":
            allowed_dir = "DEMAND"
        elif curve_bias == "SELL":
            allowed_dir = "SUPPLY"
        else:
            if itf_trend == "UP":
                allowed_dir = "DEMAND"
            elif itf_trend == "DOWN":
                allowed_dir = "SUPPLY"
            else:
                if not force:
                    return results
                allowed_dir = "BOTH"

        ltf_zones = detect_gtf_zones(df_15m, max_base=5, lookback=120)
        itf_zones = detect_gtf_zones(df_75m, max_base=5, lookback=80)
        sector_aligned, sector_blocked = (False, False)
        if allowed_dir in ("DEMAND", "SUPPLY"):
            sector_aligned, sector_blocked = check_sector_alignment(clean_sym, allowed_dir, sector_cache)
        if not force and sector_blocked:
            return results

        for z in ltf_zones:
            if allowed_dir != "BOTH" and z["type"] != allowed_dir:
                continue

            if sector_aligned and "Sector-Aligned" not in z["tags"]:
                z["score"] = round(z["score"] + 2.0, 1)
                z["tags"].append("Sector-Aligned")

            # Episode-5 HTF Confluence: +1.5 pts if 15m zone sits inside a fresh 75m zone of same direction
            htf_supported = any(
                iz["type"] == z["type"]
                and min(iz["proximal"], iz["distal"]) <= z["proximal"] <= max(iz["proximal"], iz["distal"])
                for iz in itf_zones
            )
            if htf_supported and "75m-Zone" not in z["tags"]:
                z["score"] = round(z["score"] + 1.5, 1)
                z["tags"].append("75m-Zone")

            if z["score"] < 6.0:
                continue

            prox, dist = z["proximal"], z["distal"]
            zone_id = f"{clean_sym}_{z['type']}_{z['pattern']}_{prox}_{dist}"

            if eod_watchlist is not None and z["score"] >= 6.0 and z["touches"] == 0:
                dist_pct = abs(cmp - prox) / cmp * 100
                if 0.4 < dist_pct <= 1.8:
                    eod_watchlist.append(
                        f"• <b>{clean_sym}</b> ({z['type']} {z['pattern']} | Score {z['score']}/7 | Prox ₹{prox})"
                    )

            if not force and zone_id in alerted_state:
                continue

            if z["type"] == "DEMAND":
                in_window = (dist <= cmp <= prox * 1.006)
                entry = round(prox * 1.0005, 2)
                sl = round(dist * 0.999, 2)
                risk_ps = entry - sl
                if risk_ps <= 0:
                    continue
                target = round(entry + (2.0 * risk_ps), 2)
                side_label = "LONG (DEMAND ZONE)"
            else:
                in_window = (prox * 0.994 <= cmp <= dist)
                entry = round(prox * 0.9995, 2)
                sl = round(dist * 1.001, 2)
                risk_ps = sl - entry
                if risk_ps <= 0:
                    continue
                target = round(entry - (2.0 * risk_ps), 2)
                side_label = "SHORT (SUPPLY ZONE)"

            if not force and not in_window:
                continue

            # Episode-2 Arrival Pressure Check: skip if price crashes into zone on a massive opposing exciting candle
            curr_bar = df_15m.iloc[-1]
            heavy_arrival = curr_bar["body_size"] >= (1.8 * curr_bar["atr14"])
            if not force and z["type"] == "DEMAND" and curr_bar["is_red"] and heavy_arrival:
                continue
            if not force and z["type"] == "SUPPLY" and curr_bar["is_green"] and heavy_arrival:
                continue

            qty = max(1, int(RISK_PER_TRADE_INR // risk_ps))
            entry_type = (
                "Type 1 (Set & Forget Limit)"
                if z["score"] >= 7.0
                else "Type 2/3 (Confirmation Close)"
            )
            spread_line = build_fno_spread_suggestion(clean_sym, cmp, z["type"])
            tags_str = ", ".join(z["tags"]) if z["tags"] else "Standard"

            caption = (
                f"🚨 <b>Trade from GTF Agent</b>\n"
                f"📌 <b>{clean_sym}</b> — <b>{side_label}</b>\n"
                f"💰 <b>CMP:</b> ₹{cmp:.2f} | <b>Score:</b> {z['score']}/7 ({tags_str})\n"
                f"📐 <b>Pattern:</b> {z['pattern']} (15m) | <b>Entry Mode:</b> {entry_type}\n"
                f"🧭 <b>1D Curve:</b> {curve_desc} | <b>75m Trend:</b> {itf_trend}\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"🟢 <b>Entry:</b> ₹{entry:.2f} (Proximal: ₹{prox:.2f})\n"
                f"🛑 <b>Stop-Loss:</b> ₹{sl:.2f} (Distal: ₹{dist:.2f})\n"
                f"🎯 <b>Target (2:1):</b> ₹{target:.2f}\n"
                f"⚖️ <b>Equity Qty (₹{int(RISK_PER_TRADE_INR)} SL):</b> {qty} sh (Risk: ₹{risk_ps:.2f}/sh)\n"
                f"{spread_line}"
            )

            chart_buf = render_gtf_chart(df_15m, clean_sym, z, entry, sl, target, itf_trend)
            trade_meta = {
                "symbol": clean_sym,
                "side": z["type"],
                "pattern": z["pattern"],
                "score": z["score"],
                "entry": entry,
                "sl": sl,
                "target": target,
                "qty": qty,
                "status": "OPEN",
                "opened_date": datetime.now(IST).strftime("%Y-%m-%d"),
                "pnl_inr": 0.0
            }
            results.append((zone_id, caption, chart_buf, trade_meta))

    except Exception as e:
        print(f"[GTF AGENT] Error analyzing {clean_sym}: {e}")

    return results


def run_gtf_agent(symbols: list[str] | None = None):
    now_ist = datetime.now(IST)
    watchlist = symbols or load_full_fno_universe()
    print(f"[{now_ist.strftime('%Y-%m-%d %H:%M:%S IST')}] Running GTF Agent across {len(watchlist)} F&O stocks...")

    alerted_state = load_json(STATE_FILE, {})
    active_trades = load_json(ACTIVE_TRADES_FILE, {})
    sector_cache = {}
    latest_prices = {}
    latest_dfs = {}
    eod_watchlist = []
    sent_count = 0

    for sym in watchlist:
        clean_sym = sym.replace(".NS", "").strip().upper()
        matches = analyze_single_symbol(
            clean_sym, alerted_state, sector_cache,
            latest_prices=latest_prices,
            latest_dfs=latest_dfs,
            eod_watchlist=eod_watchlist,
            force=False
        )
        for zone_id, caption, chart_buf, trade_meta in matches:
            send_telegram_alert(caption, chart_buf)
            alerted_state[zone_id] = now_ist.isoformat()
            active_trades[zone_id] = trade_meta
            sent_count += 1
        time.sleep(0.15)

    update_active_trades_and_trail(latest_prices, latest_dfs, active_trades)

    save_json(STATE_FILE, alerted_state)
    save_json(ACTIVE_TRADES_FILE, active_trades)

    if now_ist.hour == 15 and now_ist.minute >= 35:
        send_daily_eod_summary(active_trades, eod_watchlist)

    print(f"[GTF AGENT] Finished. New trades sent: {sent_count}")


if __name__ == "__main__":
    run_gtf_agent()
