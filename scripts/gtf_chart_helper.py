import os
import requests
import yfinance as yf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

def send_gtf_chart_alert(caption: str, symbol: str = "", prices=None, entry: float = None, sl: float = None, target: float = None):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print(caption)
        return

    chart_path = None
    try:
        clean = (symbol or "").replace(".NS", "").replace(".BO", "").strip()
        df = None
        if clean:
            raw = yf.download(f"{clean}.NS", period="5d", interval="15m", progress=False, auto_adjust=True)
            if raw is not None and not raw.empty:
                if hasattr(raw.columns, "nlevels") and raw.columns.nlevels > 1:
                    raw.columns = raw.columns.get_level_values(0)
                df = raw.dropna(subset=["Open", "High", "Low", "Close"]).tail(60).copy()

        if df is not None and len(df) > 5:
            fig, ax = plt.subplots(figsize=(9, 4.5))
            opens = df["Open"].astype(float).tolist()
            highs = df["High"].astype(float).tolist()
            lows = df["Low"].astype(float).tolist()
            closes = df["Close"].astype(float).tolist()
            labels = [idx.strftime("%d %H:%M") if hasattr(idx, "strftime") else str(i) for i, idx in enumerate(df.index)]

            for i in range(len(closes)):
                is_bull = closes[i] >= opens[i]
                color = "#16a34a" if is_bull else "#dc2626"
                ax.plot([i, i], [lows[i], highs[i]], color=color, linewidth=1.0)
                body_low = min(opens[i], closes[i])
                body_h = max(abs(closes[i] - opens[i]), 0.05)
                ax.add_patch(Rectangle((i - 0.32, body_low), 0.64, body_h, facecolor=color, edgecolor=color, alpha=0.85))

            if len(closes) >= 20:
                ema20 = df["Close"].astype(float).ewm(span=20, adjust=False).mean().tolist()
                ax.plot(range(len(ema20)), ema20, color="#2563eb", linewidth=1.3, label="EMA 20")

            if entry is not None and sl is not None:
                z_bot = min(float(entry), float(sl))
                z_top = max(float(entry), float(sl))
                ax.axhspan(z_bot, z_top, color="#22c55e", alpha=0.15, label="Zone (Entry–SL)")

            if entry is not None:
                ax.axhline(float(entry), color="#0284c7", linestyle="--", linewidth=1.2, label=f"Entry: {float(entry):.2f}")
            if sl is not None:
                ax.axhline(float(sl), color="#dc2626", linestyle=":", linewidth=1.2, label=f"SL: {float(sl):.2f}")
            if target is not None:
                ax.axhline(float(target), color="#15803d", linestyle="-.", linewidth=1.2, label=f"Target: {float(target):.2f}")

            step = max(1, len(labels) // 8)
            ticks = list(range(0, len(labels), step))
            ax.set_xticks(ticks)
            ax.set_xticklabels([labels[t] for t in ticks], rotation=25, ha="right", fontsize=8)
            ax.set_title(f"GTF 15m Chart — {clean}")
            ax.legend(loc="upper left", fontsize=8, ncol=2)
            ax.grid(True, alpha=0.25)
            fig.tight_layout()

            safe_sym = (clean or "alert").replace("/", "_")
            chart_path = f"/tmp/gtf_{safe_sym}.png"
            fig.savefig(chart_path, dpi=130)
            plt.close(fig)
    except Exception as e:
        print(f"[GTF] Chart render error ({symbol}): {e}")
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
