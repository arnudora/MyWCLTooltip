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

# 2. 전체 Zone 목록에서 지하굴(Barrow Deeps), 하이잘(Hyjal Summit), 오닉시아(Onyxia) 자동 탐색
TARGET_KEYWORDS = ["barrow deeps", "hyjal", "onyxia"]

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
all_zones = zones_res.get("data", {}).get("worldData", {}).get("zones", [])

target_zones = [
    z for z in all_zones
    if any(kw in z.get("name", "").lower() for kw in TARGET_KEYWORDS)
]

print("수집 대상 레이드:", [(z["id"], z["name"]) for z in target_zones])

# 3. 3개 레이드의 모든 보스 랭킹 수집 후 순위 기반 상위 퍼센트 계산
player_boss_scores = {}

rank_query = """
query($encId: Int, $page: Int) {
  worldData {
    encounter(id: $encId) {
      characterRankings(page: $page)
    }
  }
}
"""

for z in target_zones:
    for enc in z.get("encounters", []):
        enc_id = enc["id"]
        enc_entries = []
        page = 1

        # 3개 레이드(총 23보스)를 1시간 포인트 한도 내에서 안정적으로 수집하기 위해 보스당 3페이지(300명) 제한
        while page <= 3:
            res = session.post(
                FOREVER_API_URL,
                json={"query": rank_query, "variables": {"encId": enc_id, "page": page}},
                headers=api_headers
            ).json()

            if "errors" in res:
                print(f"[{z['name']} - {enc['name']}] API 에러:", res["errors"][0]["message"])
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
                if name:
                    clean_name = name.split()[0] if " " in name else name
                    enc_entries.append(clean_name)

            if not rank_obj.get("hasMorePages"):
                break
            page += 1
            time.sleep(0.2)

        # 수집된 순위(1등 ~ N등)를 상위 퍼센트(0 ~ 100%)로 변환
        total = len(enc_entries)
        if total > 0:
            for idx, char_name in enumerate(enc_entries):
                pct = max(1.0, (1.0 - (idx / total)) * 100.0)
                if char_name not in player_boss_scores:
                    player_boss_scores[char_name] = {}
                prev = player_boss_scores[char_name].get(enc_id, 0)
                if pct > prev:
                    player_boss_scores[char_name][enc_id] = pct

# 4. Data.lua 파일 생성 (3개 레이드 전체 보스 최고 기록 평균)
if player_boss_scores:
    with open("Data.lua", "w", encoding="utf-8") as f:
        f.write("MyWCLData = {\n")
        for name, scores_dict in sorted(player_boss_scores.items()):
            avg_score = sum(scores_dict.values()) / len(scores_dict)
            f.write(f'    ["{name}"] = {avg_score:.1f},\n')
        f.write("}\n")
    print(f"총 {len(player_boss_scores)}명의 3개 레이드 통합 로그 저장 완료!")
else:
    print("수집된 데이터가 없습니다.")
