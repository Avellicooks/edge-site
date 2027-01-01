"""Runs one scan and writes public/index.html."""
import html, os
from datetime import datetime, timedelta, timezone
import edge_scanner as s

s.KEY = os.environ["ODDS_API_KEY"]
seen, real_fetch, failed = [], s.fetch, []

def fetch(sport):
    try:
        games = real_fetch(sport)
    except Exception:
        failed.append(sport)
        raise
    seen.extend(games)
    return games

s.fetch = fetch
s.scan()
now = datetime.now(timezone.utc)
esc = lambda x: html.escape(str(x))

def table(head, rows):
    if not rows:
        return "<p>Nothing right now.</p>"
    tr = lambda c, t: "<tr>" + "".join(f"<{t}>{esc(v)}</{t}>" for v in c) + "</tr>"
    return "<div><table>" + tr(head, "th") + "".join(tr(r, "td") for r in rows) + "</table></div>"

games = []
for g in seen:
    start = datetime.fromisoformat(g["commence_time"].replace("Z", "+00:00"))
    books = {b["key"]: s.prices(b) for b in g["bookmakers"]}
    sharp = books.get(s.SHARP)
    if not sharp or not now < start < now + timedelta(hours=24):
        continue
    total = sum(1 / p for p in sharp.values())
    for team, p in sharp.items():
        q = 1 / p / total
        offers = [(books[b][team], b) for b in s.BOOKS if team in (books.get(b) or {})]
        best = max(offers) if offers else None
        games.append([f"{g['away_team']} at {g['home_team']}", start.astimezone().strftime("%m/%d %I:%M %p"),
                      team, f"{q:.1%}", f"{s.american(best[0])} {best[1]}" if best else "none",
                      f"{q * best[0] - 1:+.1%}" if best else ""])

today = datetime.now().date().isoformat()
picks = [[r["pick"], r["game"], r["odds"], r["book"], r["ev_pct"] + "%" if isinstance(r["ev_pct"], str) else f"{r['ev_pct']}%", f"${r['stake']}"]
         for r in s.load()[0] if r["day"] == today]
warn = f"<p><b>Scan failed for: {esc(', '.join(failed))}</b></p>" if failed else ""
os.makedirs("public", exist_ok=True)
with open("public/index.html", "w", encoding="utf-8") as f:
    f.write(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Edge Scanner</title>
<style>:root{{color-scheme:light dark}}body{{font:15px system-ui;max-width:820px;margin:auto;padding:16px}}
div{{overflow-x:auto}}td,th{{padding:6px;text-align:left;border-bottom:1px solid #8886;white-space:nowrap}}table{{border-collapse:collapse}}</style></head><body>
<h1>Edge Scanner</h1><p>Updated {datetime.now():%m/%d %I:%M %p} Pacific. Prices may have moved.</p>{warn}
<h2>Today\u2019s picks</h2>{table(["Pick", "Game", "Odds", "Book", "EV", "Stake"], picks)}
<h2>Games in the next 24 hours</h2>{table(["Game", "Start", "Team", "Fair chance", "Best price", "EV"], games)}
</body></html>""")
