"""Drill 4 / security test: send forged and expired tokens; expect 401 for every call, nothing returned.
Usage: python tests/security/forged_tokens.py --base-url http://localhost:8080 --count 20"""
import argparse
import base64
import json
import time
import urllib.error
import urllib.request

p = argparse.ArgumentParser()
p.add_argument("--base-url", default="http://localhost:8080")
p.add_argument("--count", type=int, default=20)
a = p.parse_args()


def b64(d):
    return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()


forged = b64({"alg": "HS256", "typ": "JWT"}) + "." + b64({"sub": "attacker", "role": "administrator", "exp": int(time.time()) + 999}) + ".c2lnbmF0dXJl"
none_alg = b64({"alg": "none"}) + "." + b64({"sub": "x", "role": "doctor"}) + "."
codes = []
for i in range(a.count):
    tok = [forged, none_alg, "expired.token.value"][i % 3]
    r = urllib.request.Request(a.base_url + "/v1/patients/P-1001", headers={"authorization": "Bearer " + tok})
    try:
        urllib.request.urlopen(r, timeout=10)
        codes.append(200)
    except urllib.error.HTTPError as e:
        codes.append(e.code)
print("status codes:", {c: codes.count(c) for c in set(codes)})
print("PASS" if all(c == 401 for c in codes) else "FAIL: some forged tokens were accepted")
