"""한국(KR) 유저의 Warcraft Logs 공식 퍼센트를 모아 Data.lua를 만든다.

1) 보스별 KR 랭킹 페이지에서 로그(report) 코드를 찾는다. (1페이지 = 100명, 약 1포인트)
2) 로그의 rankings를 조회해 공대원 전원의 공식 rankPercent를 받는다. (전 세계 같은 특성 기준)
3) 캐릭터별로 보스마다 최고 퍼센트를 state.json에 쌓는다.
4) 사이트의 "All Stars" 순위 퍼센트(레이드 총점의 석차)는 한 명씩만 조회할 수 있어서 매번 조금씩 받는다.
   아직 못 받은 사람은 보스 기록이 비슷한 사람들의 실제 값으로 추정한다. (Data.lua에서 이름 뒤에 Est)
   힐러는 로그가 주는 퍼센트가 딜 기준이라 쓸 수 없다. 순위 목록의 힐량으로 올스타 포인트를 직접 계산해 추정한다.
   보스가 하나뿐인 오닉시아는 보스 퍼센트가 곧 올스타 퍼센트라서 그대로 쓴다.

API 한도는 시간당 일반 1000 / DB 250포인트다. 한도 직전에 멈추고 다음 실행에서 이어간다.
"""
import bisect
import json
import math
import os
import sys
import time
import zlib

import requests

REGION = "KR"
SERVER = "pvp"
ZONES = {3002: "hyjal", 3003: "barrow", 3001: "onyxia"}
# 레이드별 포인트 배분 비율
ZONE_WEIGHT = {3002: 0.5, 3003: 0.3, 3001: 0.2}
BOSS_COUNT = {3002: 13, 3003: 9}  # 올스타 값을 따로 받는 레이드와 보스 수
LISTS_DB = 215          # 한 번 실행할 때 특성별 순위 목록에 쓰는 DB 포인트 (100명에 1포인트)
TOP_DAYS = 7            # 전 세계 1위 기록을 다시 받는 간격
HEALERS = {"Priest-Holy", "Priest-Discipline", "Druid-Restoration", "Shaman-Restoration", "Paladin-Holy"}
LOOKUPS_PER_RUN = 4    # 한 번 실행할 때 받는 올스타 값의 수
FIRST_LOOKUPS = 30      # 추정에 쓸 값이 모자랄 때
LOOKUP_BATCH = 10
LOOKUP_COST = 5         # 올스타 값 하나에 드는 DB 포인트
LOOKUP_DAYS = 7         # 이보다 오래된 올스타 값은 다시 받는다
# 만든 사람의 캐릭터. 사이트가 올스타를 하루 한 번(한국 시간 오후 4시쯤) 다시 계산하므로 그 뒤와 예비로 새벽에, 다른 사람보다 먼저 묻는다.
# 그 실행에서 물을 수(LOOKUPS_PER_RUN)를 나눠 쓰므로 순위 목록에 쓰는 포인트는 그대로다.
FIRST = "기루 사제"
FIRST_HOURS = (8, 20)   # UTC. 한국 시간 오후 5시, 새벽 5시
FIRST_TRIES = 2         # 값이 오지 않으면 다음 실행에서 이만큼까지 묻는다
FIRST_LOG = 60          # 점수가 바뀐 시각을 이만큼 남긴다
CLASSES = {2: "Druid", 3: "Hunter", 4: "Mage", 6: "Paladin", 7: "Priest", 8: "Rogue", 9: "Shaman", 10: "Warlock", 11: "Warrior"}
HEALER_SPECS = {"Holy", "Discipline", "Restoration"}
NEIGHBORS = 9           # 추정할 때 참고하는 사람 수
MIN_SAMPLES = 12        # 실제 값이 이보다 적으면 추정하지 않는다
MIN_PAIRS = 200         # 퍼센트를 아는 기록이 이보다 적으면 목록으로 추정하지 않는다
MIN_HEALERS = 8         # 힐러의 실제 값이 이보다 적으면 두 추정 방법을 비교하지 않는다
MAX_PAGE = 20           # API가 허용하는 최대 랭킹 페이지
QUEUE_ENOUGH = 500      # 읽을 로그가 이만큼 쌓여 있으면 새 로그를 찾지 않는다
PAGES_PER_RUN = 90      # 한 번 실행할 때 훑는 랭킹 페이지 수
POINT_RESERVE = 80      # 남은 포인트가 이보다 적으면 중단 (로그 1개가 수십 포인트일 수 있음)
DB_RESERVE = 10
RATE_RETRIES = (0, 20, 60, 120)  # 한도 정보가 비어 오면 이만큼 쉬고 다시 묻는다 (초)
MAX_SECONDS = 20 * 60
MAX_WAIT = 30 * 60      # 한도 초기화가 이 시간 안이면 기다렸다가 수집 (update.yml의 40분 제한보다 짧게)
STATE_FILE = "state.json"
DATA_FILE = "Data.lua"
NOTICE_FILE = "notice.txt"  # 첫 줄은 마지막으로 잘 수집한 시각, 다음 줄부터 사람이 알아야 할 일. wow실행.bat이 읽는다.
REPO_LIMIT_MB = 800     # 저장소가 이보다 커지면 알린다 (GitHub 권장은 1GB 아래)
ERROR_LIMIT = 6         # 추정 오차(평균)가 이보다 커지면 알린다
OLD_LIST_DAYS = 3       # 순위 목록이 이보다 오래되면 알린다

