"""전투정보실(블리자드 Profile API)의 장비와 특성으로 기어스코어를 계산해 Gear.lua를 만든다.

- 대상은 Data.lua에 있는 이름 전부. 한 번에 일부씩, 확인한 지 오래된 사람부터 다시 본다.
- 점수 계산식은 애드온 Gearscore_Forever(Modules/Score.lua)와 같다.
- 아이템 레벨은 API에 빠진 것이 많아 게임 데이터 표(wago.tools, 핫픽스 포함)에서 읽어 item_levels.json에 둔다.
- 블리자드 API 약관에 따라 받은 자료를 30일 넘게 두지 않는다: 25일 넘게 새로 받지 못한 점수와 전투정보실에서
  사라진 캐릭터의 점수는 지우고, 결과는 과거 기록이 남지 않는 gear 브랜치에 올린다(gear.yml).
- Gear.lua의 값: 점수 * 100 + 직업(1~9) * 10 + 특성 트리(1~3). 야성 드루이드는 탱이면 4, 딜이면 5, 모르면 2
"""
import csv
import io
import json
import math
import os
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import requests

API = "https://kr.api.blizzard.com"
NAMESPACE = "profile-forever-kr"
STATE_FILE, GEAR_FILE, LEVELS_FILE = "gear_state.json", "Gear.lua", "item_levels.json"
REFRESH_HOURS = 20      # 하루에 한 번쯤 다시 본다
MISSING_HOURS = 72      # 전투정보실에 없던 사람
KEEP_HOURS = 24 * 25    # 이보다 오래된 점수는 지운다 (약관의 한도는 30일)
LEVELS_HOURS = 24 * 7   # 모르는 아이템이 없어도 표를 새로 받는 간격
MAX_NAMES = int(os.environ.get("MAX_NAMES", "4500"))  # 한 사람에 두 번 요청. API 한도는 시간당 36,000번
MAX_SECONDS = 420
THREADS = 20
MIN_SCORE = 100         # 장비를 벗고 나간 사람은 모르는 것으로 둔다

CLASSES = ["WARRIOR", "PALADIN", "HUNTER", "ROGUE", "PRIEST", "SHAMAN", "MAGE", "WARLOCK", "DRUID"]  # Core.lua와 같은 순서
TREES = {
    "무기": ("WARRIOR", 1), "분노": ("WARRIOR", 2), "방어": ("WARRIOR", 3),
    "보호": ("PALADIN", 2), "징벌": ("PALADIN", 3),
    "야수": ("HUNTER", 1), "사격": ("HUNTER", 2), "생존": ("HUNTER", 3),
    "암살": ("ROGUE", 1), "전투": ("ROGUE", 2), "잠행": ("ROGUE", 3),
    "수양": ("PRIEST", 1), "암흑": ("PRIEST", 3),
    "정기": ("SHAMAN", 1), "고양": ("SHAMAN", 2), "복원": ("SHAMAN", 3),
    "비전": ("MAGE", 1), "화염": ("MAGE", 2), "냉기": ("MAGE", 3),
    "고통": ("WARLOCK", 1), "악마": ("WARLOCK", 2), "파괴": ("WARLOCK", 3),
    "조화": ("DRUID", 1), "야성": ("DRUID", 2), "회복": ("DRUID", 3),
}
# 야성 드루이드의 탱/딜. Core.lua와 같은 기준이다: 장비를 먼저 보고, 애매하면 딜 특성만 찍은 사람만 딜로 본다.
# 로그가 한쪽 역할뿐인 328명으로 확인했다(2027-01-01): 딜이라고 한 135명 중 133명, 탱이라고 한 163명 중 128명이 맞았다
FERAL = ("DRUID", 2)
BEAR, CAT = 4, 5
BEAR_TALENTS = {"자연의 반응력", "두꺼운 가죽", "원시 이빨"}
CAT_TALENTS = {"힘의 전환", "포식자의 절제"}
BEAR_DEFENSE, CAT_DEFENSE, MIN_DAMAGE, MIN_ITEMS = 25, 15, 100, 12
FERAL_SINCE = 499665    # 이 시각(시간 단위) 전에 본 야성은 탱/딜을 모르므로 곧바로 다시 본다

PALADIN_HOLY = 594  # "신성"은 성기사와 사제 둘 다 있어 번호로 구분한다

SLOTS = {"HEAD": 1, "CHEST": 1, "LEGS": 1, "MAIN_HAND": 1, "OFF_HAND": 1, "SHOULDER": .75, "WAIST": .75, "FEET": .75,
         "HANDS": .75, "NECK": .5625, "WRIST": .5625, "FINGER_1": .5625, "FINGER_2": .5625, "TRINKET_1": .5625,
         "TRINKET_2": .5625, "BACK": .5625, "RANGED": .3164}
QUALITY = {"POOR": 0, "COMMON": 1, "UNCOMMON": 2, "RARE": 3, "EPIC": 4, "LEGENDARY": 5, "ARTIFACT": 6, "HEIRLOOM": 7}
WEAPONS = ("MAIN_HAND", "OFF_HAND")


