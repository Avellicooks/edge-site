"""Edge scanner: finds +EV moneylines against Pinnacle's no-vig price.
Setup: double-click this file and paste your free the-odds-api.com key once.
Leave the window open. It does not place bets.
"""
import csv, json, os, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

os.chdir(os.path.dirname(os.path.abspath(__file__)))  # keep files beside the script
KEY = ""
BOOKS = ["betmgm", "williamhill_us"]  # williamhill_us = Caesars. Use books you can legally bet at.
SHARP = "pinnacle"
SPORTS = ["basketball_nba", "icehockey_nhl", "americanfootball_nfl", "baseball_mlb"]
HOURS_BETWEEN_SCANS = 6   # free plan. On a paid plan, try 0.25
MIN_EV, MAX_EV = 0.02, 0.08
MAX_PICKS_PER_DAY = 3
BANKROLL, UNIT_PCT = 1000, 0.01
PICKS, STATE = "picks.csv", "state.json"
FIELDS = ["day", "game_id", "sport", "game", "start", "pick", "book", "odds",
          "fair_pct", "ev_pct", "stake", "close_fair_pct", "clv_pct"]

def american(d):
    return f"+{round((d - 1) * 100)}" if d >= 2 else f"-{round(100 / (d - 1))}"

def fetch(sport):
    q = urllib.parse.urlencode({"apiKey": KEY, "markets": "h2h", "oddsFormat": "decimal",
                                "bookmakers": ",".join([SHARP] + BOOKS)})
    url = f"https://api.the-odds-api.com/v4/sports/{sport}/odds?{q}"
    with urllib.request.urlopen(url, timeout=30) as r:
        print(f"  {sport}: credits left {r.headers.get('x-requests-remaining')}")
        return json.load(r)

def prices(book):
    for m in book["markets"]:
        if m["key"] == "h2h" and len(m["outcomes"]) == 2:
            return {o["name"]: o["price"] for o in m["outcomes"]}
    return None

def load():
    rows, last = [], {}
    if os.path.exists(PICKS):
        with open(PICKS, newline="") as f:
            rows = list(csv.DictReader(f))
    if os.path.exists(STATE):
        with open(STATE) as f:
            last = json.load(f)
    return rows, last

def scan():
    rows, last = load()
    now = datetime.now(timezone.utc)
    today = datetime.now().date().isoformat()
    found = []
    for sport in SPORTS:
        try:
            games = fetch(sport)
        except Exception as e:
            print(f"  {sport}: failed ({e})")
            continue
        for g in games:
            start = datetime.fromisoformat(g["commence_time"].replace("Z", "+00:00"))
            if not now < start < now + timedelta(hours=24):
                continue  # skip live games and games more than a day away
            books = {b["key"]: prices(b) for b in g["bookmakers"]}
            sharp = books.get(SHARP)
            if not sharp:
                continue
            total = sum(1 / p for p in sharp.values())
            fair = {team: (1 / p) / total for team, p in sharp.items()}
            # closing value: keep updating until the game starts
            for r in rows:
                if r["game_id"] == g["id"] and r["pick"] in fair:
                    q = fair[r["pick"]]
                    d = float(r["odds"])
                    d = 1 + d / 100 if d > 0 else 1 - 100 / d
                    r["close_fair_pct"] = round(q * 100, 2)
                    r["clv_pct"] = round((q * d - 1) * 100, 2)
            for book in BOOKS:
                for team, d in (books.get(book) or {}).items():
                    if team not in fair:
                        continue
                    k = f"{g['id']}|{book}|{team}"
                    if k in last and last[k] != d:
                        print(f"  MOVE {team} at {book}: {american(last[k])} -> {american(d)}")
                    last[k] = d
                    ev = fair[team] * d - 1
                    if ev > MAX_EV:
                        print(f"  CHECK BY HAND {team} at {book}: {ev:.1%} looks too good")
                    elif ev >= MIN_EV:
                        found.append((ev, g, sport, start, team, book, d, fair[team]))
    taken = {r["game_id"] for r in rows}
    count = sum(r["day"] == today for r in rows)
    for ev, g, sport, start, team, book, d, q in sorted(found, key=lambda x: -x[0]):
        if count >= MAX_PICKS_PER_DAY:
            break
        if g["id"] in taken:
            continue
        kelly = ev / (d - 1) * 0.25
        stake = round(BANKROLL * min(kelly, UNIT_PCT), 2)
        row = dict(zip(FIELDS, [today, g["id"], sport, f"{g['away_team']} at {g['home_team']}",
                   start.astimezone().strftime("%m/%d %I:%M %p"), team, book, american(d),
                   round(q * 100, 2), round(ev * 100, 2), stake, "", ""]))
        rows.append(row)
        taken.add(g["id"])
        count += 1
        print(f"\a  PICK: {team} {row['odds']} at {book} | EV {ev:.1%} | bet ${stake} | {row['start']}")
    with open(PICKS, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    with open(STATE, "w") as f:
        json.dump(last, f)
    print(f"Scan done. {count} pick(s) today.")

if __name__ == "__main__":
    if os.path.exists("key.txt"):
        with open("key.txt") as f:
            KEY = f.read().strip()
    if not KEY:
        KEY = input("Paste your the-odds-api.com key, then press Enter: ").strip()
        with open("key.txt", "w") as f:
            f.write(KEY)
    while True:
        print(datetime.now().strftime("%a %I:%M %p"), "scanning...")
        try:
            scan()
        except Exception as e:
            print(f"Scan failed: {e}. If picks.csv is open, close it.")
        time.sleep(HOURS_BETWEEN_SCANS * 3600)
