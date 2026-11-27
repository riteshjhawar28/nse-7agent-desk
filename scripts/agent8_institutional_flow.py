import os, json, logging, requests
from datetime import datetime
import pandas as pd
import yfinance as yf
from nsepython import nse_fiidii
from send_alert import send_telegram

logging.getLogger("root").setLevel(logging.ERROR)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

STATE_FILE = "state/inst_alerted_today.json"

def get_nse_session() -> requests.Session:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.nseindia.com/market-data/large-deals",
    }
    s = requests.Session()
    s.headers.update(headers)
    try:
        s.get("https://www.nseindia.com", timeout=8)
    except Exception:
        pass
    return s

def fetch_live_large_deals(s: requests.Session) -> list[dict]:
    """Pulls live Block Deals, Bulk Deals, and Short Deals from NSE Large Deals API."""
    found = []
    for url in [
        "https://www.nseindia.com/api/block-deal",
        "https://www.nseindia.com/api/snapshot-capital-market-largedeal",
    ]:
        try:
            r = s.get(url, timeout=8)
            if r.status_code != 200:
                continue
            payload = r.json()
            rows = payload.get("data", []) if isinstance(payload, dict) else []
            for row in rows:
                sym = row.get("symbol") or row.get("SYMBOL")
                qty = float(row.get("totalTradedVolume") or row.get("qty") or row.get("quantity") or 0)
                px = float(row.get("lastPrice") or row.get("watp") or row.get("tradePrice") or 0)
                val_cr = round((qty * px) / 1e7, 2) if qty and px else round(float(row.get("totalTradedValue", 0)) / 1e7, 2)
                client = row.get("clientName") or "Institutional Block"
                side = row.get("buySell") or ("BUY" if float(row.get("pChange", 0) or 0) >= 0 else "SELL")
                if sym and val_cr >= 5.0:
                    found.append({"symbol": sym, "side": side, "val_cr": val_cr, "px": round(px, 2), "client": client})
        except Exception:
            continue
    return found

def hunt_big_investor_footprints(min_vol_x: float = 2.5, min_candle_cr: float = 10.0) -> list[dict]:
    """Scans all 212 F&O stocks for live institutional block-sized 15m candles (>= 2.5x vol & >= ₹10 Cr turnover)."""
    with open("state/watchlist.json", encoding="utf-8") as f:
        symbols = json.load(f)

    df_all = yf.download([f"{s}.NS" for s in symbols], period="2d", interval="15m", group_by="ticker", progress=False, threads=True)
    if df_all is None or df_all.empty:
        return []

    avail = set(df_all.columns.get_level_values(0)) if isinstance(df_all.columns, pd.MultiIndex) else set()
    hits = []

    for sym in symbols:
        tkr = f"{sym}.NS"
        if tkr not in avail:
            continue
        df = df_all[tkr].dropna(subset=["Open", "High", "Low", "Close", "Volume"])
        if len(df) < 20:
            continue

        avg_vol = float(df["Volume"].iloc[-20:-1].mean())
        last = df.iloc[-1]
        last_vol = float(last["Volume"])
        close_px = float(last["Close"])
        open_px = float(last["Open"])
        high_px = float(last["High"])
        low_px = float(last["Low"])

        vol_x = round(last_vol / max(avg_vol, 1.0), 2)
        turnover_cr = round((last_vol * close_px) / 1e7, 2)
        chg_pct = round(((close_px - open_px) / max(open_px, 1.0)) * 100, 2)
        rng = max(high_px - low_px, 0.01)
        close_pos = (close_px - low_px) / rng  # >0.70 = strong buying absorption, <0.30 = heavy distribution

        if vol_x >= min_vol_x and turnover_cr >= min_candle_cr and abs(chg_pct) >= 0.45:
            if chg_pct > 0 and close_pos >= 0.65:
                action = "INSTITUTIONAL ACCUMULATION (BUY)"
            elif chg_pct < 0 and close_pos <= 0.35:
                action = "INSTITUTIONAL DISTRIBUTION (SELL)"
            else:
                continue
            hits.append({
                "symbol": sym,
                "action": action,
                "ltp": round(close_px, 2),
                "chg_pct": chg_pct,
                "vol_x": vol_x,
                "turnover_cr": turnover_cr,
            })

    hits.sort(key=lambda x: x["turnover_cr"], reverse=True)
    return hits[:8]

