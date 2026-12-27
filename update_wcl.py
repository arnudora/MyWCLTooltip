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

# Bandalar (ID: 3337) 랭킹 응답 구조 1회 확인
rank_query = """
query {
  worldData {
    encounter(id: 3337) {
      characterRankings(page: 1)
    }
  }
}
"""
res = session.post(FOREVER_API_URL, json={"query": rank_query}, headers=api_headers).json()
print("=== 실제 응답 구조 ===")
print(json.dumps(res, ensure_ascii=False)[:1500])