TOKEN_URL = "https://www.warcraftlogs.com/oauth/token"
API_URL = "https://forever.warcraftlogs.com/api/v2/client"
RATE = ("rateLimitData { limitPerHour pointsSpentThisHour "
        "databaseLimitPerHour databasePointsSpentThisHour pointsResetIn }")

ZONES_QUERY = "{ %s worldData { zones { id name encounters { id } } } }" % RATE
ZONE_QUERY = "query($z:Int){ %s worldData { zone(id:$z) { encounters { id } } } }" % RATE
RANK_QUERY = ("query($e:Int,$p:Int,$m:CharacterRankingMetricType,$r:String){ %s worldData { encounter(id:$e) "
              "{ characterRankings(page:$p, metric:$m, serverRegion:$r) } } }" % RATE)
SPEC_RANK_QUERY = ("query($e:Int,$c:String,$s:String,$r:String,$m:CharacterRankingMetricType,$p:Int){ %s worldData { "
                   "encounter(id:$e) { characterRankings(page:$p, metric:$m, className:$c, specName:$s, serverRegion:$r) } } }" % RATE)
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
        self.last_body = ""
        self.deadline = time.time() + MAX_SECONDS

    @property
    def spent(self):
        return self.rate["pointsSpentThisHour"] if self.rate else 0

    def check_budget(self):
        if time.time() > self.deadline:
            raise OutOfPoints("실행 시간 제한")
        r = self.rate
        if r and (r["limitPerHour"] - r["pointsSpentThisHour"] < POINT_RESERVE
                  or r["databaseLimitPerHour"] - r["databasePointsSpentThisHour"] < DB_RESERVE):
            raise OutOfPoints("포인트 %.0f/%s, DB %.0f/%s" % (
                r["pointsSpentThisHour"], r["limitPerHour"],
                r["databasePointsSpentThisHour"], r["databaseLimitPerHour"]))

    def wait_for_reset(self):
        """한도를 이미 다 썼고 곧 초기화된다면 기다린다. 한도는 처음 쓴 시점부터 1시간 단위다."""
        for wait in RATE_RETRIES:
            time.sleep(wait)
            self.query("{ %s }" % RATE)
            if self.rate:
                break
            print("한도 정보가 비어 있음, 다시 확인: %s" % self.last_body, flush=True)
        else:
            raise ApiError("WCL이 한도 정보를 주지 않음: %s" % self.last_body)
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
            self.query("{ %s }" % RATE)
            if not self.rate:
                raise ApiError("WCL이 한도 정보를 주지 않음: %s" % self.last_body)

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
        self.last_body = str(body)[:200]
        data = body.get("data") or {}
        self.rate = data.get("rateLimitData") or self.rate
        if body.get("errors"):
            message = "; ".join(str(e.get("message")) for e in body["errors"])
            if "points" in message:
                raise OutOfPoints(message)
            raise ApiError(message)
        return data


def load_state():
    state = {"cursor": 0, "chars": {}, "queue": {}, "done": {}, "stars": {}, "runs": {}, "points": {}, "lists": {}, "tops": {}, "watch": {}, "first": {}}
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
    for section in ("chars", "done", "first", "lists", "points", "queue", "runs", "stars", "tops", "watch"):
        rows = ",\n".join("%s:%s" % (dump(k), dump(v)) for k, v in sorted(state[section].items()))
        out.append(',\n"%s":{\n%s\n}' % (section, rows))
    out.append("\n}\n")
    write_atomic(STATE_FILE, out)


def lua_string(s):
    return '"%s"' % s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def zone_total(zones, zone_id):
    """안 잡은 보스를 0점으로 친 레이드 평균. 비슷한 사람을 찾는 기준이다."""
    return sum(zones.get(str(zone_id), {}).values()) / BOSS_COUNT.get(zone_id, 1)


