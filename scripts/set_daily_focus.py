import sys, json
from datetime import datetime

FOCUS_FILE = "state/daily_focus.json"

def set_today_stocks(symbols: list):
    today = datetime.now().strftime("%Y-%m-%d")
    clean = sorted(list({s.strip().upper().replace(".NS", "") for s in symbols if s.strip()}))
    payload = {"date": today, "symbols": clean}
    with open(FOCUS_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    with open("state/candidates.json", "w", encoding="utf-8") as f:
        json.dump([{"symbol": s, "source": "DAILY_FOCUS_TODAY"} for s in clean], f, indent=2)
    print(json.dumps(payload, indent=2))

def get_today_stocks() -> list:
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        with open(FOCUS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("date") == today:
            return data.get("symbols", [])
    except Exception:
        pass
    return []

if __name__ == "__main__":
    set_today_stocks(sys.argv[1:]) if len(sys.argv) > 1 else print(json.dumps(get_today_stocks()))
