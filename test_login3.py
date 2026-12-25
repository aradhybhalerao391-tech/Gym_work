import urllib.request
import json

# Owner login
data = json.dumps({"email": "owner@royalgym.local", "password": "RoyalGym@2026"}).encode()
req = urllib.request.Request(
    "http://localhost:8000/api/v1/auth/owner/login",
    data=data,
    headers={"Content-Type": "application/json"}
)
try:
    r = urllib.request.urlopen(req, timeout=5)
    print(f"Owner login: {r.status}")
    print(json.dumps(json.loads(r.read()), indent=2)[:500])
except urllib.error.HTTPError as e:
    print(f"Error: {e.code}")
    body = e.read()
    print(f"Body: {body.decode()[:300]}")