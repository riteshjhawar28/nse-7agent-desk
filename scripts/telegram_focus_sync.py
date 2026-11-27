import os, re, json, urllib.request
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))

def parse_symbols_from_text(text: str):
    low = text.lower()
    if "ai picks shortlist live" in low:
        symbols = []
        for line in text.splitlines()[1:]:
            cleaned = re.sub(r"[^A-Za-z0-9&-]", "", line).upper()
            if cleaned and cleaned != "EQ":
                symbols.append(cleaned)
        return symbols
    if low.startswith("/focus"):
        raw = text[6:].replace(",", " ").split()
        return [re.sub(r"[^A-Za-z0-9&-]", "", s).upper() for s in raw if s.strip()]
    return None

def sync_focus_from_telegram():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = str(os.getenv("TELEGRAM_CHAT_ID", "")).strip()
    if not token or not chat_id:
        return []

    today_ist = datetime.now(IST).strftime("%Y-%m-%d")
    url = f"https://api.telegram.org/bot{token}/getUpdates?limit=50"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print("Telegram focus sync warning:", e)
        return []

    latest_symbols = None
    for item in data.get("result", []):
        msg = item.get("message") or item.get("edited_message") or item.get("channel_post") or {}
        if str(msg.get("chat", {}).get("id", "")) != chat_id:
            continue
        msg_date = datetime.fromtimestamp(msg.get("date", 0), IST).strftime("%Y-%m-%d")
        if msg_date != today_ist:
            continue
        text = (msg.get("text") or "").strip()
        parsed = parse_symbols_from_text(text)
        if parsed is not None:
            latest_symbols = parsed

    if latest_symbols is not None:
        os.makedirs("state", exist_ok=True)
        with open("state/daily_focus.json", "w", encoding="utf-8") as f:
            json.dump({"date": today_ist, "symbols": latest_symbols}, f, indent=2)
        print("Synced today's AI Picks from Telegram:", latest_symbols)
        return latest_symbols
    return []

if __name__ == "__main__":
    sync_focus_from_telegram()