class UnknownItem(Exception):
    pass


def item_score(level, quality, weight):
    scale = 1
    if quality in (5, 6):
        quality, scale = 4, 1.3
    elif quality == 7:
        quality = 3
    elif quality <= 1:
        quality, scale = 2, .005
    if quality == 4:
        base, step = (.25, 1.6275) if level < 100 else (26, 1.2)
    else:
        base, step = (.75, 1.8) if quality == 3 else (8, 2)
    return max(0, math.floor((level - base) / step * 1.8618 * weight * scale))


def gear_score(items, class_name, levels):
    worn = {i["slot"]["type"]: i for i in items if i["slot"]["type"] in SLOTS}
    two_handed = {s for s in WEAPONS if s in worn and worn[s]["inventory_type"]["type"] == "TWOHWEAPON"}
    halved = two_handed and all(s in worn for s in WEAPONS)
    total = 0
    for slot, item in worn.items():
        level = levels.get(str(item["item"]["id"]))
        if not level:
            raise UnknownItem(item["item"]["id"])
        score = item_score(level, QUALITY[item["quality"]["type"]], 2 if slot in two_handed else SLOTS[slot])
        if slot in WEAPONS:
            score *= .5 if halved else 1
            score *= .3164 if class_name == "HUNTER" else 1
        elif slot == "RANGED" and class_name == "HUNTER":
            score *= 5.3224
        total += score
    return math.floor(total)


def main_tree(body):
    """가장 많이 찍은 트리의 (직업, 1~3). 특성이 없으면 None"""
    for group in body.get("specialization_groups") or []:
        if not group.get("is_active"):
            continue
        best = max(group.get("specializations") or [], key=lambda s: s.get("spent_points") or 0, default=None)
        if not best or not best.get("spent_points"):
            return None
        spec = best["specialization"]
        if spec["name"] == "신성":
            return ("PALADIN" if spec["id"] == PALADIN_HOLY else "PRIEST"), (1 if spec["id"] == PALADIN_HOLY else 2)
        return TREES.get(spec["name"])
    return None


def feral_role(items, body):
    """야성 드루이드의 역할: BEAR, CAT, 모르면 2"""
    worn = [i for i in items if i["slot"]["type"] in SLOTS]
    if len(worn) < MIN_ITEMS:
        return 2
    total = {}
    for item in worn:
        for stat in item.get("stats") or []:
            kind = stat["type"]["type"]
            total[kind] = total.get(kind, 0) + stat["value"]
    defense, stamina = total.get("DEFENSE_SKILL_RATING", 0), total.get("STAMINA", 0)
    damage = total.get("STRENGTH", 0) + total.get("AGILITY", 0)
    if damage < MIN_DAMAGE:     # 주문 장비
        return 2
    if defense <= CAT_DEFENSE and stamina < damage:
        return CAT
    talents = {((t.get("spell_tooltip") or {}).get("spell") or {}).get("name")
               for g in body.get("specialization_groups") or [] if g.get("is_active")
               for s in g.get("specializations") or [] for t in s.get("talents") or [] if t.get("talent_rank")}
    only_cat = bool(talents & CAT_TALENTS) and not talents & BEAR_TALENTS
    if defense >= BEAR_DEFENSE:
        return 2 if only_cat else BEAR
    return CAT if only_cat else 2


def fetch_levels():
    """장비 아이템 번호 → 아이템 레벨"""
    agent = {"User-Agent": "Mozilla/5.0"}
    builds = requests.get("https://wago.tools/api/builds", headers=agent, timeout=30).json()["wowf"]
    r = requests.get("https://wago.tools/db2/ItemSparse/csv", headers=agent, timeout=90,
                     params={"build": builds[0]["version"], "useHotfixes": "true"})
    r.raise_for_status()
    r.encoding = "utf-8"
    rows = csv.DictReader(io.StringIO(r.text, newline=""))
    return {row["ID"]: int(row["ItemLevel"]) for row in rows if int(row["InventoryType"]) > 0 and int(row["ItemLevel"]) > 0}


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write(path, text):
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def drop_old(state, now):
    """받은 지 KEEP_HOURS가 지난 점수를 지운다. 세 번째 값이 있으면 그것이 점수를 받은 시각이다"""
    return {n: [v[0], 0] if v[1] and now - v[-1 if len(v) > 2 else 0] >= KEEP_HOURS else v for n, v in state.items()}


def dump_lines(table):
    rows = ("%s:%s" % (json.dumps(k, ensure_ascii=False), json.dumps(v, separators=(",", ":"))) for k, v in sorted(table.items()))
    return "{\n" + ",\n".join(rows) + "\n}\n"