def get_index_pcr(s: requests.Session, symbol: str = "NIFTY") -> str:
    try:
        r = s.get(f"https://www.nseindia.com/api/option-chain-indices?symbol={symbol}", timeout=8)
        if r.status_code != 200:
            return "Closed/NA"
        rec = r.json().get("records", {})
        exp = rec.get("expiryDates", [""])[0]
        rows = [x for x in rec.get("data", []) if x.get("expiryDate") == exp]
        ce = sum(int(x.get("CE", {}).get("openInterest", 0) or 0) for x in rows)
        pe = sum(int(x.get("PE", {}).get("openInterest", 0) or 0) for x in rows)
        if ce > 0:
            pcr = round(pe / ce, 2)
            bias = "Bullish Put Writing" if pcr >= 1.15 else ("Bearish Call Writing" if pcr <= 0.80 else "Balanced")
            return f"PCR {pcr} ({bias})"
    except Exception:
        pass
    return "Closed/NA"

def run_institutional_flow(mode: str = "LIVE", send_tg: bool = True) -> dict:
    sess = get_nse_session()
    deals = fetch_live_large_deals(sess)
    footprints = hunt_big_investor_footprints()
    nifty_pcr = get_index_pcr(sess, "NIFTY")
    bnf_pcr = get_index_pcr(sess, "BANKNIFTY")

    fii_dii = {}
    if mode in ("EOD_FII_DII", "VERIFY"):
        try:
            for row in nse_fiidii("raw"):
                cat = "FII" if "FII" in row.get("category", "") else "DII"
                fii_dii[cat] = {"date": row.get("date", ""), "net_cr": row.get("netValue", 0)}
        except Exception:
            pass

    report = {
        "mode": mode,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M IST"),
        "live_block_bulk_deals": deals,
        "big_investor_stock_footprints": footprints,
        "nifty_pcr": nifty_pcr,
        "banknifty_pcr": bnf_pcr,
        "eod_fii_dii": fii_dii,
    }
    with open("state/institutional_flow.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    # During LIVE market hours, alert ONLY if big-money block deals or >=2.5x institutional volume footprints are found
    if send_tg and (deals or footprints or mode in ("EOD_FII_DII", "VERIFY")):
        lines = [f"🐋 *LIVE BIG INVESTOR / FII-DII RADAR ({mode})*"]
        if deals:
            lines.append("• *NSE Block / Bulk Deals (>=₹5 Cr):*")
            for d in deals[:5]:
                lines.append(f"  - `{d['symbol']}` {d['side']} `₹{d['val_cr']} Cr` @ `₹{d['px']}` ({d['client']})")
        if footprints:
            lines.append("• *Live Institutional Volume Footprints (>=2.5x Vol & >=₹10 Cr/15m):*")
            for fp in footprints[:6]:
                lines.append(f"  - `{fp['symbol']}` @ `₹{fp['ltp']}` | `{fp['action']}` | `{fp['chg_pct']:+}%` | Vol `{fp['vol_x']}x` (`₹{fp['turnover_cr']} Cr`)")
        lines.append(f"• *Index Option Writing:* `NIFTY: {nifty_pcr}` | `BANKNIFTY: {bnf_pcr}`")
        if fii_dii:
            f_net = fii_dii.get("FII", {}).get("net_cr", "N/A")
            d_net = fii_dii.get("DII", {}).get("net_cr", "N/A")
            dt = fii_dii.get("FII", {}).get("date", "")
            lines.append(f"• *Official EOD Cash ({dt}):* `FII ₹{f_net} Cr` | `DII ₹{d_net} Cr`")
        send_telegram("\n".join(lines))

    return report

if __name__ == "__main__":
    print(json.dumps(run_institutional_flow(mode="VERIFY", send_tg=True), indent=2))