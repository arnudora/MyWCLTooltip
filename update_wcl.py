"""한국(KR) 유저의 Warcraft Logs 공식 퍼센트를 모아 Data.lua를 만든다.

1) 보스별 KR 랭킹 페이지에서 로그(report) 코드를 찾는다. (1페이지 = 100명, 약 1포인트)
2) 로그의 rankings를 조회해 공대원 전원의 공식 rankPercent를 받는다. (전 세계 같은 특성 기준)
   PRIORITY에 적은 캐릭터는 매번 맨 먼저 점수를 받고, 그 캐릭터의 로그를 대기열 맨 앞에 둔다.
3) 캐릭터별로 보스마다 최고 퍼센트를 state.json에 쌓고, 레이드별 평균을 Data.lua에 쓴다.

API 한도는 시간당 일반 1000 / DB 250포인트다. 한도 직전에 멈추고 다음 실행에서 이어간다.
"""
import json
import math
import os
import sys
import time

import requests

REGION = "KR"
PRIORITY = [("기루 사제", "pvp")]  # 먼저 수집할 캐릭터: (이름, WCL 주소에 나오는 서버)
PRIORITY_WEIGHT = 10 ** 6
ZONES = {3002: "hyjal", 3003: "barrow", 3001: "onyxia"}
# 레이드별 포인트 배분 비율
ZONE_WEIGHT = {3002: 0.5, 3003: 0.3, 3001: 0.2}
MAX_PAGE = 20           # API가 허용하는 최대 랭킹 페이지
PAGES_PER_RUN = 90      # 한 번 실행할 때 훑는 랭킹 페이지 수
POINT_RESERVE = 80      # 남은 포인트가 이보다 적으면 중단 (로그 1개가 수십 포인트일 수 있음)
DB_RESERVE = 10
MAX_SECONDS = 20 * 60
MAX_WAIT = 10 * 60      # 한도 초기화가 이 시간 안이면 기다렸다가 수집
STATE_FILE = "state.json"
DATA_FILE = "Data.lua"

TOKEN_URL = "https://www.warcraftlogs.com/oauth/token"
API_URL = "https://forever.warcraftlogs.com/api/v2/client"
RATE = ("rateLimitData { limitPerHour pointsSpentThisHour "
        "databaseLimitPerHour databasePointsSpentThisHour pointsResetIn }")

ZONE_QUERY = "query($z:Int){ %s worldData { zone(id:$z) { encounters { id } } } }" % RATE
RANK_QUERY = ("query($e:Int,$p:Int,$m:CharacterRankingMetricType,$r:String){ %s worldData { encounter(id:$e) "
              "{ characterRankings(page:$p, metric:$m, serverRegion:$r) } } }" % RATE)
CHARACTER_QUERY = ("query($n:String,$s:String,$r:String){ %s characterData { character(name:$n, serverSlug:$s, serverRegion:$r) "
                   "{ name recentReports(limit:10) { data { code zone { id } } } %s } } }" % (RATE, " ".join(
                       "z%d: zoneRankings(zoneID:%d, compare:Rankings, timeframe:Historical)" % (z, z) for z in ZONES)))
REPORT_QUERY = ("query($c:String){ %s reportData { report(code:$c) "
                "{ rankings(compare:Rankings, timeframe:Historical) } } }" % RATE)


class OutOfPoints(Exception):
    """시간당 한도에 닿음. 오류가 아니라 다음 실행에서 이어갈 정상 상황."""


class ApiError(Exception):
    pass


class Client:
    def __init__(self):
        self.http = requests.Session()
        self.http.headers["Accept"] = "application/json"
        res = self.http.post(TOKEN_URL, auth=(os.environ["WCL_CLIENT_ID"], os.environ["WCL_CLIENT_SECRET"]),
                             data={"grant_type": "client_credentials"}, timeout=30)
        res.raise_for_status()
        self.http.headers["Authorization"] = "Bearer " + res.json()["access_token"]
        self.rate = None
        self.ignore_reserve = False  # 적은 포인트로 끝나는 우선 수집은 예비분까지 쓴다
        self.deadline = time.time() + MAX_SECONDS

    @property
    def spent(self):
        return self.rate["pointsSpentThisHour"] if self.rate else 0

    def check_budget(self):
        if time.time() > self.deadline:
            raise OutOfPoints("실행 시간 제한")
        r = self.rate
        if r and not self.ignore_reserve and (r["limitPerHour"] - r["pointsSpentThisHour"] < POINT_RESERVE
                  or r["databaseLimitPerHour"] - r["databasePointsSpentThisHour"] < DB_RESERVE):
            raise OutOfPoints("포인트 %.0f/%s, DB %.0f/%s" % (
                r["pointsSpentThisHour"], r["limitPerHour"],
                r["databasePointsSpentThisHour"], r["databaseLimitPerHour"]))

    def wait_for_reset(self):
        """한도를 이미 다 썼고 곧 초기화된다면 기다린다. 한도는 처음 쓴 시점부터 1시간 단위다."""
        self.query("{ %s }" % RATE)
        try:
            self.check_budget()
        except OutOfPoints:
            seconds = self.rate["pointsResetIn"] + 5
            if seconds > MAX_WAIT:
                raise
            print("한도 초기화까지 %d초 대기" % seconds, flush=True)
            time.sleep(seconds)
            self.rate = None
            self.deadline = time.time() + MAX_SECONDS

    def query(self, query, **variables):
        self.check_budget()
        for attempt in range(3):
            try:
                res = self.http.post(API_URL, json={"query": query, "variables": variables}, timeout=60)
            except requests.RequestException as e:
                error = type(e).__name__
            else:
                if res.status_code == 429:
                    raise OutOfPoints("HTTP 429")
                if res.status_code < 500:
                    break
                error = "HTTP %d" % res.status_code
            time.sleep(3 * (attempt + 1))
        else:
            raise ApiError(error)
        try:
            body = res.json()
        except ValueError:
            raise ApiError("JSON이 아닌 응답 (HTTP %d)" % res.status_code)
        data = body.get("data") or {}
        self.rate = data.get("rateLimitData") or self.rate
        if body.get("errors"):
            message = "; ".join(str(e.get("message")) for e in body["errors"])
            if "points" in message:
                raise OutOfPoints(message)
            raise ApiError(message)
        return data


