import os, json, time
from datetime import datetime
from send_alert import send_telegram
from scan_nse import run_scan
from set_daily_focus import get_today_stocks
from check_news import check_news_and_ban
from check_traps import analyze_trap
from pattern_engine import extract_indicators
from build_spread import build_spread_under_30k
from monitor_trades import check_once
from agent8_institutional_flow import run_institutional_flow

ALERTED_FILE = "state/alerted_today.json"

def load_alerted() -> dict:
    today = datetime.now().strftime("%Y-%m-%d")
    if os.path.exists(ALERTED_FILE):
        with open(ALERTED_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("date") == today:
            return d
    return {"date": today, "symbols": [], "eod_flow_sent": False}

def save_alerted(d: dict):
    with open(ALERTED_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)

def run_hunt():
    hhmm = datetime.now().strftime("%H:%M")
    if not ("09:45" <= hhmm <= "11:15"):
        return

    print(f"[{hhmm}] Scanning 212 F&O stocks for all-condition breakouts/breakdowns...")
    today_picks = get_today_stocks()
    candidates = [{"symbol": s} for s in today_picks] if today_picks else run_scan()
    if not candidates:
        return

    ban_map = {r["symbol"]: r["in_fo_ban"] for r in check_news_and_ban()}
    alerted = load_alerted()

    for c in candidates:
        sym = c["symbol"]
        if sym in alerted["symbols"] or ban_map.get(sym, False):
            continue
        if analyze_trap(None, sym).get("verdict") != "CLEAN_BREAKOUT":
            continue
        ind = extract_indicators(None, sym)
        if not ind.get("all_conditions_met"):
            continue

        bias = "BULLISH" if ind["side"] == "BUY" else "BEARISH"
        sp = build_spread_under_30k(sym, bias)
        setup_labels = " + ".join(ind["triggers"])

        if sp.get("within_30k_budget") and sp.get("buy_strike") and sp.get("sell_strike"):
            msg = (
                f"🚨 *ALL CONDITIONS SATISFIED — SPREAD ALERT*\n"
                f"• *Stock:* `{sym}` ({bias} @ ₹{ind['close']})\n"
                f"• *Trigger:* `{setup_labels}`\n"
                f"• *Confirmations:* `EMA9 {ind['ema9']} / EMA21 {ind['ema21']} | VWAP {ind['vwap']} | Vol {ind['vol_ratio']}x`\n"
                f"• *Spot SL / 1.5R Target:* `₹{ind['spot_sl']}` / `₹{ind['spot_target_1_5r']}`\n"
                f"• *Strategy:* `{sp['strategy']}` ({sp['expiry']})\n"
                f"• *1️⃣ BUY First:* `{sp['buy_strike']} @ ₹{sp['buy_premium']}`\n"
                f"• *2️⃣ SELL Second:* `{sp['sell_strike']} @ ₹{sp['sell_premium']}`\n"
                f"• *Lot:* `{sp['lot_size']}` | *Net Debit:* `₹{sp['net_debit_per_share']}`\n"
                f"• *Est. Capital:* `₹{sp['est_total_capital_inr']}` (<= ₹30,000)\n"
                f"• *Exit Debit for ₹1,000 SL:* `₹{sp['exit_spread_debit_for_1000_sl']}`\n"
                f"• *Max Profit:* `+₹{sp['max_profit_inr']}`"
            )
        else:
            single_cap = round(sp.get("buy_premium", 0) * sp.get("lot_size", 1), 2)
            sl_per_share = round(1000.0 / max(sp.get("lot_size", 1), 1), 2)
            opt_sl_px = round(max(sp.get("buy_premium", 0) - sl_per_share, 0.05), 2)
            msg = (
                f"🚨 *ALL CONDITIONS SATISFIED — BREAKOUT ALERT (NO <=₹30K SPREAD)*\n"
                f"• *Stock:* `{sym}` ({bias} @ ₹{ind['close']})\n"
                f"• *Trigger:* `{setup_labels}`\n"
                f"• *Confirmations:* `EMA9 {ind['ema9']} / EMA21 {ind['ema21']} | VWAP {ind['vwap']} | Vol {ind['vol_ratio']}x`\n"
                f"• *Spot Entry:* `₹{ind['close']}` | *Spot SL:* `₹{ind['spot_sl']}` | *1.5R Target:* `₹{ind['spot_target_1_5r']}`\n"
                f"• *ATM Option Ref:* `{sp.get('buy_strike', 'ATM')} @ ₹{sp.get('buy_premium', 0)}` (Lot `{sp.get('lot_size', 1)}` | Cap `₹{single_cap}`)\n"
                f"• *Option Exit for ₹1,000 Max SL:* `₹{opt_sl_px}`"
            )

        send_telegram(msg)
        alerted["symbols"].append(sym)
        save_alerted(alerted)

def main():
    now_str = datetime.now().strftime("%H:%M")
    send_telegram(f"🟢 *NSE All-Agent Desk ONLINE* (Started `{now_str}` IST | 212 F&O + Patterns + Live Institutional Flow | Max SL ₹1,000)")
    last_hunt = 0.0
    last_flow = 0.0
    while True:
        hhmm = datetime.now().strftime("%H:%M")
        if "09:30" <= hhmm <= "15:40":
            try:
                check_once()
            except Exception as e:
                print("Watchdog warning:", e)
            if time.time() - last_hunt >= 300:
                try:
                    run_hunt()
                except Exception as e:
                    print("Hunt warning:", e)
                last_hunt = time.time()
            if "09:45" <= hhmm <= "15:15" and (time.time() - last_flow >= 1800):
                try:
                    run_institutional_flow(mode="LIVE_30M", send_tg=True)
                except Exception as e:
                    print("Institutional flow warning:", e)
                last_flow = time.time()
            time.sleep(12)
        else:
            alerted = load_alerted()
            if "19:15" <= hhmm <= "19:30" and not alerted.get("eod_flow_sent", False):
                try:
                    run_institutional_flow(mode="EOD_FII_DII", send_tg=True)
                    alerted["eod_flow_sent"] = True
                    save_alerted(alerted)
                except Exception as e:
                    print("EOD flow warning:", e)
            print(f"[{hhmm}] Standby (waiting for 09:30–15:40 IST)...")
            time.sleep(30)

if __name__ == "__main__":
    main()