import math
from datetime import datetime, date, timedelta
from nsepython import nse_optionchain_scrapper, nse_get_fno_lot_sizes

NSE_HOLIDAYS = {
    date(2026, 1, 26), date(2026, 3, 3), date(2026, 3, 26), date(2026, 3, 31),
    date(2026, 4, 3), date(2026, 4, 14), date(2026, 5, 1), date(2026, 5, 28),
    date(2026, 6, 26), date(2026, 9, 14), date(2026, 10, 2), date(2026, 10, 20),
    date(2026, 11, 10), date(2026, 11, 24), date(2026, 12, 25),
    date(2027, 1, 26), date(2027, 3, 22), date(2027, 3, 29), date(2027, 4, 14),
    date(2027, 4, 15), date(2027, 4, 21), date(2027, 5, 1), date(2027, 8, 15),
    date(2027, 10, 2), date(2027, 10, 29), date(2027, 11, 15)
}

FALLBACK_LOTS = {
    "BOSCHLTD": 25, "KPITTECH": 775, "RELIANCE": 500, "SBIN": 750,
    "INFY": 400, "TCS": 175, "HDFCBANK": 550, "ICICIBANK": 700,
    "AXISBANK": 625, "BAJFINANCE": 125, "MARUTI": 50, "LT": 150,
    "HAL": 150, "BSE": 375, "ANGELONE": 250, "IDFCFIRSTB": 7500,
    "VOLTAS": 375, "MPHASIS": 275, "TATAMOTORS": 800, "APOLLOHOSP": 125
}

def get_active_monthly_expiry(ref_date=None):
    ref_date = ref_date or datetime.now().date()
    y, m = ref_date.year, ref_date.month
    for _ in range(3):
        next_m = date(y + (m // 12), (m % 12) + 1, 1)
        d = next_m - timedelta(days=1)
        while d.weekday() != 1:  # Tuesday
            d -= timedelta(days=1)
        while d.weekday() >= 5 or d in NSE_HOLIDAYS:
            d -= timedelta(days=1)
        if d > ref_date:
            return d.strftime("%d-%b-%Y").upper()
        y, m = next_m.year, next_m.month
    return "29-DEC-2026"

def get_live_lot_size(symbol: str) -> int:
    try:
        lots = nse_get_fno_lot_sizes(symbol=symbol)
        if isinstance(lots, dict) and symbol in lots:
            return int(lots[symbol])
        if isinstance(lots, (int, float)) and lots > 0:
            return int(lots)
    except Exception:
        pass
    return FALLBACK_LOTS.get(symbol, 500)

def _opt_price(leg: dict) -> float:
    ltp = float(leg.get("lastPrice") or 0)
    bid = float(leg.get("bidprice") or 0)
    ask = float(leg.get("askPrice") or 0)
    if bid > 0 and ask > 0:
        mid = round((bid + ask) / 2.0, 2)
        if ltp <= 0 or abs(ltp - mid) > max(5.0, mid * 0.25):
            return mid
    return round(ltp, 2)

def build_best_spread(symbol: str, spot: float, direction: str, max_capital: float = 30000.0, max_sl: float = 1000.0):
    try:
        oc = nse_optionchain_scrapper(symbol)
    except Exception:
        return None

    records = oc.get("records", {})
    expiry_dates = records.get("expiryDates", [])
    data = records.get("data", [])
    if not expiry_dates or not data:
        return None

    target_exp = get_active_monthly_expiry()
    expiry = next((e for e in expiry_dates if e.upper() == target_exp), expiry_dates[0])

    opt_type = "CE" if direction.upper() == "BULLISH" else "PE"
    rows = []
    for item in data:
        if item.get("expiryDate") != expiry:
            continue
        leg = item.get(opt_type)
        if not leg:
            continue
        strike = float(item["strikePrice"])
        price = _opt_price(leg)
        oi = int(leg.get("openInterest") or 0)
        vol = int(leg.get("totalTradedVolume") or 0)
        if price > 0 and (oi > 0 or vol > 0):
            rows.append((strike, price))

    rows.sort(key=lambda x: x[0])
    if len(rows) < 2:
        return None

    lot = get_live_lot_size(symbol)
    best = None

    for i in range(len(rows) - 1):
        if opt_type == "CE":
            buy_strike, buy_px = rows[i]
            sell_strike, sell_px = rows[i + 1]
            if buy_strike > spot * 1.015 or buy_strike < spot * 0.97:
                continue
        else:
            sell_strike, sell_px = rows[i]
            buy_strike, buy_px = rows[i + 1]
            if buy_strike < spot * 0.985 or buy_strike > spot * 1.03:
                continue

        net_debit = round(buy_px - sell_px, 2)
        if net_debit <= 0.5:
            continue

        width = abs(sell_strike - buy_strike)
        if net_debit >= width * 0.75:
            continue

        est_capital = round(net_debit * lot * 1.15, 2)  # Includes ~15% hedge margin buffer
        if est_capital > max_capital:
            continue

        max_profit = round((width - net_debit) * lot, 2)
        if max_profit < max_sl:
            continue

        sl_points = round(max_sl / lot, 2)
        exit_debit = round(max(0.05, net_debit - sl_points), 2)

        score = abs(buy_strike - spot)
        if best is None or score < best[0]:
            best = (score, {
                "strategy": f"BULL CALL SPREAD ({expiry.upper()})" if opt_type == "CE" else f"BEAR PUT SPREAD ({expiry.upper()})",
                "buy_strike": int(buy_strike) if buy_strike.is_integer() else buy_strike,
                "buy_price": buy_px,
                "sell_strike": int(sell_strike) if sell_strike.is_integer() else sell_strike,
                "sell_price": sell_px,
                "opt_type": opt_type,
                "lot": lot,
                "net_debit": net_debit,
                "est_capital": est_capital,
                "exit_debit": exit_debit,
                "max_profit": max_profit
            })

    return best[1] if best else None
def build_spread_under_30k(symbol: str, spot: float, direction: str, max_capital: float = 30000.0, max_sl: float = 1000.0):
    res = build_best_spread(symbol, spot, direction, max_capital=max_capital, max_sl=max_sl)
    if not res:
        return None
    res["buy_leg"] = f"{res['buy_strike']} {res['opt_type']}"
    res["sell_leg"] = f"{res['sell_strike']} {res['opt_type']}"
    res["expiry"] = res["strategy"].split("(")[-1].rstrip(")")
    return res
