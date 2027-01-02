"""Runs one scan and writes public/index.html."""
import json, os, urllib.request
from datetime import datetime, timedelta, timezone
import edge_scanner as s
import ai

s.KEY = os.environ["ODDS_API_KEY"]
seen, real_fetch, failed = [], s.fetch, []
# up to 10 books cost the same as one region
ALL = ["betmgm", "williamhill_us", "draftkings", "fanduel", "betrivers", "fanatics", "espnbet", "kalshi", "polymarket_us"]
FEES = {"kalshi": 0.07, "polymarket_us": 0.11}

def fetch(sport):
    mine, s.BOOKS = s.BOOKS, ALL
    try:
        games = real_fetch(sport)
    except Exception:
        failed.append(sport)
        raise
    finally:
        s.BOOKS = mine
    seen.extend(games)
    return games

s.fetch = fetch

def read_state():
    try:
        with open(s.STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def upcoming():  # the events list does not use odds credits
    out = []
    for sport in s.SPORTS:
        try:
            url = f"https://api.the-odds-api.com/v4/sports/{sport}/events?apiKey={s.KEY}"
            with urllib.request.urlopen(url, timeout=30) as r:
                out += json.load(r)
        except Exception as e:
            print(f"  {sport} schedule failed ({e})")
    return out

state = read_state()
stamp = datetime.now(timezone.utc).timestamp()
checked = state.get("_checked", {})
starts = {g["id"]: datetime.fromisoformat(g["commence_time"].replace("Z", "+00:00")).timestamp() for g in upcoming()}
soon = [i for i, t in starts.items() if 0 < t - stamp <= 2.5 * 3600 and i not in checked]
morning = (os.environ.get("GEMINI_API_KEY") and datetime.now().hour >= 7
           and state.get("_daily", {}).get("day") != datetime.now().date().isoformat())
due = (morning or os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" or soon
       or stamp - state.get("_last", 0) > 12 * 3600)

if due:
    s.scan()
    new = read_state()
    kept = [g for g in state.get("_cache", []) if g["sport_key"] in failed]
    seen.extend(kept)
    new["_cache"], new["_failed"], new["_last"] = seen, failed, stamp
    new["_checked"] = {i: t for i, t in checked.items() if t > stamp}
    if not failed:
        new["_checked"].update({i: t for i, t in starts.items() if 0 < t - stamp <= 3 * 3600})
    ai.research(seen, new, s.BOOKS)
    ai.daily_picks(seen, new)
    with open(s.STATE, "w") as f:
        json.dump(new, f)
    state = new
else:
    print("No update due. Rebuilding the page from saved odds.")
    seen.extend(state.get("_cache", []))
    failed.extend(state.get("_failed", []))
    stamp = state.get("_last", stamp)
now = datetime.now(timezone.utc)
NAMES = {"betmgm": "BetMGM", "williamhill_us": "Caesars", "draftkings": "DraftKings", "fanduel": "FanDuel",
         "betrivers": "BetRivers", "fanatics": "Fanatics", "espnbet": "theScore Bet", "kalshi": "Kalshi",
         "polymarket_us": "Polymarket US"}

def net(book, d):  # exchange prices after an estimated trading fee
    p = 1 / d
    return 1 / (p + FEES.get(book, 0) * p * (1 - p))
SPORT = {"basketball_nba": "NBA", "icehockey_nhl": "NHL", "americanfootball_nfl": "NFL", "baseball_mlb": "MLB"}
games = []
for g in seen:
    start = datetime.fromisoformat(g["commence_time"].replace("Z", "+00:00"))
    books = {b["key"]: s.prices(b) for b in g["bookmakers"]}
    sharp = books.get(s.SHARP)
    if not sharp or not now < start < now + timedelta(days=7):
        continue
    total = sum(1 / p for p in sharp.values())
    teams = []
    for team, p in sharp.items():
        q = 1 / p / total
        offers = [(books[b][team], b) for b in s.BOOKS if team in (books.get(b) or {})]
        d, b = max(offers) if offers else (None, None)
        all_prices = {NAMES[k]: [net(k, books[k][team]), s.american(net(k, books[k][team]))]
                      for k in ALL if team in (books.get(k) or {})}
        teams.append({"all": all_prices, "n": team, "q": q, "d": d, "o": s.american(d) if d else "none",
                      "b": NAMES.get(b, b or ""), "ev": q * d - 1 if d else None,
                      "need": s.american((1 + s.MIN_EV) / q)})
    games.append({"id": g["id"], "s": SPORT.get(g["sport_key"], g["sport_key"]), "t": start.timestamp() * 1000,
                  "m": f"{g['away_team']} at {g['home_team']}", "teams": teams})

data = json.dumps({"games": games, "failed": failed, "updated": stamp * 1000,
                   "min": s.MIN_EV, "max": s.MAX_EV, "bank": s.BANKROLL,
                   "unit": s.UNIT_PCT,
                   "ai": state.get("_ai", {}), "daily": state.get("_daily"), "books": list(NAMES.values()), "mine": [NAMES[k] for k in s.BOOKS]}).replace("<", "\\u003c")

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Edge Scanner</title>
<style>
:root{--bg:#edf1f4;--card:#fff;--ink:#132033;--mute:#5b6a7d;--line:#d3dbe4;--go:#0a7d52;--hi:#2456c7}
@media(prefers-color-scheme:dark){:root{--bg:#0e1726;--card:#172338;--ink:#e8eef7;--mute:#9aabc2;--line:#2b3b55;--go:#48d597;--hi:#86aaff;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.4 system-ui,sans-serif}
main{max-width:860px;margin:auto;padding:16px}h1{font-size:34px;margin:8px 0 0}p{color:var(--mute);margin:4px 0}
.bar{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}
button,input,select{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px}
button{cursor:pointer}button[aria-pressed=true]{background:var(--hi);border-color:var(--hi);color:var(--bg)}
input{width:130px}
article{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin:12px 0}
article.value{border:2px solid var(--go)}
.row{display:grid;grid-template-columns:1fr auto;gap:2px 12px;margin-top:12px}
.meter{grid-column:1/-1;height:8px;background:var(--line);border-radius:4px;overflow:hidden}
.meter i{display:block;height:100%;background:var(--hi)}
.go{color:var(--go);font-weight:700}small{color:var(--mute);grid-column:1/-1}
[hidden]{display:none!important}.menu button{flex:1 1 140px;padding:16px;font-weight:700}

body{background-image:linear-gradient(#0f2a4a,#0f2a4a);background-size:100% 190px;background-repeat:no-repeat}
main>h1{color:#fff;font-size:clamp(30px,8vw,46px);letter-spacing:-.02em;margin-top:18px}
#status{color:#b9cbe4;font-size:13px;margin-bottom:18px}
.bar{flex-wrap:nowrap;overflow-x:auto;padding-bottom:4px;margin:10px 0}.bar>*{flex:0 0 auto;white-space:nowrap}
button{border-radius:999px;transition:background .15s}button:focus-visible,select:focus-visible{outline:3px solid #f2b705;outline-offset:2px}
.menu{background:var(--card);border-radius:16px;padding:6px;box-shadow:0 6px 20px #0003}
.menu button{flex:1 0 auto;padding:12px 14px;border:0;border-radius:12px}
article{border-radius:18px;padding:18px;box-shadow:0 2px 10px #0000001a}
article h2{margin:0 0 6px;font-size:22px}
h3{font-size:16px;margin:18px 0 6px;padding-top:12px;border-top:1px solid var(--line)}
#picks p,#rank p{background:var(--bg);border-radius:10px;padding:10px 12px;margin:6px 0;color:var(--ink)}
#picks p.go,#winners p.go{color:var(--go);border-left:5px solid var(--go);padding-left:10px}
article.value{border:1px solid var(--line);border-left:7px solid var(--go)}
.meter{height:10px;border-radius:9px}summary{cursor:pointer;color:var(--hi);padding:6px 0}
</style></head><body><main>
<h1>Edge Scanner</h1><p id="status"></p>
<div class="bar menu" id="menu"></div>
<div class="bar" id="days"></div>
<div class="bar" id="sports"></div>
<article data-v="Picks"><h2>Today\u2019s AI picks</h2><p>Opinions on who wins, not proven value bets. Check who is playing.</p><div id="daily"></div></article>
<article data-v="Picks"><h2>Value picks</h2><div id="picks"></div></article>
<article data-v="Winners"><h2>Predicted winners</h2><div id="winners"></div></article>
<article data-v="AI research"><h2>AI research</h2><p>An AI\u2019s opinion on injury, rest and weather data. It can be wrong and is not a tested edge.</p><div id="ai"></div></article>
<div class="bar" data-v="All games" id="books"></div>
<article data-v="Best book"><strong>Which book has the best odds</strong><div id="rank"></div></article>
<div class="bar" data-v="All games"><select id="sort" aria-label="Sort games"><option value="ev">Best value first</option><option value="t">Soonest first</option></select>
<label>Bankroll $ <input id="bank" type="number" min="0"></label>
<button id="only" aria-pressed="false">Value bets only</button></div>
<div data-v="All games" id="list"></div>
<p>Fair chance is Pinnacle\u2019s price with the vig removed. It is an estimate, not a guarantee. Confirm every price in your sportsbook app.</p>
</main><script>
const D=__DATA__,$=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e};
let day='All week',sport='All',only=false,book='All books';
$('bank').value=D.bank;
try{$('bank').value=localStorage.getItem('bank')||D.bank}catch(e){}
const dayName=t=>new Date(t).toLocaleDateString([], {weekday:'short',month:'numeric',day:'numeric'});
const inDay=g=>g.t>Date.now()&&(sport==='All'||g.s===sport)&&(day==='All week'||dayName(g.t)===day);
const good=t=>t.ev!==null&&t.ev>=D.min&&t.ev<=D.max;
const best=g=>Math.max(...g.teams.map(t=>t.ev===null||t.ev>D.max?-1:t.ev));
function draw(){
 const bank=Math.max(0,+$('bank').value),list=$('list');list.textContent='';
 const shown=D.games.filter(g=>inDay(g)&&(!only||g.teams.some(good)))
  .sort((a,b)=>$('sort').value==='t'?a.t-b.t:best(b)-best(a));
 shown.forEach(g=>{
  const a=el('article','',g.teams.some(good)?'value':'');
  a.append(el('strong',g.m),el('p',g.s+', '+new Date(g.t).toLocaleString([], {weekday:'short',month:'numeric',day:'numeric',hour:'numeric',minute:'2-digit'})));
  g.teams.forEach(t=>{
   const r=el('div','','row'),m=el('div','','meter'),f=el('i');
   f.style.width=(t.q*100)+'%';m.append(f);
   r.append(el('span',t.n+', '+(t.q*100).toFixed(1)+'%'),el('span',book==='All books'?t.o+' '+t.b:t.all[book]?t.all[book][1]+' '+book:'No '+book+' price',book==='All books'&&good(t)?'go':''),m);
   let note='Pass. Needs '+t.need+' or better.';
   if(good(t)){const stake=bank*Math.min(D.unit,t.ev/(t.d-1)*0.25);note='Value: '+(t.ev*100).toFixed(1)+'% EV. Suggested stake $'+stake.toFixed(2)}
   else if(t.ev>D.max)note='Check by hand. This price looks too good.';
   if(book==='All books')r.append(el('small',note,good(t)?'go':''));
   const all=Object.entries(t.all).sort((x,y)=>y[1][0]-x[1][0]);
   if(book==='All books')r.append(el('small',all.length?all.map(([n,p])=>n+' '+p[1]).join(', '):'No prices'));
   else{const p=t.all[book];r.append(el('small',p?book+' '+p[1]+' ('+((t.q*p[0]-1)*100).toFixed(1)+'% EV)'+(p[0]>=all[0][1][0]?', best price':'')+(D.mine.includes(book)?'':'. Compare only'):book+': no price for this game'))}
   a.append(r)});
  list.append(a)});
 const c=[];
 D.games.filter(g=>inDay(g)).forEach(g=>g.teams.forEach(t=>{if(t.ev!==null&&t.ev<=D.max)c.push({g,t})}));
 const box=$('picks');box.textContent='';
 const group=(title,rows,none)=>{box.append(el('h3',title));if(!rows.length)box.append(el('p',none));
  rows.forEach(({g,t})=>box.append(el('p',t.n+' '+t.o+' at '+t.b+' ('+g.m+'). Wins '+(t.q*100).toFixed(0)+'%, EV '+(t.ev*100).toFixed(1)+'%'+(good(t)?'':'. Wait for '+t.need),good(t)?'go':'')))};
 const value=c.filter(x=>good(x.t)).sort((a,b)=>b.t.ev-a.t.ev);
 group('Bet these',value.slice(0,3),'No value bets right now. Passing is the pick.');
 group('Safer value: more likely to win',value.filter(x=>x.t.q>=0.5).slice(0,3),'None right now.');
 group('Underdog value: bigger payout, loses more often',value.filter(x=>x.t.q<0.5).slice(0,3),'None right now.');
 group('Underdogs to watch: not bets yet',c.filter(x=>x.t.q<0.5&&x.t.ev<D.min).sort((a,b)=>b.t.ev-a.t.ev).slice(0,5),'None right now.');
 group('Other watch list: not bets yet',c.filter(x=>x.t.q>=0.5&&x.t.ev<D.min).sort((a,b)=>b.t.ev-a.t.ev).slice(0,3),'Nothing to watch.');
 const wb=$('winners');wb.textContent='';
 D.games.filter(g=>inDay(g)).sort((a,b)=>a.t-b.t).forEach(g=>{
  const [w,l]=[...g.teams].sort((a,b)=>b.q-a.q);
  const level=w.q>=0.7?'a strong favorite':w.q>=0.58?'a solid favorite':w.q>0.5?'only a slight favorite':'even, basically a coin flip';
  const home=g.m.endsWith(' at '+w.n)?' They are at home.':' They are on the road.';
  wb.append(el('h3',w.n+' to win: '+(w.q*100).toFixed(0)+'%'),
   el('p',g.m+'. The sharp market has them as '+level+'.'+home+' '+l.n+' still wins about '+(l.q*100).toFixed(0)+' times in 100.'),
   el('p',good(w)?'Worth a bet at '+w.o+' on '+w.b+'.':'Likely winner, but not a bet at this price.',good(w)?'go':''))});
 if(!wb.children.length)wb.append(el('p','No games right now.'));
 const ab=$('ai');ab.textContent='';
 D.games.filter(g=>inDay(g)&&D.ai[g.id]).forEach(g=>{const r=D.ai[g.id],p=el('p',r.text);p.style.whiteSpace='pre-wrap';
  const parts=r.text.split('\\n\\nFacts used:\\n');p.textContent=parts[0];
  ab.append(el('h3',g.m),p);if(parts[1]){const d=el('details'),f=el('p',parts[1]);f.style.whiteSpace='pre-wrap';d.append(el('summary','Show facts used'),f);ab.append(d)}
  ab.append(el('p','Researched '+new Date(r.at*1000).toLocaleString()));
  r.links.forEach((u,i)=>{const a=el('a','Source '+(i+1)+' ');a.href=u;a.target='_blank';a.rel='noopener';ab.append(a)})});
 if(!ab.children.length)ab.append(el('p','No research yet for this choice. It covers games within 24 hours.'));
 const wins={};let total=0;
 D.games.filter(g=>inDay(g)).forEach(g=>g.teams.forEach(t=>{
  const v=Object.entries(t.all);if(v.length<2)return;total++;
  const top=Math.max(...v.map(x=>x[1][0]));v.forEach(([n,p])=>{if(p[0]>=top-1e-9)wins[n]=(wins[n]||0)+1})}));
 $('rank').textContent='';
 Object.entries(wins).sort((a,b)=>b[1]-a[1]).forEach(([n,w],i)=>$('rank').append(el('p',(i+1)+'. '+n+': best price on '+w+' of '+total+' sides'+(D.mine.includes(n)?'':' (compare only)'))));
 if(!total)$('rank').append(el('p','Not enough prices to compare yet.'));
 if(!shown.length)list.append(el('p','No games match right now.'));
}
['All week',...new Set(D.games.filter(g=>g.t>Date.now()).sort((a,b)=>a.t-b.t).map(g=>dayName(g.t)))].forEach(n=>{const b=el('button',n);b.setAttribute('aria-pressed',n===day);
 b.onclick=()=>{day=n;[...$('days').children].forEach(c=>c.setAttribute('aria-pressed',c===b));draw()};$('days').append(b)});
['All books',...D.books].forEach(n=>{const b=el('button',n);b.setAttribute('aria-pressed',n===book);
 b.onclick=()=>{book=n;[...$('books').children].forEach(c=>c.setAttribute('aria-pressed',c===b));draw()};$('books').append(b)});
['All','NBA','NHL','NFL','MLB'].forEach(n=>{const b=el('button',n);b.setAttribute('aria-pressed',n===sport);
 b.onclick=()=>{sport=n;[...$('sports').children].forEach(c=>c.setAttribute('aria-pressed',c===b));draw()};$('sports').append(b)});
$('only').onclick=()=>{only=!only;$('only').setAttribute('aria-pressed',only);draw()};
$('sort').onchange=draw;
$('bank').oninput=()=>{try{localStorage.setItem('bank',$('bank').value)}catch(e){}draw()};
const show=v=>{document.querySelectorAll('[data-v]').forEach(e=>e.hidden=e.dataset.v!==v);[...$('menu').children].forEach(c=>c.setAttribute('aria-pressed',c.textContent===v))};
['Picks','Winners','All games','AI research','Best book'].forEach(n=>{const b=el('button',n);b.onclick=()=>show(n);$('menu').append(b)});
show('Picks');
const dp=el('p',D.daily?D.daily.text:'No AI picks yet.');dp.style.whiteSpace='pre-wrap';$('daily').append(dp);
if(D.daily)$('daily').append(el('p','Written '+new Date(D.daily.at*1000).toLocaleString()));
$('status').textContent='Updated '+new Date(D.updated).toLocaleString()+(D.failed.length?'. Scan failed for: '+D.failed.join(', '):'');
draw();
</script></body></html>"""

os.makedirs("public", exist_ok=True)
with open("public/index.html", "w", encoding="utf-8") as f:
    f.write(PAGE.replace("__DATA__", data))
