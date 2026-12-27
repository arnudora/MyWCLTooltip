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
ask("today-rankings", ", compare:Rankings, timeframe:Today")
ask("dps", ", metric:dps")
ask("hps", ", metric:hps")
ask("parses", ", compare:Parses")
ask("shadow", ", metric:dps, specName:\"Shadow\"")
ask("allpart", ", metric:dps, partition:-1")