def wrong_metric(state, name, zone_id, ranks=()):
    """딜 기준으로 물어 딜 특성 값을 받았지만 보스 대부분을 힐러로 잡은 사람.
    ranks(spec_ranks의 결과)가 있으면 총점이 가장 높은 특성과 받은 값의 기준(딜, 힐)이 다른 사람"""
    p = state["points"].get(name, {}).get(str(zone_id))
    if p and name in ranks:
        return (p.get("spec") in HEALER_SPECS) != (ranks[name][0] in HEALERS)
    return bool(p) and p.get("spec") not in HEALER_SPECS and mostly_healer([b[3] for b in p["bosses"].values()])


def lagging(state, name, zone_id):
    """새 기록을 세운 직후라 사이트의 총점이 아직 예전 기록으로 계산된 사람. 보스별 기록으로 계산한 총점보다 5% 넘게 낮다."""
    p = state["points"].get(name, {}).get(str(zone_id))
    if not p:
        return False
    site = ours = 0
    for boss, (amount, pct, points, spec) in p["bosses"].items():
        top = state["tops"].get("%s|%s-%s" % (boss, CLASSES.get(p["class"]), spec), [0])[0]
        if spec == p["spec"] and top and amount and pct is not None:
            site += points
            ours += max(100 * amount / top, pct) + 20 * amount / top
    return ours > site * 1.05


def unusable(state, name, zone_id, ranks=()):
    """받아 둔 올스타 값을 실제 값으로 쓸 수 없는 사람. 추정한 값을 보여주고 다음 날 다시 묻는다."""
    return wrong_metric(state, name, zone_id, ranks) or lagging(state, name, zone_id)


def mostly_healer(specs):
    return sum(s in HEALER_SPECS for s in specs) * 2 > len(specs)


def get_samples(state, zone_id):
    """실제 올스타 값을 받은 사람들: [(받을 때의 평균, 올스타 퍼센트)]"""
    return sorted((s[2], s[0]) for n, s in ((n, z.get(str(zone_id))) for n, z in state["stars"].items())
                  if s and s[0] is not None and s[2] > 0 and not unusable(state, n, zone_id))


def can_estimate(state):
    return all(len(get_samples(state, zone_id)) >= MIN_SAMPLES for zone_id in BOSS_COUNT)


def estimate(samples, total):
    """평균이 가장 가까운 사람들의 올스타 퍼센트를 평균 낸다."""
    near = sorted(samples, key=lambda s: abs(s[0] - total))[:NEIGHBORS]
    return sum(s[1] for s in near) / len(near)


