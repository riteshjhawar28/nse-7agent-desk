import json
import pandas as pd
import yfinance as yf

MAX_LOSS_INR = 1000.0
EST_CHARGES_INR = 60.0
SYMBOL_MAP = {"TATAMOTORS": "TMPV"}

def fetch_15m_data(symbol: str, days: int = 59) -> pd.DataFrame:
    nse_sym = SYMBOL_MAP.get(symbol, symbol)
    df = yf.download(f"{nse_sym}.NS", period=f"{days}d", interval="15m", progress=False, auto_adjust=False)
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.reset_index()
    df.columns = [str(c).lower() for c in df.columns]
    time_col = "datetime" if "datetime" in df.columns else df.columns[0]
    dt_series = pd.to_datetime(df[time_col])
    if dt_series.dt.tz is not None:
        dt_series = dt_series.dt.tz_convert("Asia/Kolkata")
    df["dt"] = dt_series
    df["ist_date"] = df["dt"].dt.date
    df["time_str"] = df["dt"].dt.strftime("%H:%M")
    return df[(df["time_str"] >= "09:15") & (df["time_str"] <= "15:29")].reset_index(drop=True)

def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ema9"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema21"] = df["close"].ewm(span=21, adjust=False).mean()
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    df["pv"] = tp * df["volume"]
    df["vwap"] = df.groupby("ist_date")["pv"].cumsum() / df.groupby("ist_date")["volume"].cumsum().replace(0, pd.NA)
    df["vol_ratio"] = df["volume"] / df["volume"].rolling(20).mean()
    or_bars = df[df["time_str"].isin(["09:15", "09:30"])]
    or_levels = or_bars.groupby("ist_date").agg(or_high=("high", "max"), or_low=("low", "min")).reset_index()
    return df.merge(or_levels, on="ist_date", how="left")

def backtest_symbol(symbol: str, days: int = 59) -> list:
    df = fetch_15m_data(symbol, days)
    if df.empty or len(df) < 30:
        return []
    df = add_indicators(df)
    nse_sym = SYMBOL_MAP.get(symbol, symbol)
    trades, in_trade, pos, traded_today = [], False, {}, set()

    for i in range(21, len(df)):
        row, prev = df.iloc[i], df.iloc[i - 1]
        t_str, d_key = row["time_str"], row["ist_date"]

        if in_trade:
            side, entry, sl, target, eff_qty = pos["side"], pos["entry"], pos["sl"], pos["target"], pos["eff_qty"]
            if t_str >= "15:15" or str(d_key) != pos["date"]:
                exit_px = float(row["open"])
                raw_pnl = ((exit_px - entry) if side == "BUY" else (entry - exit_px)) * eff_qty
                trades.append({**pos, "exit": round(exit_px, 2), "reason": "EOD_EXIT", "net_pnl": round(raw_pnl - EST_CHARGES_INR, 2)})
                in_trade = False
                continue
            sl_hit = (row["low"] <= sl) if side == "BUY" else (row["high"] >= sl)
            tgt_hit = (row["high"] >= target) if side == "BUY" else (row["low"] <= target)
            if sl_hit:
                raw_pnl = ((sl - entry) if side == "BUY" else (entry - sl)) * eff_qty
                trades.append({**pos, "exit": round(sl, 2), "reason": "SL_HIT", "net_pnl": round(max(raw_pnl - EST_CHARGES_INR, -MAX_LOSS_INR), 2)})
                in_trade = False
                continue
            if tgt_hit:
                raw_pnl = ((target - entry) if side == "BUY" else (entry - target)) * eff_qty
                trades.append({**pos, "exit": round(target, 2), "reason": "TARGET_1.5R", "net_pnl": round(raw_pnl - EST_CHARGES_INR, 2)})
                in_trade = False
                continue
            continue

        if d_key in traded_today or not ("09:45" <= t_str <= "11:15"):
            continue
        if pd.isna(row["vwap"]) or pd.isna(row["or_high"]) or pd.isna(row["vol_ratio"]) or row["vol_ratio"] < 1.3:
            continue

        price = float(row["close"])
        min_risk, max_risk = price * 0.004, price * 0.015

        if row["close"] > row["or_high"] and prev["close"] <= row["or_high"] and row["ema9"] > row["ema21"] and row["close"] > row["vwap"]:
            struct_sl = float(row["or_low"]) if (price - float(row["or_low"])) <= max_risk else float(row["low"])
            risk_pts = price - struct_sl
            if min_risk <= risk_pts <= max_risk:
                in_trade = True
                traded_today.add(d_key)
                pos = {"symbol": nse_sym, "date": str(d_key), "time": t_str, "side": "BUY", "entry": round(price, 2), "sl": round(struct_sl, 2), "target": round(price + 1.5 * risk_pts, 2), "risk_pts": round(risk_pts, 2), "eff_qty": round((MAX_LOSS_INR - EST_CHARGES_INR) / risk_pts, 2)}

        elif row["close"] < row["or_low"] and prev["close"] >= row["or_low"] and row["ema9"] < row["ema21"] and row["close"] < row["vwap"]:
            struct_sl = float(row["or_high"]) if (float(row["or_high"]) - price) <= max_risk else float(row["high"])
            risk_pts = struct_sl - price
            if min_risk <= risk_pts <= max_risk:
                in_trade = True
                traded_today.add(d_key)
                pos = {"symbol": nse_sym, "date": str(d_key), "time": t_str, "side": "SELL", "entry": round(price, 2), "sl": round(struct_sl, 2), "target": round(price - 1.5 * risk_pts, 2), "risk_pts": round(risk_pts, 2), "eff_qty": round((MAX_LOSS_INR - EST_CHARGES_INR) / risk_pts, 2)}
    return trades

if __name__ == "__main__":
    symbols = json.load(open("state/watchlist.json", encoding="utf-8"))
    all_trades = [t for s in symbols for t in backtest_symbol(s, 59)]
    if not all_trades:
        print("No trades matched criteria.")
    else:
        df_res = pd.DataFrame(all_trades)
        wins, losses = df_res[df_res["net_pnl"] > 0], df_res[df_res["net_pnl"] < 0]
        summary = {
            "days_tested": 59,
            "total_trades": len(df_res),
            "win_rate_pct": round(len(wins) / len(df_res) * 100, 1),
            "exit_breakdown": df_res["reason"].value_counts().to_dict(),
            "net_pnl_inr": round(float(df_res["net_pnl"].sum()), 2),
            "avg_win_inr": round(float(wins["net_pnl"].mean()), 2) if not wins.empty else 0,
            "avg_loss_inr": round(float(losses["net_pnl"].mean()), 2) if not losses.empty else 0,
            "worst_single_trade_inr": round(float(df_res["net_pnl"].min()), 2),
            "profit_factor": round(abs(wins["net_pnl"].sum() / min(losses["net_pnl"].sum(), -1)), 2),
        }
        json.dump({"summary": summary, "trades": all_trades}, open("state/backtest_results.json", "w", encoding="utf-8"), indent=2)
        print("\n=== MORNING 30m ORB BACKTEST (09:45-11:15 IST | 1:1.5 R:R | Rs 1K SL CAP) ===")
        print(json.dumps(summary, indent=2))
        print("\n=== SAMPLE TRADES ===")
        print(df_res[["symbol", "date", "time", "side", "entry", "sl", "target", "exit", "reason", "net_pnl"]].head(10).to_string(index=False))
