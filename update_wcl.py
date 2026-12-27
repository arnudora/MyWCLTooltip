import os
import re
import time
import requests

CLIENT_ID = os.environ["WCL_CLIENT_ID"]
CLIENT_SECRET = os.environ["WCL_CLIENT_SECRET"]
TARGET_ZONE_ID = int(os.environ.get("TARGET_ZONE_ID", "3002"))

TOKEN_URL = "https://www.warcraftlogs" + ".com/oauth/token"
FOREVER_API_URL = "https://forever.warcraftlogs" + ".com/api/v2/client"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})

# 1. 기존 Data.lua 불러오기 (이전 레이드 데이터 보존 및 병합용)
existing_data = {}
if os.path.exists("Data.lua"):
    with open("Data.lua", "r", encoding="utf-8") as f:
        for line in f:
            m = re.search(r'\["(.+?)"\]\s*=\s*([0-9.]+)', line)
            if m:
                existing_data[m.group(1)] = float(m.group(2))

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
print(f"대상 레이드: {z_data.get('name')} (보스 {len(encounters)}마리)")

# 4. 탱/딜(dps) + 힐(hps) 수집 (보스당 포인트 초과 방지 한도 설정)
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
    # 딜/탱은 상위 1,500명(15페이지), 힐러는 상위 800명(8페이지)까지 수집하여 포인트 최적화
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

# 5. 수집된 데이터가 있을 때만 기존 데이터에 병합하여 저장 (0명일 때 덮어쓰기 방지)
if player_boss_scores:
    for name, scores_dict in player_boss_scores.items():
        avg_score = sum(scores_dict.values()) / len(scores_dict)
        existing_data[name] = round(avg_score, 1)

    with open("Data.lua", "w", encoding="utf-8") as f:
        f.write("MyWCLData = {\n")
        for name, score in sorted(existing_data.items()):
            f.write(f'    ["{name}"] = {score:.1f},\n')
        f.write("}\n")

print(f"이번 레이드 갱신: {len(player_boss_scores)}명 | 전체 누적 저장 인원: {len(existing_data)}명")
