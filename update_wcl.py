import os
import requests

CLIENT_ID = os.environ["WCL_CLIENT_ID"]
CLIENT_SECRET = os.environ["WCL_CLIENT_SECRET"]

TOKEN_URL = "https://www.warcraftlogs" + ".com/oauth/token"
FOREVER_API_URL = "https://forever.warcraftlogs" + ".com/api/v2/client"

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json"
})

# 1. 인증 토큰 발급
token_res = session.post(
    TOKEN_URL,
    auth=(CLIENT_ID, CLIENT_SECRET),
    data={"grant_type": "client_credentials"}
)
access_token = token_res.json()["access_token"]
api_headers = {"Authorization": f"Bearer {access_token}"}

# 2. 와우 포에버(Forever)의 레이드(Zone) 및 보스(Encounter) 목록 조회
zones_query = """
query {
  worldData {
    zones {
      id
      name
      encounters {
        id
        name
      }
    }
  }
}
"""
zones_res = session.post(FOREVER_API_URL, json={"query": zones_query}, headers=api_headers).json()
zones = zones_res.get("data", {}).get("worldData", {}).get("zones", [])
print("와우 포에버 Zone 목록:", [(z["id"], z["name"]) for z in zones])

# 3. 보스별 한국 서버(KR) 랭킹 수집 -> 유저별 최고 평균(Best Perf. Avg) 계산
player_boss_scores = {}  # { "캐릭터명": { encounter_id: 최고점수 } }

rank_query = """
query($encId: Int, $page: Int) {
  worldData {
    encounter(id: $encId) {
      characterRankings(serverRegion: "KR", page: $page)
    }
  }
}
"""

for z in zones:
    for enc in z.get("encounters", []):
        enc_id = enc["id"]
        page = 1
        while True:
            res = session.post(
                FOREVER_API_URL,
                json={"query": rank_query, "variables": {"encId": enc_id, "page": page}},
                headers=api_headers
            ).json()

            enc_data = res.get("data", {}).get("worldData", {}).get("encounter")
            if not enc_data or not enc_data.get("characterRankings"):
                break

            rank_obj = enc_data["characterRankings"]
            rankings = rank_obj.get("rankings", [])
            if not rankings:
                break

            for entry in rankings:
                name = entry.get("name")
                score = entry.get("rankPercent")
                if name and score is not None:
                    if name not in player_boss_scores:
                        player_boss_scores[name] = {}
                    prev = player_boss_scores[name].get(enc_id, 0)
                    if score > prev:
                        player_boss_scores[name][enc_id] = score

            if not rank_obj.get("hasMorePages") or page >= 15:
                break
            page += 1

# 4. Data.lua 파일 생성 (보스별 최고 점수 평균 저장)
with open("Data.lua", "w", encoding="utf-8") as f:
    f.write("MyWCLData = {\n")
    for name, scores_dict in sorted(player_boss_scores.items()):
        avg_score = sum(scores_dict.values()) / len(scores_dict)
        f.write(f'    ["{name}"] = {avg_score:.1f},\n')
    f.write("}\n")

print(f"총 {len(player_boss_scores)}명의 와우 포에버 로그 저장 완료!")
