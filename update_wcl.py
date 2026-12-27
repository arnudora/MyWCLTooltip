import os
import re
import time
import requests

CLIENT_ID = os.environ["WCL_CLIENT_ID"]
CLIENT_SECRET = os.environ["WCL_CLIENT_SECRET"]
TARGET_ZONE_ID = int(os.environ.get("TARGET_ZONE_ID", "3002"))

ZONE_KEYS = {
    3002: "hyjal",
    3003: "barrow",
    3001: "onyxia"
}
CURRENT_KEY = ZONE_KEYS.get(TARGET_ZONE_ID, "hyjal")

TOKEN_URL = "https://www.warcraftlogs" + ".com/oauth/token"
FOREVER_API_URL = "https://forever.warcraftlogs" + ".com/api/v2/client"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})

# 1. 기존 Data.lua 불러오기 (레이드별 점수 보존 및 병합)
existing_data = {}
if os.path.exists("Data.lua"):
    with open("Data.lua", "r", encoding="utf-8") as f:
        for line in f:
            m = re.search(r'\["(.+?)"\]\s*=\s*\{(.*?)\}', line)
            if m:
                char_name = m.group(1)
                inner = m.group(2)
                scores = {}
                for k, v in re.findall(r'(hyjal|barrow|onyxia)\s*=\s*([0-9.]+)', inner):
                    scores[k] = float(v)
                if scores:
                    existing_data[char_name] = scores

# 2. 인증 토큰 발급
token_res = session.post(TOKEN_URL, auth=(CLIENT_ID, CLIENT_SECRET), data={"grant_type": "client_credentials"})
api_headers = {"Authorization": f"Bearer {token_res.json()['access_token']}"}

# 3. 대상 레이드의 보스 목록 조회
zones_query = """
query($zoneId: Int) {
  worldData {
    zone(id: $zoneId) {
      name
      encounters { id name }
    }
  }
}
"""
z_res = session.post(FOREVER_API_URL, json={"query": zones_query, "variables": {"zoneId": TARGET_ZONE_ID}}, headers=api_headers).json()
z_data = z_res.get("data", {}).get("worldData", {}).get("zone", {})
encounters = z_data.get("encounters", [])
print(f"대상 레이드: {z_data.get('name')} ({CURRENT_KEY}, 보스 {len(encounters)}마리)")

# 4. 탱/딜(dps) + 힐(hps) 수집
rank_query = """
query($encId: Int, $metric: CharacterRankingMetricType, $page: Int) {
  worldData {
    encounter(id: $encId) {
      characterRankings(page: $page, metric: $metric)
    }
  }
}
"""

player_boss_scores = {}

for enc in encounters:
    enc_id = enc["id"]
    for metric, max_pages in [("dps", 15), ("hps", 8)]:
        enc_entries = []
        page = 1
        while page <= max_pages:
            k_res = session.post(
                FOREVER_API_URL,
                json={"query": rank_query, "variables": {"encId": enc_id, "metric": metric, "page": page}},
                headers=api_headers
            ).json()

            if "errors" in k_res:
                print(f"[{enc['name']} - {metric}] 포인트 한도 도달 (page {page})")
                break

            rank_obj = k_res.get("data", {}).get("worldData", {}).get("encounter", {}).get("characterRankings", {})
            rankings = rank_obj.get("rankings", [])
            if not rankings:
                break

            for entry in rankings:
                name = entry.get("name")
                if name:
                    enc_entries.append(name)

            if not rank_obj.get("hasMorePages"):
                break
            page += 1
            time.sleep(0.1)

        total = len(enc_entries)
        if total > 0:
            for idx, name in enumerate(enc_entries):
                pct = max(1.0, min(99.9, (1.0 - (idx / total)) * 100.0))
                names = {name}
                if " " in name:
                    names.add(name.split()[0])

                for n in names:
                    if n not in player_boss_scores:
                        player_boss_scores[n] = {}
                    if pct > player_boss_scores[n].get(enc_id, 0):
                        player_boss_scores[n][enc_id] = pct

# 5. 현재 레이드 점수만 기존 테이블의 해당 키(hyjal/barrow/onyxia)에 업데이트
if player_boss_scores:
    for name, scores_dict in player_boss_scores.items():
        avg_score = round(sum(scores_dict.values()) / len(scores_dict), 1)
        if name not in existing_data:
            existing_data[name] = {}
        existing_data[name][CURRENT_KEY] = avg_score

    with open("Data.lua", "w", encoding="utf-8") as f:
        f.write("MyWCLData = {\n")
        for name, zone_dict in sorted(existing_data.items()):
            parts = [f"{k} = {v:.1f}" for k, v in zone_dict.items()]
            f.write(f'    ["{name}"] = {{ {", ".join(parts)} }},\n')
        f.write("}\n")

print(f"[{CURRENT_KEY}] 갱신: {len(player_boss_scores)}명 | 전체 누적 인원: {len(existing_data)}명")
