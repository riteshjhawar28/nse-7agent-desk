try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import os, sys, requests
try:
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
except ImportError:
    pass

def send_telegram(text: str):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id or "paste_your" in token:
        print("[Telegram Preview]\n" + text)
        return
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}, timeout=10)

if __name__ == "__main__":
    send_telegram(sys.argv[1] if len(sys.argv) > 1 else "Test alert from D:\nse-7agent-desk")