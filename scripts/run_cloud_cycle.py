import os, json
from datetime import datetime, timezone, timedelta
from run_continuous import run_hunt
from monitor_trades import check_once
from agent8_institutional_flow import run_institutional_flow

IST = timezone(timedelta(hours=5, minutes=30))
STATE_FILE = "state/alerted_today.json"

def load_state() -> dict:
    today = datetime.now(IST).strftime("%Y-%m-%d")
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("date") == today:
            return d
    return {"date": today, "symbols": [], "last_flow_slot": "", "eod_flow_sent": False, "pc_active": False}

def save_state(d: dict):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)

def main():
    now_ist = datetime.now(IST)
    hhmm = now_ist.strftime("%H:%M")
    state = load_state()

    # If PC desk took over today, skip cloud duplicate alerts
    if state.get("pc_active", False):
        print(f"[{hhmm} IST] PC desk is active today. Skipping cloud cycle.")
        return

    # 1. Watchdog check on any active trade during market hours (09:30 - 15:40 IST)
    if "09:30" <= hhmm <= "15:40":
        check_once()

    # 2. All-Condition Breakout/Breakdown + 11 Chart Patterns Hunt (09:45 - 11:15 IST)
    if "09:45" <= hhmm <= "11:15":
        run_hunt()

    # 3. Live Big Investor / Institutional Flow Radar every 30-min slot (09:45 - 15:15 IST)
    if "09:45" <= hhmm <= "15:15":
        slot = f"{now_ist.hour:02d}:{'00' if now_ist.minute < 30 else '30'}"
        if state.get("last_flow_slot") != slot:
            run_institutional_flow(mode="LIVE_CLOUD", send_tg=True)
            state = load_state()
            state["last_flow_slot"] = slot
            save_state(state)

    # 4. EOD Official FII/DII Summary (19:15 - 19:45 IST)
    if "19:15" <= hhmm <= "19:45" and not state.get("eod_flow_sent", False):
        run_institutional_flow(mode="EOD_FII_DII", send_tg=True)
        state = load_state()
        state["eod_flow_sent"] = True
        save_state(state)

if __name__ == "__main__":
    main()