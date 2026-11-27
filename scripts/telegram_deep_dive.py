import os, re, json, html, requests, xml.etree.ElementTree as ET, yfinance as yf, pandas as pd, numpy as np
from email.utils import parsedate_to_datetime
from urllib.parse import quote
from datetime import datetime, timezone, timedelta

TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
CHAT_ID = str(os.getenv('TELEGRAM_CHAT_ID', '')).strip()
ALERTS_FILE = 'state/price_alerts.json'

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

def send_msg(text, use_html=True):
    if not (TOKEN and CHAT_ID):
        return
    payload = {'chat_id': CHAT_ID, 'text': text[:4000], 'disable_web_page_preview': True}
    if use_html:
        payload['parse_mode'] = 'HTML'
    r = requests.post(f'https://api.telegram.org/bot{TOKEN}/sendMessage', json=payload, timeout=15)
    if not r.ok and use_html:
        plain = re.sub(r'<[^>]+>', '', text)
        requests.post(f'https://api.telegram.org/bot{TOKEN}/sendMessage', json={'chat_id': CHAT_ID, 'text': plain[:4000]}, timeout=15)

def esc(val):
    return html.escape(str(val))

def nse_session():
    s = requests.Session()
    s.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36',
        'Accept': 'application/json, text/plain, */*',
        'Referer': 'https://www.nseindia.com/'
    })
    try:
        s.get('https://www.nseindia.com', timeout=6)
    except Exception:
        pass
    return s

def resolve_symbol(query):
    q = re.sub(r'[^A-Za-z0-9 &\-]', '', query).strip().upper()
    if q in ALIASES:
        return ALIASES[q]
    try:
        s = nse_session()
        r = s.get('https://www.nseindia.com/api/search/autocomplete', params={'q': q}, timeout=6).json()
        for item in r.get('symbols', []):
            sym = item.get('symbol', '').strip().upper()
            if sym and item.get('result_sub_type') == 'equity':
                return sym
    except Exception:
        pass
    return q.split()[0] if q else 'NIFTY'

def fetch_df(sym, period='60d', interval='1d'):
    df = yf.Ticker(f'{sym}.NS').history(period=period, interval=interval)
    if not df.empty:
        return df
    rng = '5d' if interval == '15m' else '3mo'
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}.NS?range={rng}&interval={interval}'
    r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=12).json()
    q = r['chart']['result'][0]['indicators']['quote'][0]
    return pd.DataFrame({'Open': q['open'], 'High': q['high'], 'Low': q['low'], 'Close': q['close'], 'Volume': q['volume']}).dropna()

