import os
import requests

CLIENT_ID = os.environ["WCL_CLIENT_ID"]
CLIENT_SECRET = os.environ["WCL_CLIENT_SECRET"]

BASE_URL = "https://www.warcraftlogs" + ".com"
CLASSIC_API_URL = "https://classic.warcraftlogs" + ".com/api/v2/client"
TOKEN_URL = BASE_URL + "/oauth/token"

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

# 2. 사용 가능한 Zone 목록 먼저 확인
zones_query = """
query {
  worldData {
    zones {
      id
      name
    }
  }
}
"""
zones_res = session.post(CLASSIC_API_URL, json={"query": zones_query}, headers=api_headers).json()
zones = zones_res.get("data", {}).get("worldData", {}).get("zones", [])
print("조회 가능한 Zone 목록:", zones)

# 3. 한국 서버(KR) 랭킹 데이터 수집 (와우 포에버/클래식 활성 Zone 대상)
player_scores = {}

for z in zones:
    z_id = z["id"]
    query = """
    query($zoneId: Int, $page: Int) {
      worldData {
        zone(id: $zoneId) {
          rankings(serverRegion: "KR", page: $page)
        }
      }
    }
    """
    page = 1
    while True:
        res = session.post(
            CLASSIC_API_URL,
            json={"query": query, "variables": {"zoneId": z_id, "page": page}},
            headers=api_headers
        ).json()
        
        zone_data = res.get("data", {}).get("worldData", {}).get("zone")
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
                    
        if not rankings_obj.get("hasMorePages") or page >= 20:
            break
        page += 1

# 4. Data.lua 파일 생성
with open("Data.lua", "w", encoding="utf-8") as f:
    f.write("MyWCLData = {\n")
    for name, score in sorted(player_scores.items()):
        f.write(f'    ["{name}"] = {score:.1f},\n')
    f.write("}\n")

print(f"총 {len(player_scores)}명의 데이터 저장 완료!")
