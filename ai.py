"""Free-tier AI notes: gathers injuries, rest and weather, then asks Gemini to weigh them."""
import json, os, time, urllib.request
from datetime import datetime, timedelta, timezone

MODEL = "gemini-3.5-flash-lite"
PER_DAY = 12
ESPN = {"basketball_nba": "basketball/nba", "icehockey_nhl": "hockey/nhl",
        "americanfootball_nfl": "football/nfl", "baseball_mlb": "baseball/mlb"}
cache = {}

def get(url):
    if url not in cache:
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                cache[url] = json.load(r)
        except Exception as e:
            print(f"  facts unavailable: {e}")
            cache[url] = None
    return cache[url]

def norm(name):
    return name.lower().replace("los angeles", "la").replace(".", "").replace("\u00e9", "e").strip()

def when(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def facts(g):
    base = f"https://site.api.espn.com/apis/site/v2/sports/{ESPN[g['sport_key']]}"
    start = when(g["commence_time"])
    span = f"{start - timedelta(days=12):%Y%m%d}-{start + timedelta(days=1):%Y%m%d}"
    hurt, board = get(base + "/injuries"), get(f"{base}/scoreboard?dates={span}&limit=500")
    if hurt is None and board is None:
        return None
    teams, out = [g["away_team"], g["home_team"]], []
    for team in teams:
        entry = next((t for t in (hurt or {}).get("injuries", []) if norm(t.get("displayName", "")) == norm(team)), None)
        names = [f"{i['athlete']['displayName']} ({i.get('status', '?')})" for i in entry["injuries"][:12]] if entry else []
        out.append(f"{team} injuries: {', '.join(names) if names else 'not available'}")
        last, weather, record = None, None, None
        for e in (board or {}).get("events", []):
            comp = e["competitions"][0]
            if norm(team) not in [norm(c["team"]["displayName"]) for c in comp["competitors"]]:
                continue
            t = when(e["date"])
            for c in comp["competitors"]:
                if norm(c["team"]["displayName"]) == norm(team) and c.get("records"):
                    record = c["records"][0].get("summary")
            if t < start - timedelta(hours=6) and e.get("status", {}).get("type", {}).get("completed"):
                last = max(last or t, t)
            elif abs((t - start).total_seconds()) < 6 * 3600 and team == g["home_team"]:
                weather = e.get("weather")
        days = f"{(start - last).total_seconds() / 86400:.0f} days since last game" if last else "rest not available"
        out.append(f"{team}: {days}, record {record or 'not available'}")
        if team == g["home_team"]:
            w = f"{weather.get('displayValue', '')} {weather.get('temperature', '')}F".strip() if weather else "not available"
            out.append(f"Weather: {w}")
    return "\n".join(out)

def ask(key, prompt):
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode(),
        {"x-goog-api-key": key, "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        parts = json.load(r)["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()

def research(games, state, books):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("No GEMINI_API_KEY, skipping AI research.")
        return
    now = datetime.now(timezone.utc)
    today = datetime.now().date().isoformat()
    used = state.get("_ai_count", {}).get(today, 0)
    done = state.get("_ai", {})
    todo = []
    for g in games:
        hours = (when(g["commence_time"]) - now).total_seconds() / 3600
        odds = {b["key"]: {o["name"]: o["price"] for o in m["outcomes"]}
                for b in g["bookmakers"] for m in b["markets"] if m["key"] == "h2h"}
        sharp = odds.get("pinnacle")
        final = hours <= 2.5
        old = done.get(g["id"])
        if not 0 < hours <= 24 or not sharp or (old and (old["final"] or not final)):
            continue
        total = sum(1 / p for p in sharp.values())
        ev = max((odds[b][t] / sharp[t] / total - 1 for b in books if b in odds
                  for t in sharp if t in odds[b]), default=-1)
        todo.append(((not final, -ev), g, sharp, total, final))
    for _, g, sharp, total, final in sorted(todo, key=lambda x: x[0]):
        if used >= PER_DAY:
            break
        info = facts(g)
        if info is None:
            continue
        chances = ", ".join(f"{t} {1 / p / total:.0%}" for t, p in sharp.items())
        prompt = (f"{g['away_team']} at {g['home_team']}. Market win chances: {chances}.\n{info}\n"
                  "Use only these facts, never your memory of players or teams. Missing data is unknown, "
                  "not good news. In plain text under 110 words, write four lines starting Lean:, For:, "
                  "Against:, Verdict: (Worth a look or Pass). The market may already reflect this.")
        used += 1
        try:
            time.sleep(5)  # stay under the free per-minute limit
            done[g["id"]] = {"text": ask(key, prompt) + "\n\nFacts used:\n" + info, "links": [], "final": final,
                             "at": now.timestamp(), "start": g["commence_time"],
                             "m": f"{g['away_team']} at {g['home_team']}"}
        except Exception as e:
            print(f"  AI research failed: {e}")
    state["_ai"] = {i: v for i, v in done.items() if when(v["start"]) > now}
    state["_ai_count"] = {today: used}

def daily_picks(games, state):
    """One AI call that names the teams it thinks will win today."""
    key = os.environ.get("GEMINI_API_KEY")
    now = datetime.now(timezone.utc)
    today = datetime.now().date().isoformat()
    old = state.get("_daily", {})
    if not key or (old.get("day") == today and now.timestamp() - old.get("at", 0) < 6 * 3600):
        return
    slate = sorted((g for g in games if when(g["commence_time"]) > now
                    and when(g["commence_time"]).astimezone().date().isoformat() == today),
                   key=lambda g: g["commence_time"])[:15]
    blocks = [f"GAME: {g['away_team']} at {g['home_team']} ({g['sport_key']})\n{info}"
              for g in slate if (info := facts(g))]
    if not blocks:
        return
    prompt = ("Pick up to 3 teams you think are most likely to play well enough to WIN today. Judge the "
              "matchup, not betting price. Use the facts below first. You may add general knowledge of "
              "players and styles, but it can be outdated, so label it 'background' and never claim who "
              "is playing or on which team from memory. For each: team, confidence (low, medium, high), "
              "two short reasons and the main risk. Plain text, under 220 words. Fewer picks is fine.\n\n"
              + "\n\n".join(blocks))
    try:
        state["_daily"] = {"day": today, "at": now.timestamp(), "text": ask(key, prompt)}
    except Exception as e:
        print(f"  daily picks failed: {e}")