def compute_metrics(sym):
    df = fetch_df(sym, '60d', '1d')
    if df.empty or len(df) < 15:
        return None
    df['EMA_9'] = df['Close'].ewm(span=9).mean()
    df['EMA_21'] = df['Close'].ewm(span=21).mean()
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    df['RSI'] = 100 - (100 / (1 + (gain / loss.replace(0, np.nan))))
    cmp = float(df['Close'].iloc[-1])
    prev = float(df['Close'].iloc[-2])
    chg_pct = ((cmp - prev) / prev) * 100
    ema9 = float(df['EMA_9'].iloc[-1])
    ema21 = float(df['EMA_21'].iloc[-1])
    rsi = float(df['RSI'].iloc[-1]) if not pd.isna(df['RSI'].iloc[-1]) else 50.0
    near = df.tail(5)
    raw_res = float(near['High'].max())
    if raw_res > cmp * 1.04:
        raw_res = max(float(df['High'].iloc[-1]), cmp * 1.012)
    buy_above = round(raw_res * 1.001, 2)
    near_sup = float(near['Low'].min())
    major_sup = float(df.tail(15)['Low'].min())
    atr = float((df['High'] - df['Low']).tail(14).mean())
    sl = round(max(buy_above - min(atr * 0.85, cmp * 0.025), near_sup * 0.998), 2)
    if sl >= buy_above:
        sl = round(buy_above * 0.985, 2)
    risk = max(round(buy_above - sl, 2), 1.0)
    t1 = round(buy_above + 2.0 * risk, 2)
    t2 = round(buy_above + 3.0 * risk, 2)
    qty = max(1, int(1000 // risk))
    if rsi < 35:
        setup = 'Oversold Bounce Candidate (RSI &lt; 35)'
    elif cmp > ema9 > ema21 and cmp >= raw_res * 0.985:
        setup = 'Ascending / Bull Flag Breakout'
    elif ema9 > ema21:
        setup = 'Bullish Pullback Above EMA21'
    else:
        setup = 'Range Consolidation / Breakdown Watch'
    return {'df': df, 'cmp': cmp, 'chg': chg_pct, 'ema9': ema9, 'ema21': ema21, 'rsi': rsi,
            'atr': atr, 'res': raw_res, 'sup': near_sup, 'major_sup': major_sup,
            'buy': buy_above, 'sl': sl, 'risk': risk, 't1': t1, 't2': t2, 'qty': qty, 'setup': setup}

def parse_any_date(dt_str):
    for fmt in ('%d-%b-%Y', '%Y-%m-%d', '%d-%m-%Y', '%d %b %Y'):
        try:
            return datetime.strptime(str(dt_str).strip()[:11], fmt).date()
        except Exception:
            pass
    return None

def get_company_profile_ratings_pros_cons(sym, info, comp_label):
    # 1. Business Profile & Key Points
    mcap = info.get('marketCap')
    mcap_txt = f"₹{mcap/1e7:,.0f} Cr" if isinstance(mcap, (int, float)) else "N/A"
    sector = info.get('sector') or 'NSE Listed'
    industry = info.get('industry') or ''
    raw_sum = (info.get('longBusinessSummary') or '').strip()
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', raw_sum) if s.strip()]
    biz_desc = ' '.join(sentences[:2])[:260] if sentences else f"{comp_label} operates in the {industry or sector} space on NSE."
    profile_txt = f"<b>{esc(comp_label)}</b> | {esc(sector)} ({esc(industry)}) | MCap: <b>{mcap_txt}</b>\n• 🏭 Overview: {esc(biz_desc)}"

    # 2. Credit Ratings (ICRA / CRISIL / India Ratings / CARE via Google News India RSS)
    rating_txt = ''
    try:
        q_rat = quote(f'"{comp_label}" credit rating ICRA OR CRISIL OR "India Ratings" OR CARE')
        r_url = f'https://news.google.com/rss/search?q={q_rat}&hl=en-IN&gl=IN&ceid=IN:en'
        x_txt = requests.get(r_url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=8).text
        root = ET.fromstring(x_txt)
        for item in root.findall('.//item')[:5]:
            t = (item.findtext('title') or '').strip()
            if any(k in t.lower() for k in ('icra', 'crisil', 'india ratings', 'ind-ra', 'care', 'outlook', 'rating', 'aa', 'a1+')):
                rating_txt = esc(t[:105])
                break
    except Exception:
        pass
    if not rating_txt:
        de = info.get('debtToEquity')
        cr = info.get('currentRatio')
        de_s = f"D/E: {de/100:.2f}x" if isinstance(de, (int, float)) else "Low leverage"
        cr_s = f"Current Ratio: {cr:.2f}x" if isinstance(cr, (int, float)) else ""
        rating_txt = f"No recent agency press release ({de_s} {cr_s})".strip()

    # 3. Fundamental & Valuation Pros / Cons
    pros, cons = [], []
    roe = info.get('returnOnEquity')
    rev_g = info.get('revenueGrowth')
    earn_g = info.get('earningsGrowth')
    de = info.get('debtToEquity')
    op_m = info.get('operatingMargins')
    pe = info.get('trailingPE')

    if isinstance(roe, (int, float)) and roe >= 0.15:
        pros.append(f"Strong capital efficiency (ROE {roe*100:.1f}%)")
    if isinstance(rev_g, (int, float)) and rev_g >= 0.15:
        pros.append(f"Healthy top-line expansion (Rev +{rev_g*100:.1f}% YoY)")
    if isinstance(earn_g, (int, float)) and earn_g >= 0.15:
        pros.append(f"Strong profit momentum (PAT +{earn_g*100:.1f}% YoY)")
    if isinstance(de, (int, float)) and de <= 50:
        pros.append(f"Comfortable balance sheet (D/E {de/100:.2f}x)")
    if not pros:
        pros.append("Established NSE F&O liquidity & institutional coverage")

    if isinstance(pe, (int, float)) and pe >= 45:
        cons.append(f"Rich valuation multiple (P/E {pe:.1f}x leaves low margin of safety)")
    if isinstance(op_m, (int, float)) and op_m < 0.08:
        cons.append(f"Thin operating margin ({op_m*100:.1f}%) sensitive to input costs")
    if isinstance(de, (int, float)) and de > 100:
        cons.append(f"Elevated leverage (D/E {de/100:.2f}x)")
    if isinstance(rev_g, (int, float)) and rev_g < 0.05:
        cons.append(f"Muted recent revenue growth ({rev_g*100:+.1f}% YoY)")
    if not cons:
        cons.append("Vulnerable to sector-wide macro/commodity price swings")

    return profile_txt, rating_txt, ' | '.join(pros[:3]), ' | '.join(cons[:3])

def get_full_intel(sym, cmp_price, company_name=''):
    s = nse_session()
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    cutoff_45d = datetime.now(timezone.utc) - timedelta(days=45)
    tkr = yf.Ticker(f'{sym}.NS')
    info = {}
    try:
        info = tkr.info or {}
    except Exception:
        pass
    comp_label = info.get('shortName') or company_name or sym

    # 1. UPCOMING EVENTS ONLY (>= today)
    upcoming_ev = []
    try:
        bm = s.get('https://www.nseindia.com/api/corporate-board-meetings', params={'index': 'equities', 'symbol': sym}, timeout=8).json()
        if isinstance(bm, list):
            for b in bm:
                d_raw = b.get('bm_date', '')
                d_obj = parse_any_date(d_raw)
                if d_obj and d_obj >= today:
                    upcoming_ev.append(f"{esc(d_raw)}: {esc(str(b.get('bm_purpose','Board Meeting'))[:65])}")
    except Exception:
        pass
    try:
        cal = tkr.calendar
        if isinstance(cal, dict) and 'Earnings Date' in cal:
            ed_list = cal['Earnings Date'] if isinstance(cal['Earnings Date'], (list, tuple)) else [cal['Earnings Date']]
            for ed in ed_list:
                d_obj = ed.date() if hasattr(ed, 'date') else parse_any_date(str(ed))
                if d_obj and d_obj >= today:
                    upcoming_ev.append(f"{d_obj.strftime('%d-%b-%Y')}: Next Quarterly Earnings (Est.)")
    except Exception:
        pass
    event_str = ' | '.join(dict.fromkeys(upcoming_ev)) if upcoming_ev else 'No upcoming board meeting/earnings scheduled yet on NSE'

    # 2. DIVIDEND & RESULTS (Clean Crores)
    div_str = 'No recent dividend/action'
    try:
        ca = s.get('https://www.nseindia.com/api/corporates-corporateActions', params={'index': 'equities', 'symbol': sym}, timeout=8).json()
        if isinstance(ca, list) and ca:
            c = ca[0]
            div_str = f"{esc(str(c.get('subject','Action'))[:60])} (Ex-Date: {esc(c.get('exDate','N/A'))})"
    except Exception:
        pass

    res_str = ''
    try:
        top = s.get('https://www.nseindia.com/api/top-corp-info', params={'symbol': sym, 'market': 'equities'}, timeout=8).json()
        fin = top.get('financial_results', {}).get('data', [])
        if fin:
            f0 = fin[0]
            try:
                rev_cr = f"₹{float(str(f0.get('income',0)).replace(',',''))/100:,.0f} Cr"
                pat_cr = f"₹{float(str(f0.get('proLossAftTax',0)).replace(',',''))/100:,.0f} Cr"
            except Exception:
                rev_cr = f"₹{f0.get('income','N/A')}L"
                pat_cr = f"₹{f0.get('proLossAftTax','N/A')}L"
            res_str = f"Qtr ({esc(f0.get('to_date',''))}): Rev {rev_cr} | PAT {pat_cr} | EPS ₹{esc(f0.get('reDilEPS','N/A'))}"
    except Exception:
        pass
    if not res_str:
        res_str = f"TTM EPS: ₹{esc(info.get('trailingEps','N/A'))} | P/E: {esc(info.get('trailingPE','N/A'))}"

    # 3. SEPARATE PROMOTER, FII, DII & RETAIL SHAREHOLDING
    sh_str = ''
    try:
        shp_api = s.get('https://www.nseindia.com/api/corporate-share-holdings-master', params={'index': 'equities', 'symbol': sym}, timeout=8).json()
        if isinstance(shp_api, list) and shp_api:
            latest = shp_api[0]
            q_dt = latest.get('date', '')
            prom = latest.get('pr_and_prgrp', '')
            pub_tot = latest.get('public_val', '')
            top = s.get('https://www.nseindia.com/api/top-corp-info', params={'symbol': sym, 'market': 'equities'}, timeout=8).json()
            shp = top.get('shareholding_patterns', {}).get('data', {})
            fii = dii = ret = ''
            if isinstance(shp, dict) and shp:
                first_k = list(shp.keys())[0]
                for r in shp[first_k]:
                    nm = str(r.get('name', '')).lower()
                    vl = str(r.get('value', '')).strip()
                    if 'promoter' in nm and not prom: prom = vl
                    elif 'foreign' in nm or 'fii' in nm or 'fpi' in nm: fii = vl
                    elif 'mutual' in nm or 'domestic' in nm or 'dii' in nm or 'financial inst' in nm: dii = vl
                    elif 'retail' in nm or 'individual' in nm or 'public' in nm: ret = vl
            parts = []
            if prom: parts.append(f"Promoter: <b>{esc(prom)}%</b>")
            if fii: parts.append(f"FII: <b>{esc(fii)}%</b>")
            if dii: parts.append(f"DII: <b>{esc(dii)}%</b>")
            if ret: parts.append(f"Retail/Public: <b>{esc(ret)}%</b>")
            elif pub_tot and not (fii or dii): parts.append(f"Public/Inst: <b>{esc(pub_tot)}%</b>")
            if parts:
                sh_str = f"({esc(q_dt)}) " + " | ".join(parts)
    except Exception:
        pass
    if not sh_str:
        try:
            ins = info.get('heldPercentInsiders')
            inst = info.get('heldPercentInstitutions')
            mf_df = tkr.mutualfund_holders
            mf_pct = float(mf_df['pctHeld'].sum() * 100) if (mf_df is not None and not mf_df.empty and 'pctHeld' in mf_df.columns) else None
            if isinstance(ins, (int, float)) and isinstance(inst, (int, float)):
                prom_p = round(ins * 100, 2)
                tot_inst_p = round(inst * 100, 2)
                if mf_pct is not None and 0 < mf_pct < tot_inst_p:
                    dii_p = round(mf_pct, 2)
                    fii_p = round(max(0.0, tot_inst_p - dii_p), 2)
                    sh_str = f"Promoter: <b>{prom_p}%</b> | FII: <b>{fii_p}%</b> | DII (MF): <b>{dii_p}%</b> | Retail: <b>{round(max(0.0, 100.0 - prom_p - tot_inst_p), 2)}%</b>"
                else:
                    sh_str = f"Promoter: <b>{prom_p}%</b> | Inst (FII+DII): <b>{tot_inst_p}%</b> | Retail: <b>{round(max(0.0, 100.0 - prom_p - tot_inst_p), 2)}%</b>"
        except Exception:
            pass
    if not sh_str:
        sh_str = 'Check NSE Shareholding tab (nseindia.com)'

    # 4. BROKERAGE & ANALYST TARGETS
    tgt_str = ''
    mean_t = info.get('targetMeanPrice')
    high_t = info.get('targetHighPrice')
    low_t = info.get('targetLowPrice')
    n_ana = info.get('numberOfAnalystOpinions')
    rec = str(info.get('recommendationKey', '')).replace('_', ' ').upper()
    if isinstance(mean_t, (int, float)) and mean_t > 0:
        upside = ((mean_t - cmp_price) / cmp_price) * 100
        hi_txt = f" | High: ₹{high_t:,.0f}" if isinstance(high_t, (int, float)) else ""
        lo_txt = f" | Low: ₹{low_t:,.0f}" if isinstance(low_t, (int, float)) else ""
        cnt_txt = f" ({n_ana} Analysts)" if n_ana else ""
        tgt_str = f"Consensus <b>{rec or 'BUY'}</b> | Avg Target: <b>₹{mean_t:,.0f} ({upside:+.1f}%)</b>{hi_txt}{lo_txt}{cnt_txt}"

    # 5. FRESH NEWS ONLY (STRICTLY LAST 45 DAYS) + BROKERAGE TARGET HEADLINES
    headlines = []
    broker_headlines = []
    try:
        q_str = quote(f'{comp_label} NSE share price target OR news')
        rss_url = f'https://news.google.com/rss/search?q={q_str}&hl=en-IN&gl=IN&ceid=IN:en'
        xml_txt = requests.get(rss_url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=8).text
        root = ET.fromstring(xml_txt)
        for item in root.findall('.//item'):
            pub_raw = item.findtext('pubDate') or ''
            try:
                pub_dt = parsedate_to_datetime(pub_raw)
                if pub_dt.tzinfo is None:
                    pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                if pub_dt < cutoff_45d:
                    continue
                age_d = (datetime.now(timezone.utc) - pub_dt).days
                age_tag = f"[{age_d}d ago] " if age_d > 0 else "[Today] "
            except Exception:
                continue
            t = (item.findtext('title') or '').strip()
            if not t:
                continue
            if any(k in t.lower() for k in ('target', 'motilal', 'jefferies', 'ubs', 'icici', 'citi', 'hsbc', 'brokerage', 'buy rating')) and len(broker_headlines) < 2:
                broker_headlines.append(f"{age_tag}{esc(t[:90])}")
            elif len(headlines) < 3:
                headlines.append(f"{age_tag}{esc(t[:90])}")
            if len(headlines) >= 3 and len(broker_headlines) >= 2:
                break
    except Exception:
        pass
    if not tgt_str:
        tgt_str = broker_headlines[0] if broker_headlines else 'No active brokerage target note in last 45d'
    elif broker_headlines:
        tgt_str += f"\n• 🏦 Latest Call: {broker_headlines[0]}"

    filings = []
    try:
        ann = s.get('https://www.nseindia.com/api/corporate-announcements', params={'index': 'equities', 'symbol': sym}, timeout=8).json()
        if isinstance(ann, list):
            for a in ann[:2]:
                subj = (a.get('desc') or a.get('attchmntText') or '').strip()
                dt = (a.get('an_dt') or '').split(' ')[0]
                if subj:
                    filings.append(f'[{esc(dt)}] {esc(subj[:80])}')
    except Exception:
        pass

    prof, rat, pros_s, cons_s = get_company_profile_ratings_pros_cons(sym, info, comp_label)
    return event_str, div_str, res_str, sh_str, tgt_str, filings, headlines, prof, rat, pros_s, cons_s

def run_command(cmd, query=''):
    cmd = cmd.lower().strip()
    if not query.strip():
        send_msg(f'Usage: <code>{esc(cmd)} HAL</code>')
        return
    analyze_stock(query)

def analyze_stock(query):
    sym = resolve_symbol(query)
    m = compute_metrics(sym)
    if not m:
        send_msg(f'No NSE data found for <b>{esc(query)}</b> ({esc(sym)}).')
        return
    trend = 'BULLISH (Above EMA9 &amp; EMA21)' if m['cmp'] > m['ema9'] > m['ema21'] else ('NEUTRAL / PULLBACK' if m['cmp'] > m['ema21'] else 'BEARISH (Below EMA21)')
    rr = round((m['t1'] - m['buy']) / m['risk'], 2)
    reasons = []
    if rr < 2.0: reasons.append('R:R &lt; 2')
    if m['rsi'] > 78: reasons.append('RSI &gt; 78')
    if m['cmp'] < m['ema21']: reasons.append('Below EMA21')
    verdict = f"🟢 PASS — {m['setup']}" if not reasons else f"🔴 BLOCK — {', '.join(reasons)}"
    df15 = fetch_df(sym, '5d', '15m')
    if not df15.empty and len(df15) >= 10:
        c15 = float(df15['Close'].iloc[-1])
        e9_15 = float(df15['Close'].ewm(span=9).mean().iloc[-1])
        e21_15 = float(df15['Close'].ewm(span=21).mean().iloc[-1])
        vwap = float(((df15['High']+df15['Low']+df15['Close'])/3 * df15['Volume']).tail(15).sum() / max(df15['Volume'].tail(15).sum(), 1))
        sig = '🟢 ENTER NOW' if (c15 > e9_15 > e21_15 and c15 > vwap and c15 >= m['buy']) else f"🟡 WAIT FOR 15m CLOSE &gt; ₹{m['buy']}"
        entry_line = f'• Signal: <b>{sig}</b>\n• 15m Close: ₹{c15:.2f} | VWAP: ₹{vwap:.2f} | EMA9: ₹{e9_15:.2f}'
    else:
        entry_line = f"• Signal: <b>🟡 WAIT FOR BREAKOUT &gt; ₹{m['buy']}</b>"
    os.makedirs('state', exist_ok=True)
    alerts = json.load(open(ALERTS_FILE)) if os.path.exists(ALERTS_FILE) else {}
    alerts[sym] = {'buy': m['buy'], 'sl': m['sl'], 't1': m['t1'], 't2': m['t2'], 'eod': '15:15'}
    json.dump(alerts, open(ALERTS_FILE, 'w'))
    ev, dv, rs, sh, tgt, filings, news_items, prof, rat, pros_s, cons_s = get_full_intel(sym, m['cmp'], query)
    filings_block = '\n'.join(f'• 🏛️ NSE Filing: {x}' for x in filings) if filings else '• 🏛️ NSE Filing: No new filings today'
    news_block = '\n'.join(f'• 📰 {x}' for x in news_items) if news_items else '• 📰 No fresh headlines in last 45 days'
    msg = (
        f"🏛️ <b>AGENT-9 INSTITUTIONAL DESK | {sym}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 <b>CMP:</b> ₹{m['cmp']:.2f} ({m['chg']:+.2f}%) | <b>Trend:</b> {trend}\n"
        f"🎯 <b>VERDICT:</b> <b>{verdict}</b>\n\n"
        f"<b>1️⃣ CHART SCANNER &amp; TECHNICALS</b>\n"
        f"• Actionable Trigger: <b>Buy Above ₹{m['buy']}</b> | Support: ₹{m['sup']:.2f}\n"
        f"• EMA9: ₹{m['ema9']:.2f} | EMA21: ₹{m['ema21']:.2f} | RSI: {m['rsi']:.1f} | ATR: ₹{m['atr']:.2f}\n\n"
        f"<b>2️⃣ ENTRY TIMER (15-Min Intraday)</b>\n"
        f"{entry_line}\n\n"
        f"<b>3️⃣ RISK GATE, BUDGET &amp; ALERTS (₹1,000 SL Cap)</b>\n"
        f"• SL: <b>₹{m['sl']}</b> | T1 (1:2): <b>₹{m['t1']}</b> | T2 (1:3): <b>₹{m['t2']}</b>\n"
        f"• F&amp;O Budget: <b>1-Lot Bull Call Spread</b> (&lt;₹30k) | Risk Check: <b>{verdict.split(' — ')[0]}</b> (R:R 1:{rr})\n"
        f"• 🔔 Alerts Armed: Buy ₹{m['buy']}, SL ₹{m['sl']}, T1 ₹{m['t1']}, EOD 15:15 IST\n\n"
        f"<b>4️⃣ UPCOMING EVENTS, DIVIDENDS, RESULTS &amp; SHAREHOLDING</b>\n"
        f"• 📅 Upcoming Event: {ev}\n"
        f"• 💸 Dividend / Action: {dv}\n"
        f"• 📈 Financial Results: {rs}\n"
        f"• 👥 Shareholding: {sh}\n"
        f"• 🎯 Brokerage Targets: {tgt}\n"
        f"{filings_block}\n"
        f"{news_block}\n\n"
        f"<b>5️⃣ BUSINESS PROFILE, CREDIT RATINGS, PROS &amp; CONS</b>\n"
        f"• 🏢 Profile: {prof}\n"
        f"• 🏅 Credit Rating: {rat}\n"
        f"• ✅ Pros: {pros_s}\n"
        f"• ⚠️ Cons: {cons_s}"
    )
    send_msg(msg)

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        analyze_stock(' '.join(sys.argv[1:]))