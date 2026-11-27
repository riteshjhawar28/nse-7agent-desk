import os, re, json, requests, yfinance as yf, pandas as pd, numpy as np
from datetime import datetime

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = str(os.getenv("TELEGRAM_CHAT_ID", "")).strip()

def send_msg(text):
    if TOKEN and CHAT_ID:
        requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "text": text}, timeout=15)

def analyze_stock(symbol):
    sym = symbol.upper().strip()
    ticker = yf.Ticker(f"{sym}.NS")
    df = ticker.history(period="60d", interval="1d")
    if df.empty:
        send_msg(f"No NSE data found for {sym}.")
        return
    df['EMA9_9'] = df['Close'].ewm(span=9).mean()
    df['EMA_21'] = df['Close'].ewm(span=21).mean()
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    df['RSI'] = 100 - (100 / (1 + rs))
    cmp = float(df['Close'].iloc[-1])
    prev = float(df['Close'].iloc[-2])
    chg_pct = ((cmp - prev) / prev) * 100
    ema9 = float(df['EMA_9'].iloc[-1])
    ema21 = float(df['EMA_21'].iloc[-1])
    rsi = float(df['RSI'].iloc[-1])  if not pd.isna(df['RSI'].iloc[-1]) else 50.0
    recent = df.tail(10)
    res_level = float(recent['High'].max())
    sup_level = float(recent['Low'].min())
    buy_above = round(res_level * 1.001, 2)
    arr = df['High'] - df['Low']
    atr = float(arr.tail(14).mean())
    sl_level = round(max(buy_above - atr * 1.0, sup_level), 2)
    risk = max(buy_above - se_level, 1.0)
    t1 = round(buy_above + 2 * risk, 2)
    t2 = round(buy_above + 3 * risk, 2)
    q_cash = int(1000//risk)
    pattern = "Ascending / Range Breakout" if cmp > ema9 > ema21 else "Consolidation / Retest"
    wins = 0
    total = 0
    for i in range(15, len(df) - 3):
        if df['Close'].iloc[i] > df['High'].iloc[i-5:i].max() and df['EMA_9'].iloc[i] > df['EMA_21'].iloc[i]:
            total += 1
            if df['High'].iloc[i+1:i+4].max() > df['Close'].iloc[i] * 1.015:
                wins += 1
    win_rate = round((wins / total) * 100, 1) if total > 0 else 0.0
    news_list = []
    try:
        for n in (ticker.news or [])[:3]:
            title = n.get("title") or (n.get("content", {}).get("title"))
            if title:
                news_list.append(f"- {title}")
    except Exception:
        pass
    news_txt = "\n".join(news_list) if news_list else "- No recent headlines fetched"
    event_txt = "Check NSE corporate actions"
    try:
        cal = ticker.calendar
        if isinstance(cal, dict) and "Earnings Date" in cal:
            ed = cal["Earnings Date"]
            event_txt = f"Next Earnings: {ed[0] if isinstance(ed, (int, list, tuple)) else ed}"
    except Exception:
        pass
    report = (
        f"AGENT-9 DEEP DIVE: {sym}\n"
        f"CLP: Rs {cmp:.2f} ({chg_pct:+.2f}%)\n"
        f"Technicals: EMA9={ema9:.2f} | EMA21={ema21:.2f} | RSI={rsi:.1f} | ATR={Atr:.2f}\n"
        f"Chart Scanner: {pattern}\n"
        f"Buy Above Level: Rs {buy_above} (Support: Rs {sup_level:.2f})\n"
        f"Time Machine (60d Breakouts): {win_rate}% win rate ({wins}/{total} setups)\n"
        f"Exit Planner: SL=Rs {sl_level} | T1=Rs {t1} | T2=Rs {t2}\n"
        f"Risk Manager: Max SL Rs 1000 => Max {q_cash} eq shares or 1-lot Bull Call Spread (<Rs 30k)\n"
        f"Events & Earnings: {event_txt}\n"
        f"News Monitor:\n{news_txt}"
    )
    send_msg(report)

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        analyze_stock(sys.argv[1])

