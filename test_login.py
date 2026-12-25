import urllib.request
import json

data = json.dumps({"email": "rohan.mehta", "password": "Vault#Str0ng!2027"}).encode()
req = urllib.request.Request(
    "http://localhost:8000/api/v1/auth/member/login",
    data=data,
    headers={"Content-Type": "application/json"}
)
try:
    r = urllib.request.urlopen(req, timeout=5)
    print(f"Status: {r.status}")
    print(json.dumps(json.loads(r.read()), indent=2)[:500])
except urllib.error.HTTPError as e:
    print(f"Error: {e.code}")
    body = e.read()
    print(f"Body: {body.decode()[:300]}")