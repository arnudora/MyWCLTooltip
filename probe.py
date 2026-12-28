# Temporary: talent nodes of real feral druids, one digit per node
import json, os
from concurrent.futures import ThreadPoolExecutor
import update_wcl as u
c = u.Client(); u.POINT_RESERVE = 250; u.DB_RESERVE = 1
def note(t, m): print("::notice title=%s::%s" % (t, m.replace("\n", " ")))
c.query("{ %s }" % u.RATE); start = c.rate
codes = os.environ["CODES"].split(); errors = []
PART = ('r%d: report(code:"%s") { masterData { actors(type:"Player") { id name subType } } playerDetails(startTime:0, endTime:99999999999, killType:Kills) '
        'events(dataType:CombatantInfo, killType:Kills, startTime:0, endTime:99999999999, limit:2000) { data } }')
def ask(k):
    try:
        return c.query("{ %s reportData { %s } }" % (u.RATE, " ".join(PART % (i, x) for i, x in enumerate(codes[k:k + 5]))))["reportData"]
    except Exception as e:
        errors.append(str(e)[:150])
people = {}
with ThreadPoolExecutor(3) as pool:
    for d in pool.map(ask, range(0, len(codes), 5)):
        for r in (d or {}).values():
            if not r: continue
            pd = r["playerDetails"]; pd = pd.get("data", pd).get("playerDetails", {}) if isinstance(pd, dict) else {}
            spec = {}
            for ps in pd.values():
                for p in ps if isinstance(ps, list) else []:
                    if p.get("type") == "Druid":
                        for s in p.get("specs") or []:
                            spec.setdefault(p["name"], {}).setdefault(s["spec"], 0); spec[p["name"]][s["spec"]] += s["count"]
            names = {a["id"]: a["name"] for a in r["masterData"]["actors"] if a["subType"] == "Druid"}
            for e in r["events"]["data"]:
                n = names.get(e.get("sourceID")); s = spec.get(n, {})
                if not n or not ("Feral" in s or "Guardian" in s): continue
                t = tuple(sorted((x["nodeID"], x["rank"]) for x in e.get("talentTree") or []))
                p = people.setdefault((n, t), [0, 0, 0])
                if p[2] != id(r): p[0] += s.get("Guardian", 0); p[1] += s.get("Feral", 0); p[2] = id(r)
nodes = sorted({n for _, t in people for n, _ in t})
note("head", "%s | start %s end %s | people %d | errors %d %s" % (" ".join(map(str, nodes)), start["pointsSpentThisHour"], c.rate, len(people), len(errors), errors[:2]))
lines = []
for (n, t), p in people.items():
    t = dict(t); lines.append("%s,%d,%d,%s" % (n, p[0], p[1], "".join(str(t.get(x, 0)) for x in nodes)))
text = ";".join(lines)
for i in range(0, min(len(text), 9 * 1300), 1300): note("part%02d" % (i // 1300), "[" + text[i:i + 1300] + "]")
print(len(text))
