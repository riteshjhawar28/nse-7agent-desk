import os, re, json, requests, yfinance as yf, pandas as pd, numpy as np
from datetime import datetime

TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
CHAT_ID = str(os.getenv('TELEGRAM_CHAT_ID', '')).strip()

ALIASES = {
    'KALYAN JEWELLERS': 'KALYANKJIL', 'KALYAN': 'KALYANKJIL', 'KALYANKJIL': 'KALYANKJIL',
    'RIL': 'RELIANCE', 'RELIANCE': 'RELIANCE', 'RELIANCE INDUSTRIES': 'RELIANCE',
    'TATA MOTORS': 'TATAMOTORS', 'HDFC BANK': 'HDFCBANK', 'HDFC': 'HDFCBANK',
    'ICICI BANK': 'ICICIBANK', 'ICICI': 'ICICIBANK', 'SBI': 'SBIN', 'STATE BANK': 'SBIN',
    'INFOSYS': 'INFY', 'BAJAJ FINANCE': 'BAJFINANCE', 'ADANI POWER': 'ADANIPOWER',
    'BHARAT ELECTRONICS': 'BEL', 'MARUTI SUZUKI': 'MARUTI', 'APOLLO HOSPITALS': 'APOLLOHOSP',
    'ANGEL ONE': 'ANGELONE', 'IDFC FIRST': 'IDFCFIRSTB', 'IDFC FIRST BANK': 'IDFCFIRSTB',
    'HAL': 'HAL', 'HINDUSTAN AERONAUTICS': 'HAL', 'BSE': 'BSE', 'VOLTAS': 'VOLTAS',
    'MPHASIS': 'MPHASIS', 'TITAN': 'TITAN', 'TCS': 'TCS', 'LT': 'LT', 'L&T': 'LT',
    'AXIS BANK': 'AXISBANK', 'KOTAK BANK': 'KOTAKBANK', 'INDUSIND BANK': 'INDUSINDBK',
    'PNB': 'PNB', 'BANK OF BARODA': 'BANKBARODA', 'CANARA BANK': 'CANBK',
    'TATA STEEL': 'TATASTEEL', 'JSW STEEL': 'JSWSTEEL', 'HINDALCO': 'HINDALCO',
    'NTPC': 'NTPC', 'POWER GRID': 'POWERGRID', 'COAL INDIA': 'COALINDIA',
    'ONGC': 'ONGC', 'BPCL': 'BPCL', 'IOC': 'IOC', 'GAIL': 'GAIL',
    'SUN PHARMA': 'SUNPHARMA', 'DR REDDY': 'DRREDDY', 'CIPLA': 'CIPLA', 'LUPIN': 'LUPIN',
    'M&M': 'M&M', 'MAHINDRA': 'M&M', 'BAJAJ AUTO': 'BAJAJ-AUTO', 'EICHER MOTORS': 'EICHERMOT',
    'TRENT': 'TRENT', 'ZOMATO': 'ETERNAL', 'ETERNAL': 'ETERNAL', 'SWIGGY': 'SWIGGY',
    'DIXON': 'DIXON', 'POLYCAB': 'POLYCAB', 'KPIT': 'KPITTECH', 'PERSISTENT': 'PERSISTENT'
}

def send_msg(text):
    if TOKEN and CHAT_ID:
        requests.post(f'https://api.telegram.org/bot{TOKEN}/sendMessage', json={'chat_id': CHAT_ID, 'text': text}, timeout=15)

def resolve_symbol(query):
    q = re.sub(r'[^A-Za-z0-9 &\-]', '', query).strip().upper()
    if q in ALIASES:
        return ALIASES[q]
    try:
        s = requests.Session()
        s.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'})
        s.get('https://www.nseindia.com', timeout=8)
        r = s.get('https://www.nseindia.com/api/search/autocomplete', params={'q': q}, timeout=8).json()
        for item in r.get('symbols', []):
            sym = item.get('symbol', '').strip().upper()
            if sym and item.get('result_sub_type') == 'equity':
                return sym
    except Exception:
        pass
    return q.split()[0]