class Client:
    def __init__(self):
        r = requests.post("https://oauth.battle.net/token", data={"grant_type": "client_credentials"}, timeout=20,
                          auth=(os.environ["BNET_CLIENT_ID"].strip(), os.environ["BNET_CLIENT_SECRET"].strip()))
        if not r.ok:
            sys.exit("토큰을 받지 못함: HTTP %d" % r.status_code)
        self.session = requests.Session()
        self.session.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=THREADS))
        self.session.headers["Authorization"] = "Bearer " + r.json()["access_token"]

    def get(self, path):
        """본문. 전투정보실에 없으면 None, 받지 못했으면 예외"""
        for attempt in range(3):
            try:
                r = self.session.get(API + path, params={"namespace": NAMESPACE, "locale": "ko_KR"}, timeout=20)
            except requests.RequestException:
                r = None
            if r is not None and r.status_code == 200:
                return r.json()
            if r is not None and r.status_code in (403, 404):
                return None
            time.sleep(2 * (attempt + 1))
        raise RuntimeError("no answer")

    def person(self, name):
        path = "/profile/wow/character/" + urllib.parse.quote(name.lower().replace(" ", "-"))
        gear = self.get(path + "/equipment")
        if not gear or not gear.get("equipped_items"):
            return None
        body = self.get(path + "/specializations") or {}
        tree = main_tree(body)
        if tree == FERAL:
            tree = ("DRUID", feral_role(gear["equipped_items"], body))
        return tree and (gear["equipped_items"], tree)


def main():
    now = int(time.time() // 3600)
    with open("Data.lua", encoding="utf-8") as f:
        names = set(re.findall(r'^\s*\["([^"\\]+)"\] = \{', f.read(), re.M))
    if len(names) < 1000:
        sys.exit("Data.lua에서 이름을 읽지 못함")
    state = load(STATE_FILE, {})        # 이름 → [확인한 시각(시간 단위), 값(없으면 0), 값을 받은 시각(확인한 시각과 다를 때만)]
    saved = load(LEVELS_FILE, {"hour": 0, "levels": {}})
    if now - saved["hour"] >= LEVELS_HOURS:
        try:
            saved = {"hour": now, "levels": fetch_levels()}
        except Exception as e:
            print("아이템 표를 받지 못함:", type(e).__name__)
    levels = saved["levels"]

    def due(name):
        hour, value = state.get(name, (0, 0))[:2]
        if value % 100 == 92 and hour < FERAL_SINCE:
            return True
        return now - hour >= (REFRESH_HOURS if value or not hour else MISSING_HOURS)
    todo = sorted((n for n in names if due(n)), key=lambda n: (state.get(n, (0, 0))[0], n))
    print("이름 %d명, 볼 사람 %d명" % (len(names), len(todo)))
    todo = todo[:MAX_NAMES]

    client, started = Client(), time.time()

    def visit(name):
        if time.time() - started > MAX_SECONDS:
            return name, "late"
        try:
            return name, client.person(name)
        except Exception as e:
            return name, "error " + type(e).__name__
    with ThreadPoolExecutor(THREADS) as pool:
        answers = list(pool.map(visit, todo))
    print("%.0f초 걸림" % (time.time() - started))

    unknown = {str(i["item"]["id"]) for _, a in answers if isinstance(a, tuple) for i in a[0]
               if i["slot"]["type"] in SLOTS and str(i["item"]["id"]) not in levels}
    if unknown and now - saved["hour"] >= REFRESH_HOURS:
        try:
            saved = {"hour": now, "levels": fetch_levels()}
            levels = saved["levels"]
        except Exception as e:
            print("아이템 표를 받지 못함:", type(e).__name__)

    counts = {}
    for name, answer in answers:
        if isinstance(answer, str):
            result = answer         # 다음 실행 때 다시 본다
        elif answer is None:
            result = "전투정보실에 없음"
            state[name] = [now, 0]
        else:
            items, (class_name, tree) = answer
            try:
                value = gear_score(items, class_name, levels) * 100 + (CLASSES.index(class_name) + 1) * 10 + tree
                state[name], result = [now, value], "점수 계산"
            except UnknownItem:
                result = "모르는 아이템"
                old = state.get(name, (0, 0))
                state[name] = [now, old[1], old[-1 if len(old) > 2 else 0]] if old[1] else [now, 0]
            except Exception as e:
                result = "error " + type(e).__name__
        counts[result] = counts.get(result, 0) + 1
    print(counts, "모르는 아이템:", sorted(unknown - set(levels))[:30])
    if answers and not any(isinstance(a, tuple) for _, a in answers) and len(answers) > 100:
        sys.exit("아무도 받지 못해 저장하지 않음")

    state = drop_old({n: v for n, v in state.items() if n in names}, now)
    known = {n: v[1] for n, v in state.items() if v[1] >= MIN_SCORE * 100}
    write(LEVELS_FILE, dump_lines(saved["levels"]).join(('{"hour":%d,"levels":' % saved["hour"], "}\n")))
    write(STATE_FILE, dump_lines(state))
    write(GEAR_FILE, "WCLTooltipGear = {\n-- Source: Blizzard Entertainment (Battle.net Game Data / Profile API)\n" + "".join('["%s"]=%d,\n' % kv for kv in sorted(known.items())) + "}\n")
    print("점수를 아는 사람 %d명" % len(known))


if __name__ == "__main__":
    main()
