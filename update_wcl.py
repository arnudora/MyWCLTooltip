import os
import time
import requests

CLIENT_ID = os.environ["WCL_CLIENT_ID"]
CLIENT_SECRET = os.environ["WCL_CLIENT_SECRET"]

TOKEN_URL = "https://www.warcraftlogs" + ".com/oauth/token"
FOREVER_API_URL = "https://forever.warcraftlogs" + ".com/api/v2/client"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})

# 1. 인증 토큰 발급
token_res = session.post(TOKEN_URL, auth=(CLIENT_ID, CLIENT_SECRET), data={"grant_type": "client_credentials"})
api_headers = {"Authorization": f"Bearer {token_res.json()['access_token']}"}

# 2. 3개 레이드(지하굴 3003, 하이잘 3002, 오닉시아 3001) 보스 목록 조회
TARGET_ZONES = [3003, 3002, 3001]
encounters = []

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
for z_id in TARGET_ZONES:
    z_res = session.post(FOREVER_API_URL, json={"query": zones_query, "variables": {"zoneId": z_id}}, headers=api_headers).json()
    z_data = z_res.get("data", {}).get("worldData", {}).get("zone", {})
    for enc in z_data.get("encounters", []):
        encounters.append((z_data.get("name"), enc["id"], enc["name"]))

# 3. 한국(KR - pvp) 서버의 탱커/딜러(dps) + 힐러(hps) 100% 수집
kr_query = """
query($encId: Int, $metric: CharacterRankingMetricType, $page: Int) {
  worldData {
    encounter(id: $encId) {
      characterRankings(serverRegion: "KR", serverSlug: "pvp", page: $page, metric: $metric)
    }
  }
}
"""

player_boss_scores = {}

for z_name, enc_id, enc_name in encounters:
    for metric in ["dps", "hps"]:
        enc_entries = []
        page = 1
        while True:
            k_res = session.post(
                FOREVER_API_URL,
                json={"query": kr_query, "variables": {"encId": enc_id, "metric": metric, "page": page}},
                headers=api_headers
            ).json()

            if "errors" in k_res:
                print(f"[{enc_name} - {metric}] 에러:", k_res["errors"][0]["message"])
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

        # 역할군(탱/딜 또는 힐) 내 순위 기준으로 상위 퍼센트 계산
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
                    # 딜과 힐 기록이 모두 있는 하이브리드 직업은 더 높은 퍼센트 반영
                    if pct > player_boss_scores[n].get(enc_id, 0):
                        player_boss_scores[n][enc_id] = pct

# 4. Data.lua 파일 생성
with open("Data.lua", "w", encoding="utf-8") as f:
    f.write("MyWCLData = {\n")
    for name, scores_dict in sorted(player_boss_scores.items()):
        avg_score = sum(scores_dict.values()) / len(scores_dict)
        f.write(f'    ["{name}"] = {avg_score:.1f},\n')
    f.write("}\n")

print(f"한국 유저(탱/딜/힐 전원) 총 {len(player_boss_scores)}명 수집 완료!")