def fetch_history(sym):
    df = yf.Ticker(f'{sym}.NS').history(period='60d', interval='1d')
    if not df.empty:
        return df
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}.NS?range=3mo&interval=1d'
    r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=12).json()
    res = r['chart']['result'][0]
    q = res['indicators']['quote'][0]
    df = pd.DataFrame({'Open': q['open'], 'High': q['high'], 'Low': q['low'], 'Close': q['close'], 'Volume': q['volume']}).dropna()
    return df

def analyze_stock(query):
    sym = resolve_symbol(query)
    try:
        df = fetch_history(sym)
    except Exception:
        df = pd.DataFrame()
    if df.empty or len(df) < 15:
        send_msg(f'No NSE data found for {query} (resolved: {sym}).')
        return
    df['EMA_9'] = df['Close'].ewm(span=9).mean()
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
    rsi = float(df['RSI'].iloc[-1]) if not pd.isna(df['RSI'].iloc[-1]) else 50.0
    recent = df.tail(10)
    res_level = float(recent['High'].max())
    sup_level = float(recent['Low'].min())
    buy_above = round(res_level * 1.001, 2)
    atr = float((df['High'] - df['Low']).tail(14).mean())
    sl_level = round(max(buy_above - atr * 1.0, sup_level), 2)
    risk = max(buy_above - sl_level, 1.0)
    t1 = round(buy_above + 2 * risk, 2)
    t2 = round(buy_above + 3 * risk, 2)
    q_cash = int(1000 // risk)
    pattern = 'Ascending / Range Breakout' if cmp > ema9 > ema21 else 'Consolidation / Retest'
    wins, total = 0, 0
    for i in range(15, len(df) - 3):
        if df['Close'].iloc[i] > df['High'].iloc[i-5:i].max() and df['EMA_9'].iloc[i] > df['EMA_21'].iloc[i]:
            total += 1
            if df['High'].iloc[i+1:i+4].max() > df['Close'].iloc[i] * 1.015:
                wins += 1
    win_rate = round((wins / total) * 100, 1) if total > 0 else 0.0
    news_list = []
    try:
        for n in (yf.Ticker(f'{sym}.NS').news or [])[:3]:
            title = n.get('title') or (n.get('content', {}).get('title'))
            if title:
                news_list.append(f'- {title}')
    except Exception:
        pass
    news_txt = '\n'.join(news_list) if news_list else '- Check NSE announcements'
    event_txt = 'Check NSE corporate actions'
    try:
        cal = yf.Ticker(f'{sym}.NS').calendar
        if isinstance(cal, dict) and 'Earnings Date' in cal:
            ed = cal['Earnings Date']
            event_txt = f'Next Earnings: {ed[0] if isinstance(ed, (int, list, tuple)) else ed}'
    except Exception:
        pass
    report = (
        f'AGENT-9 DEEP DIVE: {sym}\n'
        f'CMP: Rs {cmp:.2f} ({chg_pct:+.2f}%)\n'
        f'Technicals: EMA9={ema9:.2f} | EMA21={ema21:.2f} | RSI={rsi:.1f} | ATR={atr:.2f}\n'
        f'Chart Scanner: {pattern}\n'
        f'Buy Above Level: Rs {buy_above} (Support: Rs {sup_level:.2f})\n'
        f'Time Machine (60d Breakouts): {win_rate}% win rate ({wins}/{total} setups)\n'
        f'Exit Planner: SL=Rs {sl_level} | T1=Rs {t1} | T2=Rs {t2}\n'
        f'Risk Manager: Max SL Rs 1000 => Max {q_cash} eq shares or 1-lot Bull Call Spread (<Rs 30k)\n'
        f'Events & Earnings: {event_txt}\n'
        f'News Monitor:\n{news_txt}'
    )
    send_msg(report)

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        analyze_stock(' '.join(sys.argv[1:]))
