import os
import time
import bisect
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

print(f"총 {len(encounters)}개 보스 대상 한국 유저 100% 수집 시작")

# 3. 보스별 글로벌 기준표(DPS 샘플) + 한국(KR) 유저 전원 수집
global_query = """
query($encId: Int, $page: Int) {
  worldData {
    encounter(id: $encId) {
      characterRankings(page: $page)
    }
  }
}
"""

kr_query = """
query($encId: Int, $slug: String, $page: Int) {
  worldData {
    encounter(id: $encId) {
      characterRankings(serverRegion: "KR", serverSlug: $slug, page: $page)
    }
  }
}
"""

KR_SLUGS = ["pvp", "normal", "roleplay", "roleplay-pvp"]
SAMPLE_PAGES = [1, 5, 15, 30]
player_boss_scores = {}

for z_name, enc_id, enc_name in encounters:
    # 3-1. 글로벌 순위 분포 샘플링 (1, 5, 15, 30페이지의 DPS를 표본으로 삼아 글로벌 백분위 산출)
    global_amounts = []
    for sample_page in SAMPLE_PAGES:
        g_res = session.post(FOREVER_API_URL, json={"query": global_query, "variables": {"encId": enc_id, "page": sample_page}}, headers=api_headers).json()
        if "errors" in g_res:
            break
        g_ranks = g_res.get("data", {}).get("worldData", {}).get("encounter", {}).get("characterRankings", {}).get("rankings", [])
        if not g_ranks:
            break
        for r in g_ranks:
            if r.get("amount"):
                global_amounts.append(r["amount"])
        time.sleep(0.1)
    global_amounts.sort()

    # 3-2. 한국(KR) 4개 서버의 모든 한국 유저 100% 수집
    for slug in KR_SLUGS:
        page = 1
        while True:
            k_res = session.post(FOREVER_API_URL, json={"query": kr_query, "variables": {"encId": enc_id, "slug": slug, "page": page}}, headers=api_headers).json()
            if "errors" in k_res:
                break
            rank_obj = k_res.get("data", {}).get("worldData", {}).get("encounter", {}).get("characterRankings", {})
            rankings = rank_obj.get("rankings", [])
            if not rankings:
                break

            for entry in rankings:
                name = entry.get("name")
                amt = entry.get("amount", 0)
                if not name:
                    continue

                # 글로벌 표본 대비 상위 몇 퍼센트인지 계산
                if global_amounts:
                    pos = bisect.bisect_left(global_amounts, amt)
                    pct = max(1.0, min(99.9, (pos / len(global_amounts)) * 100.0))
                else:
                    pct = 50.0

                names = {name}
                if " " in name:
                    names.add(name.split()[0])

                for n in names:
                    if n not in player_boss_scores:
                        player_boss_scores[n] = {}
                    if pct > player_boss_scores[n].get(enc_id, 0):
                        player_boss_scores[n][enc_id] = pct

            if not rank_obj.get("hasMorePages"):
                break
            page += 1
            time.sleep(0.1)

# 4. Data.lua 파일 생성
with open("Data.lua", "w", encoding="utf-8") as f:
    f.write("MyWCLData = {\n")
    for name, scores_dict in sorted(player_boss_scores.items()):
        avg_score = sum(scores_dict.values()) / len(scores_dict)
        f.write(f'    ["{name}"] = {avg_score:.1f},\n')
    f.write("}\n")

print(f"한국 유저 총 {len(player_boss_scores)}명의 글로벌 기준 로그 저장 완료!")
