# Temporary: talent nodes of real feral druids, one digit per node
import base64, json, os, zlib
from concurrent.futures import ThreadPoolExecutor
import update_wcl as u
c = u.Client(); u.POINT_RESERVE = 12; u.DB_RESERVE = 1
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
                gear = [g.get("id", 0) for g in e.get("gear") or []]
                key = (n, id(r), tuple(gear))
                people.setdefault(key, {"n": n, "s": s, "g": gear, "e": [[g.get("permanentEnchant", 0), g.get("itemLevel", 0)] for g in e.get("gear") or []],
                    "t": {x["nodeID"]: x["rank"] for x in e.get("talentTree") or [] if x["nodeID"] in (104939, 104940, 104942, 104945, 104949, 104951, 104954, 104956, 113563)},
                    "st": [e.get(k) for k in ("strength", "agility", "stamina", "intellect", "armor", "dodge", "critMelee")],
                    "a": [x.get("ability") for x in e.get("auras") or [] if x.get("ability") in (768, 5487, 9634, 783, 24858)], "k": 0})["k"] += 1
raw = json.dumps(list(people.values()), ensure_ascii=False, separators=(",", ":"))
z = base64.b64encode(zlib.compress(raw.encode(), 9)).decode()
note("head", "people %d raw %d z %d errors %d %s rate %s" % (len(people), len(raw), len(z), len(errors), errors[:2], c.rate))
for i in range(0, min(len(z), 9 * 3900), 3900): note("part%02d" % (i // 3900), z[i:i + 3900])
