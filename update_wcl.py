import os
import json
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

token_res = session.post(
    TOKEN_URL,
    auth=(CLIENT_ID, CLIENT_SECRET),
    data={"grant_type": "client_credentials"}
)
access_token = token_res.json()["access_token"]
api_headers = {"Authorization": f"Bearer {access_token}"}

# 1. Zone과 Encounter 목록 조회 및 출력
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
print("=== ZONES 응답 ===")
print(json.dumps(zones_res, ensure_ascii=False)[:1000])

zones = zones_res.get("data", {}).get("worldData", {}).get("zones", [])
if zones and zones[0].get("encounters"):
    first_enc_id = zones[0]["encounters"][0]["id"]
    
    # 2. 필터 없이 첫 번째 보스 랭킹 샘플 1개 조회 (서버지역/필드명 확인용)
    sample_query = """
    query($encId: Int) {
      worldData {
        encounter(id: $encId) {
          characterRankings(page: 1)
        }
      }
    }
    """
    sample_res = session.post(
        FOREVER_API_URL,
        json={"query": sample_query, "variables": {"encId": first_enc_id}},
        headers=api_headers
    ).json()
    print("=== RANKINGS 샘플 응답 ===")
    print(json.dumps(sample_res, ensure_ascii=False)[:1500])
