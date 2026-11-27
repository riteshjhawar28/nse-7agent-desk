import os, json
from datetime import datetime, timezone, timedelta
from run_continuous import run_hunt
from monitor_trades import check_once
from agent8_institutional_flow import run_institutional_flow
from desk_control import is_desk_paused

IST = timezone(timedelta(hours=5, minutes=30))
STATE_FILE = "state/alerted_today.json"

def load_state() -> dict:
    today = datetime.now(IST).strftime("%Y-%m-%d")
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("date") == today:
            return d
    return {"date": today, "symbols": [], "eod_flow_sent": False, "pc_active": False}

def save_state(d: dict):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)

def main():
    now_ist = datetime.now(IST)
    hhmm = now_ist.strftime("%H:%M")
    state = load_state()

    paused, reason = is_desk_paused()
    if paused:
        print(f"[{hhmm} IST] Desk paused: {reason}")
        return

    if state.get("pc_active", False):
        print(f"[{hhmm} IST] PC desk is active today. Skipping cloud cycle.")
        return

    if "09:15" <= hhmm <= "15:30":
        check_once()
        run_hunt()
        # Independent Institutional Flow Radar: alerts IMMEDIATELY whenever big-investor deals/footprints appear
        run_institutional_flow(mode="LIVE_CLOUD", send_tg=True)

    if "19:15" <= hhmm <= "19:45" and not state.get("eod_flow_sent", False):
        run_institutional_flow(mode="EOD_FII_DII", send_tg=True)
        state = load_state()
        state["eod_flow_sent"] = True
        save_state(state)

if __name__ == "__main__":
    main()