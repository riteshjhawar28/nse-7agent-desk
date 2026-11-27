import os, json, math, calendar
from datetime import datetime, date
import numpy as np
import yfinance as yf
from data_fetcher import fetch_ohlcv

LOT_SIZES = {
    "SBICARD": 800, "RELIANCE": 500, "SBIN": 750, "INFY": 400, "TCS": 175,
    "LT": 150, "AXISBANK": 625, "MARUTI": 50, "APOLLOHOSP": 125,
    "BAJFINANCE": 125, "TATAMOTORS": 550, "HDFCBANK": 550, "ICICIBANK": 700,
    "KOTAKBANK": 400, "JSWSTEEL": 675, "TATASTEEL": 5500, "HINDALCO": 1400,
    "BHARTIARTL": 475, "SUNPHARMA": 350, "M&M": 350, "NTPC": 1500, "POWERGRID": 1800
}

NSE_HOLIDAYS = {
    # Remaining 2026 NSE Trading Holidays
    date(2026, 12, 25),  # Christmas
    # 2027 NSE Trading Holidays (including Republic Day on Tue 26-Jan-2027)
    date(2027, 1, 26),   # Republic Day -> Jan expiry shifts to Mon 25-Jan-2027
    date(2027, 3, 10),   # Id-ul-Fitr
    date(2027, 3, 22),   # Holi
    date(2027, 3, 26),   # Good Friday
    date(2027, 4, 14),   # Dr. Ambedkar Jayanti
    date(2027, 4, 15),   # Ram Navami
    date(2027, 4, 19),   # Mahavir Jayanti
    date(2027, 5, 17),   # Bakri Id
    date(2027, 6, 15),   # Muharram (Tue -> Jun expiry shifts to Mon 14-Jun-2027)
    date(2027, 10, 29),  # Diwali
}

def next_nse_monthly_expiry() -> tuple[str, int]:
    today = date.today()
    y, m = today.year, today.month
    for _ in range(3):
        last_day = calendar.monthrange(y, m)[1]
        d = date(y, m, last_day)
        # Find last Tuesday of the month
        while d.weekday() != 1:
            d = date.fromordinal(d.toordinal() - 1)
        # If Tuesday is an NSE holiday or weekend, move back 1 trading day at a time
        while d.weekday() >= 5 or d in NSE_HOLIDAYS:
            d = date.fromordinal(d.toordinal() - 1)
        if d >= today:
            dte = max((d - today).days, 1)
            return d.strftime("%d-%b-%Y").upper(), dte
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return "29-DEC-2026", 32


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def bs_price(S: float, K: float, T: float, r: float, sigma: float, opt_type: str) -> float:
    if T <= 0 or sigma <= 0:
        return max(S - K, 0.0) if opt_type == "CE" else max(K - S, 0.0)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    if opt_type == "CE":
        return S * _norm_cdf(d1) - K * math.exp(-r * T) * _norm_cdf(d2)
    return K * math.exp(-r * T) * _norm_cdf(-d2) - S * _norm_cdf(-d1)

def get_step(ltp: float) -> float:
    if ltp < 250: return 2.5
    if ltp < 500: return 5.0
    if ltp < 1000: return 10.0
    if ltp < 2500: return 20.0
    if ltp < 5000: return 50.0
    return 100.0

def build_spread_under_30k(symbol: str, bias: str, max_cap: float = 30000.0, max_loss: float = 1000.0) -> dict:
    df = fetch_ohlcv(symbol, interval="15m", days=5)
    daily = yf.download(f"{symbol}.NS", period="35d", interval="1d", progress=False, auto_adjust=False)

    ltp = float(df["close"].iloc[-1]) if df is not None and not df.empty else 0.0
    if ltp <= 0 and daily is not None and not daily.empty:
        ltp = float(daily["Close"].iloc[-1])

    # Real 20D Historical Volatility * 1.28 NSE IV calibration factor
    iv = 0.34
    if daily is not None and len(daily) >= 15:
        closes = daily["Close"].squeeze().dropna()
        log_ret = np.log(closes / closes.shift(1)).dropna()
        hv = float(log_ret.std() * math.sqrt(252))
        if 0.12 <= hv <= 1.20:
            iv = round(hv * 1.28, 4)

    expiry, dte = next_nse_monthly_expiry()
    T = dte / 365.0
    r = 0.068
    step = get_step(ltp)
    lot = LOT_SIZES.get(symbol.upper(), max(50, int(round(500000 / max(ltp, 1) / 25) * 25)))

    if bias == "BULLISH":
        opt_type = "CE"
        buy_strike = round(ltp / step) * step
        sell_strike = buy_strike + step
    else:
        opt_type = "PE"
        buy_strike = round(ltp / step) * step
        sell_strike = buy_strike - step

    buy_prem = round(max(bs_price(ltp, buy_strike, T, r, iv, opt_type), 0.5), 2)
    sell_prem = round(max(bs_price(ltp, sell_strike, T, r, iv, opt_type), 0.25), 2)

    net_debit = round(max(buy_prem - sell_prem, 0.5), 2)
    width = abs(sell_strike - buy_strike)
    est_capital = round(net_debit * lot * 1.15, 2)
    max_loss_per_share = round(max_loss / max(lot, 1), 2)
    exit_debit_sl = round(max(net_debit - max_loss_per_share, 0.05), 2)
    max_profit = round(max((width - net_debit) * lot, 0), 2)

    return {
        "symbol": symbol,
        "spot_ltp": round(ltp, 2),
        "strategy": "BULL CALL SPREAD" if bias == "BULLISH" else "BEAR PUT SPREAD",
        "expiry": expiry,
        "lot_size": lot,
        "buy_strike": f"{int(buy_strike) if float(buy_strike).is_integer() else buy_strike} {opt_type}",
        "sell_strike": f"{int(sell_strike) if float(sell_strike).is_integer() else sell_strike} {opt_type}",
        "buy_premium": buy_prem,
        "sell_premium": sell_prem,
        "net_debit_per_share": net_debit,
        "est_total_capital_inr": est_capital,
        "within_30k_budget": est_capital <= max_cap,
        "exit_spread_debit_for_1000_sl": exit_debit_sl,
        "max_profit_inr": max_profit,
        "pricing_source": f"CALIBRATED_IV_{round(iv*100,1)}pct_{dte}DTE",
    }

if __name__ == "__main__":
    print(json.dumps(build_spread_under_30k("SBICARD", "BEARISH"), indent=2))