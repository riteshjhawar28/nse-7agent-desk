@echo off
cd /d D:\nse-7agent-desk
title NSE All-Agent Desk (Hybrid PC + GitHub Synced)
echo Syncing latest state from GitHub so no duplicate alerts fire...
git pull --rebase origin main
python -c "import json, os; from datetime import datetime; p='state/alerted_today.json'; t=datetime.now().strftime('%Y-%m-%d'); d=json.load(open(p)) if os.path.exists(p) else {}; d={'date':t,'symbols':d.get('symbols',[]),'pc_active':True} if d.get('date')==t else {'date':t,'symbols':[],'pc_active':True}; json.dump(d,open(p,'w'),indent=2)"
git add state/alerted_today.json
git diff --staged --quiet || git commit -m "chore: mark PC desk active for today"
git push origin main
python scripts\run_continuous.py
pause