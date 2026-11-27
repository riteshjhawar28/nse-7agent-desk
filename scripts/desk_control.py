import os, json, re, requests
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))
CONTROL_FILE = "state/desk_control.json"
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
ALLOWED_CHAT_ID = str(os.environ.get("TELEGRAM_CHAT_ID", "")).strip()

def load_control() -> dict:
    if os.path.exists(CONTROL_FILE):
        try:
            with open(CONTROL_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"mode": "RUNNING", "resume_at_iso": "", "last_cmd_id": 0}

def save_control(d: dict):
    os.makedirs("state", exist_ok=True)
    with open(CONTROL_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)

def is_desk_paused() -> tuple[bool, str]:
    c = load_control()
    mode = c.get("mode", "RUNNING")
    if mode == "STOPPED":
        return True, "STOPPED manually via Telegram"
    if mode == "IDLE":
        resume_iso = c.get("resume_at_iso", "")
        if resume_iso:
            now = datetime.now(IST)
            resume_dt = datetime.fromisoformat(resume_iso)
            if now < resume_dt:
                return True, f"IDLE until {resume_dt.strftime('%d-%b %H:%M IST')}"
            # Timer expired -> auto-resume
            c["mode"] = "RUNNING"
            c["resume_at_iso"] = ""
            save_control(c)
    return False, "RUNNING"

def send_tg(chat_id: str, text: str):
    if not BOT_TOKEN:
        return
    requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                  json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}, timeout=15)

def check_telegram_commands():
    if not BOT_TOKEN:
        return
    tg_api = f"https://api.telegram.org/bot{BOT_TOKEN}"
    try:
        r = requests.get(f"{tg_api}/getUpdates", timeout=15).json()
    except Exception:
        return

    c = load_control()
    last_id = int(c.get("last_cmd_id", 0))
    now = datetime.now(IST)

    for upd in r.get("result", []):
        uid = int(upd.get("update_id", 0))
        if uid <= last_id:
            continue
        msg = upd.get("message", {})
        chat_id = str(msg.get("chat", {}).get("id", ""))
        if ALLOWED_CHAT_ID and chat_id != ALLOWED_CHAT_ID:
            continue

        raw = (msg.get("text") or "").strip().lower()
        if not raw:
            continue

        handled = False
        if raw in ("stop", "/stop"):
            c["mode"] = "STOPPED"
            c["resume_at_iso"] = ""
            send_tg(chat_id, "ðŸ›‘ *DESK STOPPED*\nAll trade & institutional alerts are paused until you send `Start`.")
            handled = True
        elif raw in ("start", "/start"):
            c["mode"] = "RUNNING"
            c["resume_at_iso"] = ""
            send_tg(chat_id, "ðŸŸ¢ *DESK STARTED*\nAll agents are active (09:15 AM â€“ 03:30 PM IST).")
            handled = True
        elif raw.startswith("idle") or raw.startswith("ideal"):
            m_hr = re.search(r"(\d+)\s*(h|hr|hour)", raw)
            m_day = re.search(r"(\d+)\s*(d|day)", raw)
            if m_hr:
                hrs = int(m_hr.group(1))
                resume_dt = now + timedelta(hours=hrs)
            elif m_day:
                days = int(m_day.group(1))
                resume_dt = (now + timedelta(days=days)).replace(hour=9, minute=15, second=0, microsecond=0)
            else:
                resume_dt = now + timedelta(hours=1)
            c["mode"] = "IDLE"
            c["resume_at_iso"] = resume_dt.isoformat()
            send_tg(chat_id, f"â¸ï¸ *DESK IDLE*\nPaused until `{resume_dt.strftime('%d-%b %I:%M %p IST')}`. Will auto-resume.")
            handled = True
        elif raw in ("agent status", "/agentstatus", "agent_status"):
            paused, reason = is_desk_paused()
            icon = "â¸ï¸" if paused else "ðŸŸ¢"
            send_tg(chat_id, f"{icon} *DESK STATUS:* `{reason}`")
            handled = True

        if handled:
            c["last_cmd_id"] = uid
            save_control(c)
            # Mark this control message as read so Agent-9 does not treat it as a stock name
            requests.get(f"{tg_api}/getUpdates", params={"offset": uid + 1}, timeout=10)

if __name__ == "__main__":
    check_telegram_commands()