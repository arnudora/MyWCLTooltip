import update_wcl as u
c = u.Client()
c.ignore = True
u.POINT_RESERVE = u.DB_RESERVE = -10**6
Q = ("query($n:String,$s:String,$r:String){ %s characterData { character(name:$n, serverSlug:$s, serverRegion:$r) { %s } } }")
def ask(title, args):
    aliases = " ".join("z%d: zoneRankings(zoneID:%d%s)" % (z, z, args) for z in (3002, 3003, 3001))
    try:
        ch = c.query(Q % (u.RATE, aliases), n="기루 사제", s="pvp", r="KR")["characterData"]["character"]
    except Exception as e:
        print("::notice title=%s::ERROR %s" % (title, e)); return
    out = []
    for z in (3002, 3003, 3001):
        b = ch["z%d" % z]
        if not isinstance(b, dict) or "rankings" not in b:
            out.append("%d %s" % (z, str(b)[:200])); continue
        out.append("%d best=%s med=%s metric=%s part=%s diff=%s size=%s | %s" % (
            z, b.get("bestPerformanceAverage"), b.get("medianPerformanceAverage"), b.get("metric"), b.get("partition"),
            b.get("difficulty"), b.get("size"), " ".join("%s:%s/%s/%s" % ((r.get("encounter") or {}).get("id"),
            None if r.get("rankPercent") is None else round(r["rankPercent"], 1), r.get("bestSpec") or r.get("spec"), r.get("totalKills")) for r in b["rankings"])))
    r = c.rate or {}
    print("::notice title=%s::%s  RATE %s/%s" % (title, "  ##  ".join(out), r.get("pointsSpentThisHour"), r.get("databasePointsSpentThisHour")))
ask("default", "")
ask("hist-rankings", ", compare:Rankings, timeframe:Historical")
ask("dps", ", metric:dps")
ask("hps", ", metric:hps")
ask("parses", ", compare:Parses")
ask("shadow", ", metric:dps, specName:\"Shadow\"")
import json
names = sorted(json.load(open("state.json", encoding="utf-8"))["chars"])
def batch(title, names, metric):
    parts = " ".join('c%d: character(name:%s, serverSlug:"pvp", serverRegion:"KR") { %s }' % (i, json.dumps(n, ensure_ascii=False),
        " ".join("z%d: zoneRankings(zoneID:%d%s)" % (z, z, metric) for z in (3002, 3003, 3001))) for i, n in enumerate(names))
    before = dict(c.rate or {})
    try:
        d = c.query("{ %s characterData { %s } }" % (u.RATE, parts))["characterData"]
    except Exception as e:
        print("::notice title=%s::ERROR %s" % (title, str(e)[:600])); return
    r = c.rate
    row = []
    for i, n in enumerate(names):
        ch = d.get("c%d" % i)
        row.append("%s %s" % (n, None if not ch else "/".join(str((ch["z%d" % z] or {}).get("bestPerformanceAverage"))[:5] + "(" + str((ch["z%d" % z] or {}).get("metric")) + ")" for z in (3002, 3003, 3001))))
    print("::notice title=%s::cost %.2f points, %.2f db | %s" % (title, r["pointsSpentThisHour"] - before.get("pointsSpentThisHour", 0),
        r["databasePointsSpentThisHour"] - before.get("databasePointsSpentThisHour", 0), "; ".join(row)))
batch("batch10-default", names[100:110], "")
batch("batch40-dps", names[200:240], ", metric:dps")
