# Temporary: do logs keep talent nodes, and do they separate bear and cat druids?
import json, os
import update_wcl as u
c = u.Client(); u.POINT_RESERVE = 0; u.DB_RESERVE = 2
NODES = [104954, 104942, 104956, 113563, 104951]
def note(t, m): print("::notice title=%s::%s" % (t, m.replace("\n", " ")[:3500]))
c.query("{ %s }" % u.RATE); note("rate", str(c.rate))
for code in os.environ["CODES"].split():
    try:
        d = c.query('{ %s reportData { report(code:"%s") { fights(killType:Kills) { id name } masterData { actors(type:"Player") { id name subType } } '
            'playerDetails(startTime:0, endTime:99999999999, killType:Kills) '
            'events(dataType:CombatantInfo, killType:Kills, startTime:0, endTime:99999999999, limit:2000) { data } } } }' % (u.RATE, code))
    except Exception as e:
        note(code, "ERROR %s" % str(e)[:800]); break
    r = d["reportData"]["report"]; names = {a["id"]: a for a in r["masterData"]["actors"]}
    ev = r["events"]["data"]
    note(code + "-raw", "fights %d events %d keys %s talents %s tree %s" % (len(r["fights"]), len(ev), list(ev[0]) if ev else None,
        json.dumps(ev[0].get("talents"))[:200] if ev else "", json.dumps(ev[0].get("talentTree"))[:300] if ev else ""))
    pd = r["playerDetails"]; pd = pd.get("data", pd).get("playerDetails", pd) if isinstance(pd, dict) else {}
    specs = {p["name"]: json.dumps([role, p.get("specs")], ensure_ascii=False) for role, ps in pd.items() if isinstance(ps, list) for p in ps if p.get("type") == "Druid"}
    seen = {}
    for e in ev:
        a = names.get(e.get("sourceID"), {})
        if a.get("subType") != "Druid": continue
        t = {x.get("nodeID"): x.get("rank") for x in e.get("talentTree") or []}
        key = (a["name"], e.get("specID"), str([t.get(n, 0) for n in NODES]), len(t), sum(v or 0 for v in t.values()))
        seen.setdefault(key, []).append(e.get("fight"))
    note(code + "-druids", " ; ".join("%s x%d" % (k, len(v)) for k, v in seen.items()) + " ## " + json.dumps(specs, ensure_ascii=False))
    note(code + "-rate", str(c.rate))
