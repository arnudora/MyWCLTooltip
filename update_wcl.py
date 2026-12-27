import os
import re
import time
import requests

CLIENT_ID = os.environ["WCL_CLIENT_ID"]
CLIENT_SECRET = os.environ["WCL_CLIENT_SECRET"]
RAW_ZONE_IDS = os.environ.get("TARGET_ZONE_ID", "3002")
TARGET_ZONE_IDS = [int(z.strip()) for z in RAW_ZONE_IDS.split(",") if z.strip().isdigit()]

ZONE_KEYS = {
    3002: "hyjal",
    3003: "barrow",
    3001: "onyxia"
}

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

rank_query = """
query($encId: Int, $metric: CharacterRankingMetricType, $page: Int) {
  worldData {
    encounter(id: $encId) {
      characterRankings(page: $page, metric: $metric)
    }
  }
}
"""

# 3. 지정된 레이드 목록 순회 수집 (예: "3002" 단독 또는 "3003,3001" 동시 수집)
for zone_id in TARGET_ZONE_IDS:
    current_key = ZONE_KEYS.get(zone_id, "hyjal")
    z_res = session.post(FOREVER_API_URL, json={"query": zones_query, "variables": {"zoneId": zone_id}}, headers=api_headers).json()
    z_data = z_res.get("data", {}).get("worldData", {}).get("zone", {})
    encounters = z_data.get("encounters", [])
    print(f"=== 대상 레이드: {z_data.get('name')} ({current_key}, 보스 {len(encounters)}마리) ===")

    player_boss_scores = {}

    for enc in encounters:
        enc_id = enc["id"]
        # 오닉시아(3001)는 보스가 1마리뿐이므로 더 깊게(딜 30페이지, 힐 15페이지) 수집
        max_dps = 30 if zone_id == 3001 else 15
        max_hps = 15 if zone_id == 3001 else 8

        for metric, max_pages in [("dps", max_dps), ("hps", max_hps)]:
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

    if player_boss_scores:
        for name, scores_dict in player_boss_scores.items():
            avg_score = round(sum(scores_dict.values()) / len(scores_dict), 1)
            if name not in existing_data:
                existing_data[name] = {}
            existing_data[name][current_key] = avg_score
        print(f"[{current_key}] 갱신 완료: {len(player_boss_scores)}명")

# 4. Data.lua 파일 저장
if existing_data:
    with open("Data.lua", "w", encoding="utf-8") as f:
        f.write("MyWCLData = {\n")
        for name, zone_dict in sorted(existing_data.items()):
            parts = [f"{k} = {v:.1f}" for k, v in zone_dict.items()]
            f.write(f'    ["{name}"] = {{ {", ".join(parts)} }},\n')
        f.write("}\n")

print(f"전체 누적 저장 인원: {len(existing_data)}명")
