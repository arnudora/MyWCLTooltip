import os
import json
import requests

CLIENT_ID = os.environ["WCL_CLIENT_ID"]
CLIENT_SECRET = os.environ["WCL_CLIENT_SECRET"]

TOKEN_URL = "https://www.warcraftlogs" + ".com/oauth/token"
FOREVER_API_URL = "https://forever.warcraftlogs" + ".com/api/v2/client"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})

token_res = session.post(TOKEN_URL, auth=(CLIENT_ID, CLIENT_SECRET), data={"grant_type": "client_credentials"})
headers = {"Authorization": f"Bearer {token_res.json()['access_token']}"}

# 1. 와우 포에버의 모든 서버(Region & Server) 목록 조회
query = """
query {
  worldData {
    regions {
      id
      name
      slug
      servers {
        data {
          id
          name
          slug
        }
      }
    }
  }
}
"""
res = session.post(FOREVER_API_URL, json={"query": query}, headers=headers).json()
print("=== 와우 포에버 서버 목록 ===")
print(json.dumps(res, ensure_ascii=False))
