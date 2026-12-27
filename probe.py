import json
import update_wcl as u
c = u.Client()
u.POINT_RESERVE = u.DB_RESERVE = -10**6
def note(t, m): print("::notice title=%s::%s" % (t, m.replace("\n", " ")))
def run(title, q, **v):
    try:
        return c.query(q, **v)
    except Exception as e:
        note(title, "ERROR %s" % str(e)[:300])
def rate(t):
    run(t, "{ %s }" % u.RATE); r = c.rate or {}
    note(t, "points %s db %s reset %s" % (r.get("pointsSpentThisHour"), r.get("databasePointsSpentThisHour"), r.get("pointsResetIn")))
rate("rate0")
d = run("schema", "{ __schema { types { name fields { name args { name } } } } }")
if d:
    hits = []
    for t in d["__schema"]["types"]:
        for f in t["fields"] or []:
            if "ranking" in f["name"].lower() or "star" in f["name"].lower():
                hits.append("%s.%s(%s)" % (t["name"], f["name"], ",".join(a["name"] for a in f["args"])))
    note("schema", " ".join(hits))
z = run("zone", "{ worldData { zone(id:3002) { encounters { id name } } } }")
ids = [e["id"] for e in z["worldData"]["zone"]["encounters"]] if z else list(range(3337, 3350))
def page(e, extra, p=1):
    d = run("page-%s" % e, 'query($p:Int){ %s worldData { encounter(id:%d) { characterRankings(page:$p, metric:dps, className:"Priest", specName:"Shadow"%s) } } }' % (u.RATE, e, extra), p=p)
    return d and d["worldData"]["encounter"]["characterRankings"]
out = []
for i, e in enumerate(ids):
    g = page(e, "")
    if not g: break
    if not g.get("rankings"): note("odd", json.dumps(g)[:300]); break
    top = g["rankings"][0]["amount"]
    mine = None
    for p in range(1, 6):
        k = page(e, ', serverRegion:"KR"', p)
        if not k: break
        mine = next((r for r in k["rankings"] if r["name"] == "기루 사제"), None)
        if mine or not k.get("hasMorePages"): break
    out.append("%d top=%.1f mine=%s kr_page=%s count=%s" % (e, top, mine and round(mine["amount"], 1), p, k and k.get("count")))
    if i == 0: note("entry", json.dumps(mine or g["rankings"][0], ensure_ascii=False)[:500])
note("points", "; ".join(out))
rate("rate1")
