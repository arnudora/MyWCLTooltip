"""웹페이지가 한 사람씩 찾아볼 수 있게 자료를 작은 조각으로 나눠 web/에 둔다. 새로 받는 것은 없다.

- 읽는 것: Data.lua(올스타 백분위), Gear.lua(기어스코어와 특성), state.json(네임드 처치 기록)
- web/00.json ~ web/7f.json: {"_": [레이드별 네임드 수], "띄어쓰기 없는 이름": [[이름, 기어 값, [처치 수], [백분위]], ...]}
- 레이드 순서는 하이잘, 지하굴, 오닉시아. 어림한 백분위는 앞에 ~가 붙고, 모르면 null
- 조각 번호는 띄어쓰기 없는 소문자 이름의 FNV-1a(32비트) 아래 7비트
"""
import json
import os
import re
import sys

ZONES = [("3002", "hyjal"), ("3003", "barrow"), ("3001", "onyxia")]
SHARDS = 128


def key_of(name):
    return re.sub(r"\s", "", name).lower()


def shard_of(key):
    h = 0x811C9DC5
    for b in key.encode("utf-8"):
        h = (h ^ b) * 0x01000193 & 0xFFFFFFFF
    return h % SHARDS


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    scores = {name: dict(re.findall(r"(\w+) = ([\d.]+)", body))
              for name, body in re.findall(r'^\s*\["([^"\\]+)"\] = \{([^}]*)\}', read("Data.lua"), re.M)}
    gear = {name: int(value) for name, value in re.findall(r'^\["([^"\\]+)"\]=(\d+)', read("Gear.lua"), re.M)}
    state = json.loads(read("state.json"))
    if len(scores) < 1000 or not state.get("runs"):
        sys.exit("자료를 읽지 못함")

    zone_of, kills = {}, {}
    for zones in state["chars"].values():
        for zone, bosses in zones.items():
            zone_of.update((boss, zone) for boss in bosses)
    for name, zones in state["chars"].items():
        kills.setdefault(name, set()).update(b for bosses in zones.values() for b in bosses)
    for name, specs in state["runs"].items():
        kills.setdefault(name, set()).update(b for bosses in specs.values() for b in bosses)
    totals = [sum(z == zone for z in zone_of.values()) for zone, _ in ZONES]

    shards = [{"_": totals} for _ in range(SHARDS)]
    for name in sorted(set(scores) | set(gear)):
        have, mine = scores.get(name, {}), [zone_of.get(b) for b in kills.get(name, ())]
        percents = [have.get(z) or ("~" + have[z + "Est"] if z + "Est" in have else None) for _, z in ZONES]
        key = key_of(name)
        shards[shard_of(key)].setdefault(key, []).append([name, gear.get(name, 0), [mine.count(z) for z, _ in ZONES], percents])
    os.makedirs("web", exist_ok=True)
    for i, shard in enumerate(shards):
        with open("web/%02x.json" % i, "w", encoding="utf-8", newline="\n") as f:
            json.dump(shard, f, ensure_ascii=False, separators=(",", ":"))
    print("웹 자료 %d명, 네임드 수 %s" % (len(set(scores) | set(gear)), totals))


if __name__ == "__main__":
    main()
