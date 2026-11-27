from scripts.telegram_deep_dive import analyze_stock
import os, re, json, requests
from datetime import datetime

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = str(os.getenv("TELEGRAM_CHAT_ID", "")).strip()
OFFSET_FILE = "state/tg_offset.json"
FOCUS_FILE = "state/daily_focus.json"
ALERTED_FILE = "state/alerted_today.json"

def send_msg(text):
    if TOKEN and CHAT_ID:
        requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "text": text}, timeout=15)

def sync_focus_from_telegram():
    if not TOKEN or not CHAT_ID:
        return
    os.makedirs("state", exist_ok=True)
    offset = 0
    if os.path.exists(OFFSET_FILE):
        try:
            offset = json.load(open(OFFSET_FILE)).get("offset", 0)
        except Exception:
            offset = 0
    resp = requests.get(f"https://api.telegram.org/bot{TOKEN}/getUpdates", params={"offset": offset, "timeout": 5}, timeout=20).json()
    updates = resp.get("result", [])
    max_id = offset
    status_asked = False
    new_symbols = []
    for u in updates:
        uid = u.get("update_id", 0)
        if uid >= max_id:
            max_id = uid + 1
        msg = u.get("message") or u.get("edited_message") or {}
        if str(msg.get("chat", {}).get("id", "")) != CHAT_ID:
            continue
        text = (msg.get("text") or "").strip()
        if not text:
            continue
        if text.lower().startswith(("analyze ", "check ", "dive ")): analyze_stock(text.split(' ', 1)[1]); continue
        if "status" in text.lower():
            status_asked = True
        found = re.findall(r"\b[A-Z]{2,15}\b", text)
        ignore = {"AI", "PICKS", "SHORTLIST", "LIVE", "STATUS", "SEND", "NSE", "FO", "BUY", "SELL", "CE", "PE"}
        tickers = [s for s in found if s not in ignore]
        if tickers:
            new_symbols = tickers
    if max_id > offset:
        json.dump({"offset": max_id}, open(OFFSET_FILE, "w"))
    today = datetime.now().strftime("%Y-%m-%d")
    if new_symbols:
        json.dump({"date": today, "symbols": new_symbols}, open(FOCUS_FILE, "w"))
        send_msg(f"AI Picks Updated ({len(new_symbols)}): {', '.join(new_symbols)}")
    if status_asked:
        focus = []
        if os.path.exists(FOCUS_FILE):
            d = json.load(open(FOCUS_FILE))
            if d.get("date") == today:
                focus = d.get("symbols", [])
        alerted = []
        if os.path.exists(ALERTED_FILE):
            a = json.load(open(ALERTED_FILE))
            if isinstance(a, dict) and a.get("date") == today:
                alerted = a.get("symbols", [])
        send_msg(f"8-Agent Cloud Scanner Active\nPriority AI Picks: {', '.join(focus) if focus else 'Full F&O Universe'}\nAlerted Today: {len(alerted)} ({', '.join(alerted) if alerted else 'None yet'})")

if __name__ == "__main__":
    sync_focus_from_telegram()






