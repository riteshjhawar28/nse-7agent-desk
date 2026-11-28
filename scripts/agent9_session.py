import os, time, subprocess, requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
WEBHOOK_URL = os.environ.get("AGENT9_WEBHOOK_URL")
TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
IDLE_SECONDS = 300  # 5 minutes
MAX_SESSION = 1200  # 20 minutes hard cap

def state_snapshot():
    if not os.path.isdir("state"):
        return {}
    return {f: os.path.getmtime(os.path.join("state", f)) for f in os.listdir("state")}

def main():
    requests.get(f"{TG_API}/deleteWebhook", params={"drop_pending_updates": "false"}, timeout=15)
    print("Agent-9 AWAKE: Listening for 5 minutes...", flush=True)

    start_time = time.time()
    last_active = time.time()

    try:
        while (time.time() - last_active) < IDLE_SECONDS and (time.time() - start_time) < MAX_SESSION:
            before = state_snapshot()
            subprocess.run(["python", "scripts/desk_control.py"], check=False)
            subprocess.run(["python", "-m", "scripts.telegram_focus_sync"], check=False)
            after = state_snapshot()

            if after != before:
                last_active = time.time()
                print("Activity detected -> 5-minute idle timer reset.", flush=True)

            time.sleep(5)
    finally:
        if WEBHOOK_URL:
            r = requests.get(f"{TG_API}/setWebhook", params={"url": WEBHOOK_URL}, timeout=15).json()
            print("Agent-9 IDLE: Webhook re-armed ->", r.get("ok"), flush=True)

if __name__ == "__main__":
    main()