def load_state():
    state = {"cursor": 0, "chars": {}, "queue": {}, "done": {}}
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            state.update(json.load(f))
    return state


def write_atomic(path, lines):
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.writelines(lines)
    os.replace(path + ".tmp", path)


def save_state(state):
    """항목마다 한 줄씩 써서 git 변경분을 작게 유지한다."""
    def dump(x):
        return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    out = ['{\n"cursor":%d' % state["cursor"]]
    for section in ("chars", "done", "queue"):
        rows = ",\n".join("%s:%s" % (dump(k), dump(v)) for k, v in sorted(state[section].items()))
        out.append(',\n"%s":{\n%s\n}' % (section, rows))
    out.append("\n}\n")
    write_atomic(STATE_FILE, out)


def lua_string(s):
    return '"%s"' % s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def write_data(state):
    lines = ["MyWCLData = {\n"]
    for name, zones in sorted(state["chars"].items()):
        parts = []
        for zone_id, key in ZONES.items():
            scores = list(zones.get(str(zone_id), {}).values())
            if scores:
                # 99.96이 100.0으로 보이지 않도록 버림
                avg = math.floor(sum(scores) / len(scores) * 10 + 1e-6) / 10
                parts.append("%s = %.1f" % (key, avg))
        if parts:
            lines.append("    [%s] = { %s },\n" % (lua_string(name), ", ".join(parts)))
    lines.append("}\n")
    write_atomic(DATA_FILE, lines)
    return len(lines) - 2


def collect_priority(client, state):
    """PRIORITY 캐릭터의 보스별 최고 점수를 바로 받고, 최근 로그를 대기열 맨 앞에 넣는다."""
    client.ignore_reserve = True
    try:
        for name, server in PRIORITY:
            try:
                data = client.query(CHARACTER_QUERY, n=name, s=server, r=REGION)
                character = (data.get("characterData") or {}).get("character")
                if not character:
                    print("::warning title=WCL::%s: 캐릭터를 찾지 못함" % name)
                    continue
                bosses = apply_character(state, character)
                queued = queue_reports(state, character)
                print("::notice title=WCL::%s: 보스 %d개 점수 반영, 로그 %d개 우선 대기" % (name, bosses, queued))
            except ApiError as e:  # 한 캐릭터 때문에 전체 수집을 멈추지 않는다
                print("::warning title=WCL::%s 건너뜀: %s" % (name, e))
    finally:
        client.ignore_reserve = False


def apply_character(state, character):
    bosses = 0
    for zone_id in ZONES:
        block = character.get("z%d" % zone_id)
        for row in (block.get("rankings") if isinstance(block, dict) else None) or []:
            enc, pct = (row.get("encounter") or {}).get("id"), row.get("rankPercent")
            if not enc or not isinstance(pct, (int, float)):  # 잡지 않은 보스는 null
                continue
            scores = state["chars"].setdefault(character["name"], {}).setdefault(str(zone_id), {})
            scores[str(enc)] = max(pct, scores.get(str(enc), 0))
            bosses += 1
    return bosses


def queue_reports(state, character):
    queued = 0
    for report in (character.get("recentReports") or {}).get("data") or []:
        code, zone_id = report.get("code"), (report.get("zone") or {}).get("id")
        if code and zone_id in ZONES and code not in state["done"]:
            state["queue"][code] = [zone_id, PRIORITY_WEIGHT]
            queued += 1
    return queued


