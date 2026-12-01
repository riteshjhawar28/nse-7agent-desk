import os
import requests
import yfinance as yf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def send_gtf_chart_alert(caption: str, symbol: str = "", prices=None, entry: float = None, sl: float = None, target: float = None):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print(caption)
        return

    chart_path = None
    try:
        series = list(prices) if prices is not None and len(prices) > 1 else []
        if not series and symbol:
            ticker = symbol if symbol.endswith(".NS") else f"{symbol}.NS"
            df = yf.download(ticker, period="5d", interval="15m", progress=False, auto_adjust=True)
            if df is not None and not df.empty and "Close" in df:
                close_col = df["Close"].iloc[:, 0] if hasattr(df["Close"], "ndim") and df["Close"].ndim > 1 else df["Close"]
                series = close_col.dropna().tail(60).tolist()

        if len(series) > 1:
            fig, ax = plt.subplots(figsize=(8, 4))
            ax.plot(range(len(series)), series, linewidth=1.6, label=f"{symbol} 15m Close")
            if entry is not None:
                ax.axhline(float(entry), linestyle="--", linewidth=1.2, label=f"Entry: {entry}")
            if sl is not None:
                ax.axhline(float(sl), linestyle=":", linewidth=1.2, label=f"SL: {sl}")
            if target is not None:
                ax.axhline(float(target), linestyle="-.", linewidth=1.2, label=f"Target: {target}")
            ax.set_title(f"GTF Setup — {symbol}")
            ax.legend(loc="best", fontsize=8)
            ax.grid(True, alpha=0.25)
            fig.tight_layout()
            chart_path = f"/tmp/gtf_{symbol or 'alert'}.png"
            fig.savefig(chart_path, dpi=120)
            plt.close(fig)
    except Exception as e:
        print(f"[GTF] Chart render skipped ({e})")
        chart_path = None

    if chart_path and os.path.exists(chart_path):
        try:
            url = f"https://api.telegram.org/bot{token}/sendPhoto"
            with open(chart_path, "rb") as img:
                resp = requests.post(
                    url,
                    data={"chat_id": chat_id, "caption": caption[:1000]},
                    files={"photo": img},
                    timeout=20,
                )
            if resp.ok:
                return
            print(f"[GTF] sendPhoto failed ({resp.status_code}): {resp.text[:200]}")
        except Exception as e:
            print(f"[GTF] sendPhoto error: {e}")

    requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": caption, "parse_mode": "Markdown"},
        timeout=10,
    )
