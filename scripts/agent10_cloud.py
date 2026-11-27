import os, json, base64, requests
from datetime import datetime
import yfinance as yf

BOT_TOKEN = os.environ.get("ASSISTANT_BOT_TOKEN")
ALLOWED_CHAT_ID = str(os.environ.get("TELEGRAM_CHAT_ID", "")).strip()
OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY")
STATE_FILE = "state/agent10_state.json"

if not BOT_TOKEN or not OPENROUTER_KEY:
    raise SystemExit("ERROR: Missing ASSISTANT_BOT_TOKEN or OPENROUTER_API_KEY in GitHub Secrets.")

TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
OR_URL = "https://openrouter.ai/api/v1/chat/completions"

def load_offset() -> int:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                return int(json.load(f).get("offset", 0))
        except Exception:
            pass
    return 0

def save_offset(offset: int):
    os.makedirs("state", exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"offset": offset}, f, indent=2)

def send_msg(chat_id: str, text: str):
    for chunk in [text[i:i+3900] for i in range(0, len(text), 3900)]:
        requests.post(f"{TG_API}/sendMessage", json={"chat_id": chat_id, "text": chunk}, timeout=15)

def get_live_context() -> str:
    indices = {}
    for name, tkr in [("NIFTY", "^NSEI"), ("BANKNIFTY", "^NSEBANK"), ("VIX", "^INDIAVIX")]:
        try:
            df = yf.download(tkr, period="2d", interval="15m", progress=False, timeout=6)
            if hasattr(df.columns, "levels"):
                df.columns = df.columns.get_level_values(0)
            if not df.empty:
                c, o = round(float(df["Close"].iloc[-1]), 2), round(float(df["Open"].iloc[0]), 2)
                indices[name] = f"{c} ({round(((c-o)/max(o,1))*100, 2):+}%)"
        except Exception:
            indices[name] = "N/A"
    return f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M IST')} | Indices: {json.dumps(indices)}"

def ask_openrouter(prompt: str, img_b64: str = None) -> str:
    headers = {"Authorization": f"Bearer {OPENROUTER_KEY}", "Content-Type": "application/json"}
    content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}}] if img_b64 else prompt
    payload = {
        "model": "openrouter/free",
        "messages": [
            {"role": "system", "content": "You are Ritesh's concise NSE F&O trading desk assistant (Max SL Rs 1000, Spread <= Rs 30000)."},
            {"role": "user", "content": content},
        ],
    }
    r = requests.post(OR_URL, headers=headers, json=payload, timeout=45)
    data = r.json()
    return data["choices"][0]["message"]["content"] if "choices" in data else f"Error: {data}"

def handle_message(msg: dict):
    chat_id = str(msg["chat"]["id"])
    if ALLOWED_CHAT_ID and chat_id != ALLOWED_CHAT_ID:
        return
    text = msg.get("text") or msg.get("caption") or ""
    photos = msg.get("photo")
    if not text and not photos:
        return

    send_msg(chat_id, "Checking...")
    ctx = get_live_context()
    prompt = f"{ctx}\nUser: {text or 'Analyze this screenshot and suggest what to do.'}"
    try:
        img_b64 = None
        if photos:
            r = requests.get(f"{TG_API}/getFile", params={"file_id": photos[-1]["file_id"]}, timeout=15).json()
            img_bytes = requests.get(f"https://api.telegram.org/file/bot{BOT_TOKEN}/{r['result']['file_path']}", timeout=20).content
            img_b64 = base64.b64encode(img_bytes).decode("utf-8")
        reply = ask_openrouter(prompt, img_b64)
    except Exception as e:
        reply = f"Error: {e}"
    send_msg(chat_id, reply)

def main():
    offset = load_offset()
    r = requests.get(f"{TG_API}/getUpdates", params={"timeout": 5, "offset": offset}, timeout=15).json()
    updates = r.get("result", [])
    if not updates:
        print("No new messages.")
        return

    new_offset = offset
    for upd in updates:
        new_offset = max(new_offset, int(upd["update_id"]) + 1)
        if "message" in upd:
            handle_message(upd["message"])

    save_offset(new_offset)
    requests.get(f"{TG_API}/getUpdates", params={"offset": new_offset}, timeout=10)
    print(f"Processed {len(updates)} update(s). New offset: {new_offset}")

if __name__ == "__main__":
    main()