def discover(client, state):
    """랭킹 페이지를 이어서 훑으며 아직 읽지 않은 로그를 대기열에 넣는다."""
    encounters = []
    for zone_id in ZONES:
        zone = client.query(ZONE_QUERY, z=zone_id)["worldData"]["zone"]
        encounters.append([(zone_id, e["id"]) for e in (zone or {}).get("encounters") or []])
    if not any(encounters):
        raise ApiError("보스 목록이 비어 있음")
    units = [(z, e, m, p) for p in range(1, MAX_PAGE + 1) for zone in encounters
             for z, e in zone for m in ("dps", "hps")]
    finished = set()  # 마지막 페이지를 지난 (보스, 지표)
    fetched = 0
    for _ in range(len(units)):
        if fetched >= PAGES_PER_RUN:
            break
        z, e, m, p = units[state["cursor"] % len(units)]
        if (e, m) not in finished:
            block = client.query(RANK_QUERY, e=e, p=p, m=m, r=REGION)["worldData"]["encounter"]["characterRankings"]
            fetched += 1
            if not isinstance(block, dict) or block.get("error"):
                raise ApiError("랭킹 응답 이상: %s" % str(block)[:200])
            for entry in block.get("rankings") or []:
                add_to_queue(state, z, entry)
            if not block.get("hasMorePages"):
                finished.add((e, m))
        state["cursor"] = (state["cursor"] + 1) % len(units)
    print("랭킹 %d페이지 확인, 대기 중인 로그 %d개" % (fetched, len(state["queue"])))


def add_to_queue(state, zone_id, entry):
    report = entry.get("report") or {}
    code, fight = report.get("code"), report.get("fightID") or 0
    if not code or fight <= state["done"].get(code, -1):
        return
    known = str(zone_id) in state["chars"].get(entry.get("name"), {})
    item = state["queue"].setdefault(code, [zone_id, 0])
    item[1] += 1 if known else 4  # 점수가 없는 유저가 많은 로그부터


def apply_report(state, rankings):
    """로그 한 개의 결과를 반영하고, 읽은 마지막 전투 번호를 돌려준다."""
    last_fight = 0
    for fight in (rankings or {}).get("data") or []:
        last_fight = max(last_fight, fight.get("fightID") or 0)
        zone_id = fight.get("zone")
        enc = (fight.get("encounter") or {}).get("id")
        if zone_id not in ZONES or not enc:
            continue
        for role in (fight.get("roles") or {}).values():
            for c in role.get("characters") or []:
                name, pct = c.get("name"), c.get("rankPercent")
                if (not name or name == "Anonymous" or not isinstance(pct, (int, float))
                        or (c.get("server") or {}).get("region") != REGION):
                    continue
                scores = state["chars"].setdefault(name, {}).setdefault(str(zone_id), {})
                scores[str(enc)] = max(pct, scores.get(str(enc), 0))
    return last_fight


def read_reports(client, state, counts):
    used = dict.fromkeys(ZONES, 0.0)
    while state["queue"]:
        waiting = {z for z, _ in state["queue"].values()}
        zone_id = min(waiting, key=lambda z: used[z] / ZONE_WEIGHT[z])
        code = max((c for c, item in state["queue"].items() if item[0] == zone_id),
                   key=lambda c: (state["queue"][c][1], c))
        before = client.spent
        try:
            report = client.query(REPORT_QUERY, c=code)["reportData"]["report"]
        except ApiError as e:  # 삭제/비공개 로그 등은 건너뛴다
            counts["failed"] += 1
            print("로그 %s 건너뜀: %s" % (code, e))
            if counts["failed"] >= 10 and not counts["reports"]:
                raise
            state["done"][code] = 10 ** 6
            del state["queue"][code]
            continue
        state["done"][code] = apply_report(state, (report or {}).get("rankings")) or 10 ** 6
        del state["queue"][code]
        counts["reports"] += 1
        used[zone_id] += max(client.spent - before, 1)


def main():
    state = load_state()
    before = len(state["chars"])
    counts = {"reports": 0, "failed": 0}
    error = None
    client = Client()
    try:
        collect_priority(client, state)
        client.wait_for_reset()
        discover(client, state)
        read_reports(client, state, counts)
        stop = "대기 중인 로그를 모두 처리"
    except OutOfPoints as e:
        stop = "한도 도달 (%s)" % e
    except (ApiError, KeyError, TypeError) as e:
        error = "%s: %s" % (type(e).__name__, e)
        stop = "오류"
    # 중간에 멈춰도 받은 결과는 모두 온전한 공식 값이므로 저장한다
    save_state(state)
    total = write_data(state) if state["chars"] else 0
    per_zone = ", ".join("%s %d명" % (key, sum(str(z) in c for c in state["chars"].values()))
                         for z, key in ZONES.items())
    summary = "로그 %d개 처리, 실패 %d개, 유저 %d명(+%d) [%s], 대기 %d개, 종료: %s, 사용량 %s" % (
        counts["reports"], counts["failed"], total, total - before, per_zone, len(state["queue"]), stop, client.rate)
    print("::notice title=WCL::" + summary)
    if error:
        print("::error title=WCL::" + error)
        sys.exit(1)


if __name__ == "__main__":
    main()
