import os
import requests

CLIENT_ID = os.environ["WCL_CLIENT_ID"]
CLIENT_SECRET = os.environ["WCL_CLIENT_SECRET"]

BASE_URL = "https://www.warcraftlogs" + ".com"
TOKEN_URL = BASE_URL + "/oauth/token"
API_URL = BASE_URL + "/api/v2/client"

session = requests.Session()
session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json"
})

# 1. 인증 토큰 발급
token_res = session.post(
    TOKEN_URL,
    auth=(CLIENT_ID, CLIENT_SECRET),
    data={"grant_type": "client_credentials"}
)

if token_res.status_code != 200:
    print("토큰 발급 실패 상태코드:", token_res.status_code)
    print("응답 내용:", token_res.text[:300])
    exit(1)

access_token = token_res.json()["access_token"]
api_headers = {"Authorization": f"Bearer {access_token}"}

# 2. 한국 서버 랭킹 조회 쿼리 (Zone ID는 대상 레이드에 맞게 수정 가능)
query = """
query($page: Int) {
  worldData {
    zone(id: 1015) {
      rankings(serverRegion: "KR", page: $page)
    }
  }
}
"""

player_scores = {}
page = 1

while True:
    res = session.post(
        API_URL,
        json={"query": query, "variables": {"page": page}},
        headers=api_headers
    )
    
    if res.status_code != 200:
        print("API 조회 실패 상태코드:", res.status_code)
        print("응답 내용:", res.text[:300])
        break

    data = res.json()
    zone_data = data.get("data", {}).get("worldData", {}).get("zone")
    if not zone_data or not zone_data.get("rankings"):
        break
        
    rankings_obj = zone_data["rankings"]
    rankings = rankings_obj.get("rankings", [])
    if not rankings:
        break
        
    for entry in rankings:
        name = entry.get("name")
        score = entry.get("rankPercent")
        if name and score is not None:
            if name not in player_scores or score > player_scores[name]:
                player_scores[name] = score
                
    if not rankings_obj.get("hasMorePages"):
        break
    page += 1

# 3. Data.lua 파일 생성
with open("Data.lua", "w", encoding="utf-8") as f:
    f.write("MyWCLData = {\n")
    for name, score in sorted(player_scores.items()):
        f.write(f'    ["{name}"] = {score:.1f},\n')
    f.write("}\n")

print(f"총 {len(player_scores)}명의 데이터 저장 완료!")
