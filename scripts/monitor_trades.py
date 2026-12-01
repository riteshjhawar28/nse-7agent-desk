import os, json
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
from nsepython import nse_quote_ltp
from send_alert import send_telegram

load_dotenv()
MAX_LOSS = float(os.getenv("MAX_LOSS_PER_TRADE", "1000"))
STATE_FILE = "state/active_trades.json"

def get_leg_ltp(leg: dict) -> float:
    return float(nse_quote_ltp(leg["symbol"], leg.get("series", "OPTSTK"), leg.get("instrument", "OPTSTK"), leg.get("expiry", ""), leg.get("strike", ""), leg.get("option_type", "")))

def check_once():
    if not os.path.exists(STATE_FILE):
        return
    with open(STATE_FILE, encoding="utf-8") as f:
        trades = json.load(f)
    updated = False
    for t in trades:
        if t.get("status") != "OPEN":
            continue
        ltp = round(get_leg_ltp(t["buy_leg"]) - get_leg_ltp(t["sell_leg"]), 2) if "sell_leg" in t else get_leg_ltp(t)
        entry, sl, target, qty = float(t["entry"]), float(t["sl"]), float(t["target"]), int(t["qty"])
        pnl = (ltp - entry) * qty
        if ltp <= sl or pnl <= -MAX_LOSS:
            t["status"], updated = "CLOSED_SL", True
            send_telegram(f"?? *STOP-LOSS / ?1,000 CAP HIT*\n? *Setup:* `{t['symbol']}` | *Live:* `{ltp}`\n? Close SELL leg first, then BUY leg!")
        elif ltp >= target:
            t["status"], updated = "CLOSED_TARGET", True
            send_telegram(f"?? *TARGET HIT*\n? *Setup:* `{t['symbol']}` | *Profit:* `+?{pnl:.2f}`")
        elif (ltp - entry) >= (entry - sl) and not t.get("be_moved"):
            t["sl"], t["be_moved"], updated = entry, True, True
            send_telegram(f"??? *1:1 R:R REACHED ? MOVE SL TO COST (`{entry}`)*\n? *Setup:* `{t['symbol']}`")
    if updated:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(trades, f, indent=2)

if __name__ == "__main__":
    check_once()
