import urllib.request
import json

# Try with "email" field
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

print("\n---\n")

# Try with "identifier" field
data2 = json.dumps({"identifier": "rohan.mehta", "password": "Vault#Str0ng!2027"}).encode()
req2 = urllib.request.Request(
    "http://localhost:8000/api/v1/auth/member/login",
    data=data2,
    headers={"Content-Type": "application/json"}
)
try:
    r2 = urllib.request.urlopen(req2, timeout=5)
    print(f"Status with identifier: {r2.status}")
    print(json.dumps(json.loads(r2.read()), indent=2)[:500])
except urllib.error.HTTPError as e2:
    print(f"Error with identifier: {e2.code}")
    body2 = e2.read()
    print(f"Body: {body2.decode()[:300]}")