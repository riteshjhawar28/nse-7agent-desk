import json
from datetime import datetime
from openchart import NSEData
from nsepython import nse_eq, nsefetch
from set_daily_focus import get_today_stocks
from check_traps import analyze_trap
from pattern_engine import extract_indicators
from build_spread import build_spread_under_30k

def evaluate_today_picks():
    symbols = get_today_stocks()
    if not symbols:
        print(json.dumps({"status": "NO_STOCKS_FOR_TODAY", "date": datetime.now().strftime("%Y-%m-%d")}))
        return
    try:
        banned = set(nsefetch("https://www.nseindia.com/api/fo-ban-securities").get("data", []))
    except Exception:
        banned = set()

    nse = NSEData()
    results, valid = [], []
    for sym in symbols:
        try:
            info = nse_eq(sym)["priceInfo"]
            ltp, vwap = float(info["lastPrice"]), float(info["vwap"])
            bias = "BULLISH" if ltp >= vwap else "BEARISH"
        except Exception as e:
            results.append({"symbol": sym, "verdict": "DATA_ERROR", "reason": str(e)})
            continue
        if sym in banned:
            results.append({"symbol": sym, "verdict": "BLOCKED_FO_BAN"})
            continue
        trap = analyze_trap(nse, sym)
        ind = extract_indicators(nse, sym)
        spread = build_spread_under_30k(sym, bias)
        valid.append({"symbol": sym, "ltp": ltp, "vwap": vwap, "bias": bias})
        results.append({"symbol": sym, "ltp": ltp, "vwap": vwap, "bias": bias, "trap": trap, "indicators": ind, "spread": spread})

    with open("state/candidates.json", "w", encoding="utf-8") as f:
        json.dump(valid, f, indent=2)
    print(json.dumps(results, indent=2))

if __name__ == "__main__":
    evaluate_today_picks()
