import os
import time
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

# 2. 타겟 레이드(Hyjal Summit = 3002, Barrow Deeps = 3003) 보스 목록 조회
TARGET_ZONE_ID = 3002  # Hyjal Summit (Barrow Deeps를 원하시면 3003으로 변경)

zones_query = """
query($zoneId: Int) {
  worldData {
    zone(id: $zoneId) {
      name
      encounters {
        id
        name
      }
    }
  }
}
"""
zone_res = session.post(
    FOREVER_API_URL,
    json={"query": zones_query, "variables": {"zoneId": TARGET_ZONE_ID}},
    headers=api_headers
).json()

zone_info = zone_res.get("data", {}).get("worldData", {}).get("zone", {})
encounters = zone_info.get("encounters", [])
print(f"대상 레이드: {zone_info.get('name')} (보스 {len(encounters)}마리)")

# 3. 보스별 상위 랭킹 수집 (포인트 절약을 위해 보스당 최대 5페이지=500명까지 수집)
player_boss_scores = {}

rank_query = """
query($encId: Int, $page: Int) {
  worldData {
    encounter(id: $encId) {
      characterRankings(serverRegion: "KR", page: $page)
    }
  }
}
"""

for enc in encounters:
    enc_id = enc["id"]
    page = 1
    while page <= 5:  # 포인트 초과 방지를 위해 보스당 5페이지 제한
        res = session.post(
            FOREVER_API_URL,
            json={"query": rank_query, "variables": {"encId": enc_id, "page": page}},
            headers=api_headers
        ).json()

        if "errors" in res:
            print("API 에러 발생:", res["errors"][0]["message"])
            break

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

        if not rank_obj.get("hasMorePages"):
            break
        page += 1
        time.sleep(0.2)

# 4. Data.lua 파일 생성
if player_boss_scores:
    with open("Data.lua", "w", encoding="utf-8") as f:
        f.write("MyWCLData = {\n")
        for name, scores_dict in sorted(player_boss_scores.items()):
            avg_score = sum(scores_dict.values()) / len(scores_dict)
            f.write(f'    ["{name}"] = {avg_score:.1f},\n')
        f.write("}\n")
    print(f"총 {len(player_boss_scores)}명의 데이터 저장 완료!")
else:
    print("수집된 데이터가 없습니다. (포인트 충전 대기 또는 serverRegion 확인 필요)")