def estimate_error(samples):
    """각자를 빼고 나머지로 추정했을 때의 오차(중간값)"""
    errors = sorted(abs(estimate(samples[:i] + samples[i + 1:], t) - p) for i, (t, p) in enumerate(samples))
    return errors[len(errors) // 2]


def place(values, x):
    """정렬된 기록들 가운데 x보다 낮은 기록의 비율(퍼센트)"""
    return 100 * bisect.bisect_left(values, x) / len(values)


def zone_records(state, zone_id):
    """이 레이드의 최고 기록 [(이름, 특성, 보스, [기록, 퍼센트])]과, 기록을 전 세계 퍼센트로 바꾸는 함수.
    순위 목록이 덜 모였거나 퍼센트를 아는 기록이 모자라면 ([], None)"""
    bosses = {b for zones in state["chars"].values() for b in zones.get(str(zone_id), {})}
    if not bosses or any(state["lists"].get(b + "|" + spec, [0])[0] == 0 for b in bosses for spec in HEALERS):
        return [], None
    records = [(name, spec, b, runs[b]) for name, specs in state["runs"].items() for spec, runs in specs.items()
               for b in runs if b in bosses]
    amounts = {}
    for _, spec, b, run in records:
        amounts.setdefault((b, spec), []).append(run[0])
    for values in amounts.values():
        values.sort()

    # KR 석차 퍼센트를 전 세계 퍼센트로 바꾸는 선. 퍼센트를 아는 딜러와 탱커의 기록을 석차 2퍼센트씩 묶은 중간값을 잇는다.
    bins = {}
    for _, spec, b, (amount, pct) in records:
        if pct is not None and spec not in HEALERS and len(amounts[b, spec]) >= 30:
            bins.setdefault(int(place(amounts[b, spec], amount) // 2), []).append(pct)
    if sum(map(len, bins.values())) < MIN_PAIRS:
        return [], None
    line = [(0, 0)] + [(2 * i + 1, sorted(row)[len(row) // 2]) for i, row in sorted(bins.items())] + [(100, 100)]

    def percent(b, spec, amount):
        x = place(amounts[b, spec], amount)
        right = max(1, bisect.bisect_left(line, (x, -1)))
        (x1, y1), (x2, y2) = line[right - 1], line[right]
        return y1 + (y2 - y1) * (x - x1) / (x2 - x1)

    return records, percent


def spec_ranks(state, zone_id):
    """올스타 포인트를 직접 계산한 {이름: (주 특성, 그 특성의 KR 유저 중 석차 퍼센트)}. 목록이 덜 모였으면 빈 값.
    보스 하나의 포인트 = max(100 * N, 퍼센트) + 20 * N, N = 기록 / 전 세계 1위 기록"""
    records, percent = zone_records(state, zone_id)
    points = {}
    for name, spec, b, (amount, _) in records:
        top = state["tops"].get(b + "|" + spec, [0])[0]
        if top:
            n = amount / top
            mine = points.setdefault(spec, {})
            mine[name] = mine.get(name, 0) + max(100 * n, percent(b, spec, amount)) + 20 * n
    best = {}
    for spec, people in points.items():
        for name, p in people.items():
            if p > best.get(name, (0,))[0]:
                best[name] = (p, spec)
    totals = {spec: sorted(people.values()) for spec, people in points.items()}
    return {name: (spec, place(totals[spec], p)) for name, (p, spec) in best.items()}


def single_boss_scores(state, zone_id):
    """보스가 하나인 레이드의 {이름: (퍼센트, 실제 값인지)}. 포인트가 가장 높은 특성의 값이다.
    로그가 주는 힐러의 퍼센트는 딜 기준이라 쓰지 않고, 로그보다 좋은 기록이 목록에 있으면 그 기록으로 추정한다."""
    records, percent = zone_records(state, zone_id)
    best, healed = {}, set()
    for name, spec, b, (amount, pct) in records:
        top = state["tops"].get(b + "|" + spec, [0])[0]
        if not top:
            continue
        real = pct is not None and spec not in HEALERS
        value = pct if real else percent(b, spec, amount)
        points = max(100 * amount / top, value) + 20 * amount / top
        if spec in HEALERS:
            healed.add(name)
        if points > best.get(name, (0,))[0]:
            best[name] = (points, value, real)
    result = {}
    for name, (_, value, real) in best.items():
        scores = state["chars"].get(name, {}).get(str(zone_id))
        if scores and name not in healed:  # 예전 기록의 실제 값보다 낮을 수는 없다
            value = max(value, *scores.values())
        result[name] = (value, real)
    return result


def curve(rank, k):
    return 100 * (rank / 100) ** k


def fit_curve(pairs):
    """KR 석차 퍼센트를 올스타 퍼센트로 바꾸는 곡선의 휘어진 정도. 양 끝이 0과 100이라 하위권이 부풀려지지 않는다."""
    return min((k / 50 for k in range(10, 151)), key=lambda k: sum(abs(curve(r, k) - p) for r, p in pairs))


def rank_estimates(state, zone_id, ranks):
    """순위 목록으로 추정한 값: ({이름: 퍼센트}, {묶음: (지금까지의 방법 오차, 새 방법 오차)})
    로그를 읽은 사람은 힐러, 딜러와 탱커로 나누어 새 방법이 더 정확한 쪽만, 목록에만 있는 사람은 모두 준다."""
    zone = str(zone_id)
    real = {n: z[zone] for n, z in state["stars"].items()
            if n in ranks and zone in z and z[zone][0] is not None and not unusable(state, n, zone_id, ranks)}
    if len(real) < MIN_SAMPLES:
        return {}, {}
    pairs = {n: (ranks[n][1], s[0]) for n, s in real.items()}
    k = fit_curve(pairs.values())
    old = get_samples(state, zone_id)
    errors, better = {}, set()
    for healer in (True, False):
        group = [n for n, s in real.items() if (ranks[n][0] in HEALERS) == healer and s[2] > 0]
        if len(group) < MIN_HEALERS:
            continue
        before = after = 0
        for n in group:  # 각자를 빼고 나머지로 추정한다
            pct, _, total = real[n]
            rest = list(old)
            if (total, pct) in rest:
                rest.remove((total, pct))
            before += abs(estimate(rest, total) - pct) / len(group)
            after += abs(curve(pairs[n][0], fit_curve([p for m, p in pairs.items() if m != n])) - pct) / len(group)
        errors["힐러" if healer else "딜러와 탱커"] = (before, after)
        if after < before:
            better.add(healer)
    return {n: curve(rank, k) for n, (spec, rank) in ranks.items()
            if (spec in HEALERS) in better or not state["chars"].get(n, {}).get(zone)}, errors


def zone_scores(state):
    """{이름: {키: 퍼센트}}. 추정한 값은 키 뒤에 Est가 붙는다."""
    result = {}
    for zone_id, key in ZONES.items():
        samples = get_samples(state, zone_id) if zone_id in BOSS_COUNT else []
        ranks = spec_ranks(state, zone_id) if zone_id in BOSS_COUNT else {}
        ranked = rank_estimates(state, zone_id, ranks)[0]
        single = {} if zone_id in BOSS_COUNT else single_boss_scores(state, zone_id)
        for name in list(state["chars"]) + [n for n in ranked or single if n not in state["chars"]]:
            zones = state["chars"].get(name, {})
            scores = zones.get(str(zone_id))
            star = state["stars"].get(name, {}).get(str(zone_id))
            # FIRST는 사이트에 나온 값과 같게 보여준다. 총점이 늦게 반영되어도 추정으로 바꾸지 않는다
            skip = wrong_metric if name == FIRST else unusable
            if star and star[0] is not None and not skip(state, name, zone_id, ranks):
                result.setdefault(name, {})[key] = star[0]
            elif name in single:
                value, real = single[name]
                result.setdefault(name, {})[key if real else key + "Est"] = value
            elif name in ranked:
                result.setdefault(name, {})[key + "Est"] = ranked[name]
            elif not scores:
                continue
            elif zone_id not in BOSS_COUNT:
                result.setdefault(name, {})[key] = max(scores.values())
            elif len(samples) >= MIN_SAMPLES:
                result.setdefault(name, {})[key + "Est"] = estimate(samples, zone_total(zones, zone_id))
    return result


def write_data(state):
    lines = ["WCLTooltipData = {\n"]
    for name, scores in sorted(zone_scores(state).items()):
        # 99.96이 100.0으로 보이지 않도록 버림
        parts = ["%s = %.1f" % (key, math.floor(pct * 10 + 1e-6) / 10) for key, pct in scores.items()]
        lines.append("    [%s] = { %s },\n" % (lua_string(name), ", ".join(parts)))
    lines.append("}\n")
    write_atomic(DATA_FILE, lines)
    return len(lines) - 2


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


def keep_run(state, c, enc, pct):
    """특성별 최고 기록 {이름: {직업-특성: {보스: [DPS나 HPS, 퍼센트]}}}. 올스타 포인트를 직접 계산할 재료다."""
    amount = c.get("amount")
    if isinstance(amount, (int, float)) and c.get("class") and c.get("spec"):
        runs = state["runs"].setdefault(c["name"], {}).setdefault("%s-%s" % (c["class"], c["spec"]), {})
        old = runs.get(enc)
        amount = round(amount, 1)
        if not old or amount > old[0] or (amount == old[0] and old[1] is None):
            runs[enc] = [amount, pct]


def keep_points(state, name, zone_id, char):
    """사이트가 계산한 총점, 석차와 보스별 [기록, 퍼센트, 올스타 포인트]"""
    ranking = char["zoneRankings"]
    star = best_star(ranking)[2]
    bosses = {}
    for b in ranking.get("rankings") or []:
        points = (b.get("allStars") or {}).get("points")
        if points and (b.get("encounter") or {}).get("id"):
            bosses[str(b["encounter"]["id"])] = [b.get("bestAmount"), b.get("rankPercent"), points, b.get("bestSpec") or b.get("spec")]
    state["points"].setdefault(name, {})[str(zone_id)] = {
        "class": char.get("classID"), "spec": star.get("spec"), "points": star.get("points"), "rank": star.get("rank"),
        "total": star.get("total"), "pct": star.get("rankPercent"), "bosses": bosses}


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
                keep_run(state, c, str(enc), pct)
    return last_fight


def first_slot():
    """FIRST를 물을 시각 가운데 가장 최근에 지난 것 (1970년부터 센 시간)"""
    hour = int(time.time() // 3600)
    today = hour // 24 * 24
    return max(h for h in (today + day + at for day in (-24, 0) for at in FIRST_HOURS) if h <= hour)


def first_lookups(state):
    """지금 물어야 할 FIRST의 레이드. zones에는 레이드마다 [마지막으로 물은 차례, 물은 횟수, 값이 왔는지]를 적어 둔다."""
    picks = []
    for zone_id in ZONES:
        slot, tries, got = state["first"].get("zones", {}).get(str(zone_id), [0, 0, False])
        if slot != first_slot() or (not got and tries < FIRST_TRIES):
            picks.append((FIRST, zone_id, main_metric(state, FIRST, zone_id, spec_ranks(state, zone_id))))
    return picks


def note_first(state, zone_id, star):
    """물은 결과를 적고, 점수가 바뀌었으면 그 시각(한국 시간)도 남긴다."""
    zones = state["first"].setdefault("zones", {})
    slot, tries, _ = zones.get(str(zone_id), [0, 0, False])
    zones[str(zone_id)] = [first_slot(), tries + 1 if slot == first_slot() else 1, bool(star)]
    if not star:
        return
    log = state["first"].setdefault("log", [])
    value = [ZONES[zone_id], round(star["rankPercent"], 2), round(star.get("points") or 0, 1)]
    if next((row[1:] for row in reversed(log) if row[1] == value[0]), None) != value:
        log.append([time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 9 * 3600))] + value)
        del log[:-FIRST_LOG]


def pick_lookups(state):
    """값을 받은 뒤 보스 기록이 오른 사람, 아직 값이 없는 사람, 오래된 값 순서로 고른다.
    새로 받을 사람은 골고루 섞고 두 레이드를 번갈아 고른다."""
    today = int(time.time() // 86400)
    count = LOOKUPS_PER_RUN if can_estimate(state) else FIRST_LOOKUPS
    picks = []
    ranks = {zone_id: spec_ranks(state, zone_id) for zone_id in BOSS_COUNT}
    for zone_id in BOSS_COUNT:
        zone_picks = []
        for name, zones in state["chars"].items():
            if zones.get(str(zone_id)) and name != FIRST:  # FIRST는 first_lookups가 고른다
                star = state["stars"].get(name, {}).get(str(zone_id))
                if not star:
                    order = 1
                elif today > star[1] and zone_total(zones, zone_id) > star[2] + 0.01:
                    order = 0  # 같은 날 여러 번 묻지는 않는다
                elif today > star[1] and unusable(state, name, zone_id, ranks[zone_id]):
                    order = 0
                elif today - star[1] >= LOOKUP_DAYS:
                    order = star[1]
                else:
                    continue
                zone_picks.append((order, zlib.crc32(name.encode()), name, zone_id))
        picks += [(order, i, name, zone_id) for i, (order, _, name, zone_id) in enumerate(sorted(zone_picks))]
    chosen = [(name, zone_id, main_metric(state, name, zone_id, ranks[zone_id])) for _, _, name, zone_id in sorted(picks)[:count]]
    # 목록에만 있는 사람(하위권이 많다)의 실제 값도 레이드마다 하나씩 받아 추정 곡선을 맞춘다
    for zone_id in BOSS_COUNT:
        spots = [i for i, pick in enumerate(chosen) if pick[1] == zone_id]
        others = [(zlib.crc32(name.encode()), name) for name in ranks[zone_id]
                  if name != FIRST and not state["chars"].get(name, {}).get(str(zone_id))
                  and today - state["stars"].get(name, {}).get(str(zone_id), [0, 0])[1] >= LOOKUP_DAYS]
        if len(spots) > 1 and others:
            name = min(others)[1]
            chosen[spots[-1]] = (name, zone_id, main_metric(state, name, zone_id, ranks[zone_id]))
    first = first_lookups(state)
    return first + chosen[:max(count - len(first), 0)]


def best_star(ranking):
    """zoneRankings 응답에서 총점이 가장 높은 특성: (특성, 퍼센트, 전체 내용)"""
    stars = [a for a in (ranking or {}).get("allStars") or [] if isinstance(a.get("rankPercent"), (int, float))]
    if not stars:
        return None, None, None
    best = max(stars, key=lambda a: a.get("points") or 0)
    return best.get("spec"), best["rankPercent"], best


def main_metric(state, name, zone_id, ranks):
    """이 레이드에서 총점이 가장 높은 특성(목록이 덜 모였으면 가장 많은 보스를 잡은 특성)이 힐러면 hps"""
    if name in ranks:
        return "hps" if ranks[name][0] in HEALERS else "dps"
    bosses = {b for zones in state["chars"].values() for b in zones.get(str(zone_id), {})}
    specs = [(sum(b in bosses for b in runs), spec) for spec, runs in state["runs"].get(name, {}).items()]
    return "hps" if specs and max(specs)[1] in HEALERS else "dps"


def read_stars(client, state, counts):
    """사이트의 올스타 퍼센트를 받는다. 기준(딜, 힐)이 틀리면 사이트가 빈 값을 주므로 다른 기준으로 한 번 더 묻는다."""
    today = int(time.time() // 86400)
    todo = pick_lookups(state)
    retried = set()
    while todo:
        room = int((client.rate["databaseLimitPerHour"] - client.rate["databasePointsSpentThisHour"] - DB_RESERVE) // LOOKUP_COST)
        batch, todo = todo[:min(room, LOOKUP_BATCH)], todo[min(room, LOOKUP_BATCH):]
        if room < 1:
            raise OutOfPoints("올스타 조회에 쓸 DB 포인트 없음")
        fields = " ".join(
            'c%d: character(name:%s, serverSlug:"%s", serverRegion:"%s") { classID zoneRankings(zoneID:%d, metric:%s) }'
            % (i, json.dumps(name, ensure_ascii=False), SERVER, REGION, zone_id, metric)
            for i, (name, zone_id, metric) in enumerate(batch))
        try:
            chars = client.query("{ characterData { %s } }" % fields)["characterData"]
        except ApiError as e:  # 값 없음으로 적어 두고 LOOKUP_DAYS 뒤에 다시 묻는다
            print("올스타 %d건 건너뜀: %s" % (len(batch), e))
            chars = {}
        client.query("{ %s }" % RATE)  # 방금 쓴 포인트까지 반영된 남은 한도
        for i, (name, zone_id, metric) in enumerate(batch):
            ranking = (chars.get("c%d" % i) or {}).get("zoneRankings")
            spec, pct, star = best_star(ranking if isinstance(ranking, dict) else None)
            specs = [b.get("bestSpec") or b.get("spec") for b in (ranking or {}).get("rankings") or []] if star else []
            if (not star or (metric == "dps" and (spec in HEALER_SPECS or mostly_healer(specs)))) and chars and (name, zone_id) not in retried:
                retried.add((name, zone_id))
                todo.append((name, zone_id, "hps" if metric == "dps" else "dps"))
                continue
            if star:
                keep_points(state, name, zone_id, chars["c%d" % i])
            if name == FIRST:
                note_first(state, zone_id, star)
                if not star:  # 받아 둔 값을 지우지 않는다
                    continue
            total = round(zone_total(state["chars"].get(name, {}), zone_id), 2)
            state["stars"].setdefault(name, {})[str(zone_id)] = [None if pct is None else round(pct, 2), today, total]
            counts["stars"] += 1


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
        print("로그 %s: DB %.1f" % (code, client.rate["databasePointsSpentThisHour"]))


def spec_page(client, boss, spec, region, page):
    class_name, spec_name = spec.split("-")
    block = client.query(SPEC_RANK_QUERY, e=int(boss), c=class_name, s=spec_name, r=region, p=page,
                         m="hps" if spec in HEALERS else "dps")["worldData"]["encounter"]["characterRankings"]
    if not isinstance(block, dict) or block.get("error"):
        raise ApiError("순위 목록 응답 이상: %s" % str(block)[:200])
    return block.get("rankings") or [], bool(block.get("hasMorePages"))


def read_lists(client, state, counts):
    """보스와 특성마다 전 세계 1위 기록과 KR 유저 전원의 최고 기록을 받는다. 오래된 목록부터."""
    today = int(time.time() // 86400)
    specs = sorted({spec for runs in state["runs"].values() for spec in runs})
    bosses = sorted({(list(ZONES).index(int(z)), b) for zones in state["chars"].values() for z in zones
                     if int(z) in ZONES for b in zones[z]})
    units = []
    for zone_order, boss in bosses:
        for spec in specs:
            day, page = state["lists"].get(boss + "|" + spec, [0, 1])
            if day < today or page > 1:
                units.append((day, zone_order, boss, spec, page))
    start = client.rate["databasePointsSpentThisHour"]
    for _, _, boss, spec, page in sorted(units):
        key = boss + "|" + spec
        more = True
        while more:
            if client.rate["databasePointsSpentThisHour"] - start >= LISTS_DB:
                return
            top = state["tops"].get(key)
            if not top or today - top[1] >= TOP_DAYS:
                rows, _ = spec_page(client, boss, spec, None, 1)
                state["tops"][key] = [round(rows[0]["amount"], 1) if rows else 0, today]
            rows, more = spec_page(client, boss, spec, REGION, page)
            counts["pages"] += 1
            for c in rows:
                if c.get("name"):
                    keep_run(state, c, boss, None)
            page += 1
            more = more and page <= MAX_PAGE
            # 도중에 멈추면 다음 실행에서 이 쪽부터 잇는다
            state["lists"][key] = [state["lists"].get(key, [0])[0], page] if more else [today, 1]


def watch_zones(client, state):
    """하루에 한 번 WCL의 레이드 목록을 본다. watch에는 이미 아는 레이드의 보스 수를 적어 두고, 달라진 것은 new에 남긴다.
    처리한 뒤에는 watch를 비우면 그때의 목록이 새 기준이 된다."""
    today = int(time.time() // 86400)
    watch = state["watch"]
    if watch.get("day") == today:
        return
    try:
        zones = client.query(ZONES_QUERY)["worldData"]["zones"]
        found = {str(z["id"]): [z["name"], len(z.get("encounters") or [])] for z in zones}
    except (ApiError, KeyError, TypeError) as e:
        print("레이드 목록 확인 실패: %s" % e)
        return
    if not found:
        return
    known = watch.setdefault("zones", found)
    watch["new"] = sorted(name for z, (name, bosses) in found.items() if bosses > known.get(z, ["", 0])[1])
    watch["day"] = today


def repo_size_mb():
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        return 0
    try:  # WCL 토큰이 담긴 client.http를 쓰면 안 된다
        return requests.get("https://api.github.com/repos/" + repo, timeout=20).json()["size"] / 1024
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        print("저장소 크기 확인 실패: %s" % type(e).__name__)
        return 0


def find_problems(state, size_mb):
    """사람이 손봐야 할 일. 없으면 빈 목록"""
    problems = []
    if state["watch"].get("new"):
        problems.append("WCL에 새 레이드나 보스가 생겼습니다: " + ", ".join(state["watch"]["new"]))
    if size_mb > REPO_LIMIT_MB:
        problems.append("GitHub 저장소가 %dMB로 커져서 정리가 필요합니다." % size_mb)
    days = [v[0] for v in state["lists"].values() if v[0]]
    if days and time.time() // 86400 - min(days) > OLD_LIST_DAYS:
        problems.append("일부 점수가 %d일 넘게 갱신되지 않았습니다." % OLD_LIST_DAYS)
    for zone_id in BOSS_COUNT:
        people, errors = rank_estimates(state, zone_id, spec_ranks(state, zone_id))
        if not people:
            problems.append("%s 점수를 추정할 자료가 모자랍니다." % ZONES[zone_id])
        for group, (_, error) in errors.items():
            if error > ERROR_LIMIT:
                problems.append("%s %s의 추정 오차가 %.1f점으로 커졌습니다." % (ZONES[zone_id], group, error))
    return problems


def write_notice(problems, collected):
    """새로 받은 것이 없으면 시각을 그대로 두어, 수집이 멈췄을 때 wow실행.bat이 알아챈다."""
    stamp = str(int(time.time()))
    if not collected and os.path.exists(NOTICE_FILE):
        with open(NOTICE_FILE, encoding="utf-8") as f:
            stamp = f.readline().strip()
    write_atomic(NOTICE_FILE, [line + "\n" for line in [stamp] + problems])


def main():
    state = load_state()
    before = len(zone_scores(state)) if can_estimate(state) else len(state["chars"])
    counts = {"reports": 0, "failed": 0, "stars": 0, "pages": 0}
    error = stars_db = None
    client = Client()
    try:
        client.wait_for_reset()
        watch_zones(client, state)
        read_stars(client, state, counts)
        read_lists(client, state, counts)
        stars_db = client.rate["databasePointsSpentThisHour"]
        if len(state["queue"]) < QUEUE_ENOUGH:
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
    # 추정할 값이 모자라면 하이잘, 지하굴이 통째로 비므로 전에 만든 Data.lua를 그대로 둔다
    total = write_data(state) if can_estimate(state) else before
    per_zone = ", ".join("%s %d명" % (key, sum(str(z) in c for c in state["chars"].values()))
                         for z, key in ZONES.items())
    summary = "로그 %d개 처리, 실패 %d개, 유저 %d명(+%d) [%s], 대기 %d개, 종료: %s, 사용량 %s" % (
        counts["reports"], counts["failed"], total, total - before, per_zone, len(state["queue"]), stop, client.rate)
    print("::notice title=WCL::" + summary)
    print("::notice title=LISTS::순위 목록 %d쪽, 끝난 목록 %d개, 기록이 있는 유저 %d명" % (
        counts["pages"], sum(v[0] > 0 for v in state["lists"].values()), len(state["runs"])))
    if stars_db is not None and counts["reports"]:
        print("::notice title=REPORT COST::로그 하나에 DB %.2f" % (
            (client.rate["databasePointsSpentThisHour"] - stars_db) / counts["reports"]))
    for zone_id in ZONES:
        records, percent = zone_records(state, zone_id)
        print("::notice title=PAIRS::%s 목록의 기록 %d건, 퍼센트를 아는 기록 %d건, 추정 %s" % (
            ZONES[zone_id], len(records), sum(r[3][1] is not None for r in records), "가능" if percent else "불가"))
    for zone_id in BOSS_COUNT:
        samples = get_samples(state, zone_id)
        if len(samples) >= MIN_SAMPLES:
            print("::notice title=ALLSTAR::%s 이번 실행 %d건, 실제 값 %d명, 추정 오차(중간값) %.1f" % (
                ZONES[zone_id], counts["stars"], len(samples), estimate_error(samples)))
        people, errors = rank_estimates(state, zone_id, spec_ranks(state, zone_id))
        if people:
            print("::notice title=RANKS::%s 순위 목록으로 추정 %d명, 오차(평균) %s" % (ZONES[zone_id], len(people), ", ".join(
                "%s %.1f -> %.1f" % (group, *e) for group, e in errors.items())))
    print("::notice title=FIRST::%s" % json.dumps(state["first"], ensure_ascii=False))
    size_mb = repo_size_mb()
    problems = find_problems(state, size_mb)
    write_notice(problems, not error and counts["pages"] + counts["reports"] > 0)
    print("::notice title=HEALTH::저장소 %.0fMB, 아는 레이드 %d개, 알릴 일 %s" % (
        size_mb, len(state["watch"].get("zones", {})), " / ".join(problems) or "없음"))
    if error:
        print("::error title=WCL::" + error)
        sys.exit(1)


if __name__ == "__main__":
    main()
