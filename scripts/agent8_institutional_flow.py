import json, logging
from datetime import datetime
from nsepython import nse_fiidii, nse_optionchain_scrapper
from send_alert import send_telegram

logging.getLogger("root").setLevel(logging.ERROR)

def get_fii_dii_summary() -> dict:
    try:
        raw = nse_fiidii("raw")
        out = {}
        for row in raw:
            cat = "FII" if "FII" in row.get("category", "") else "DII"
            out[cat] = {
                "date": row.get("date", ""),
                "buy_cr": float(str(row.get("buyValue", 0)).replace(",", "")),
                "sell_cr": float(str(row.get("sellValue", 0)).replace(",", "")),
                "net_cr": float(str(row.get("netValue", 0)).replace(",", "")),
            }
        return out
    except Exception as e:
        return {"error": str(e)}

def analyze_index_oi(index_sym: str = "NIFTY") -> dict:
    try:
        oc = nse_optionchain_scrapper(index_sym)
        records = oc.get("records", {})
        spot = float(records.get("underlyingValue", 0))
        expiry = records.get("expiryDates", [""])[0]
        rows = [r for r in records.get("data", []) if r.get("expiryDate") == expiry]

        tot_ce_oi, tot_pe_oi = 0, 0
        chg_ce_oi, chg_pe_oi = 0, 0
        for r in rows:
            ce = r.get("CE", {})
            pe = r.get("PE", {})
            tot_ce_oi += int(ce.get("openInterest", 0) or 0)
            tot_pe_oi += int(pe.get("openInterest", 0) or 0)
            chg_ce_oi += int(ce.get("changeinOpenInterest", 0) or 0)
            chg_pe_oi += int(pe.get("changeinOpenInterest", 0) or 0)

        pcr = round(tot_pe_oi / max(tot_ce_oi, 1), 2)
        net_oi_chg_pct = round(((chg_pe_oi + chg_ce_oi) / max(tot_pe_oi + tot_ce_oi, 1)) * 100, 2)

        if pcr >= 1.15 and chg_pe_oi > chg_ce_oi:
            regime = f"Long Buildup (+{abs(net_oi_chg_pct)}% OI) | PCR: {pcr} (Bullish Put Writing)"
        elif pcr <= 0.80 and chg_ce_oi > chg_pe_oi:
            regime = f"Short Buildup (+{abs(net_oi_chg_pct)}% OI) | PCR: {pcr} (Bearish Call Writing)"
        elif pcr > 1.0 and chg_ce_oi < 0:
            regime = f"Short Covering ({net_oi_chg_pct}% OI) | PCR: {pcr} (Call Unwinding)"
        else:
            regime = f"Range / Balanced Flow ({net_oi_chg_pct}% OI) | PCR: {pcr}"

        return {"symbol": index_sym, "spot": spot, "expiry": expiry, "pcr": pcr, "regime": regime}
    except Exception as e:
        return {"symbol": index_sym, "error": str(e)}

def run_institutional_flow(send_tg: bool = True) -> dict:
    fii_dii = get_fii_dii_summary()
    nifty_oi = analyze_index_oi("NIFTY")
    bnf_oi = analyze_index_oi("BANKNIFTY")
    report = {"timestamp": datetime.now().strftime("%Y-%m-%d %H:%M IST"), "fii_dii": fii_dii, "nifty": nifty_oi, "banknifty": bnf_oi}

    with open("state/institutional_flow.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    if send_tg:
        fii_net = fii_dii.get("FII", {}).get("net_cr", "N/A")
        dii_net = fii_dii.get("DII", {}).get("net_cr", "N/A")
        fii_dt = fii_dii.get("FII", {}).get("date", "Latest")
        msg = (
            f"🏛️ *INSTITUTIONAL FLOW & OI PULSE*\n"
            f"• *Cash Flow ({fii_dt}):* `FII ₹{fii_net} Cr` | `DII ₹{dii_net} Cr`\n"
            f"• *NIFTY ({nifty_oi.get('spot', 0)}):* `{nifty_oi.get('regime', 'N/A')}`\n"
            f"• *BANKNIFTY ({bnf_oi.get('spot', 0)}):* `{bnf_oi.get('regime', 'N/A')}`"
        )
        send_telegram(msg)

    return report

if __name__ == "__main__":
    print(json.dumps(run_institutional_flow(send_tg=True), indent=2))