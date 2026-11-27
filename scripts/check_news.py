import json
from nsepython import nsefetch

def check_news_and_ban():
    with open("state/candidates.json", encoding="utf-8") as f:
        candidates = json.load(f)
    try:
        banned = set(nsefetch("https://www.nseindia.com/api/fo-ban-securities").get("data", []))
    except Exception:
        banned = set()
    return [{"symbol": c["symbol"].upper(), "in_fo_ban": c["symbol"].upper() in banned} for c in candidates]

if __name__ == "__main__":
    print(json.dumps(check_news_and_ban(), indent=2))
