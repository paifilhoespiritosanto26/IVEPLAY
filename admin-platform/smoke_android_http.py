"""Smoke test against the local disposable HTTP container, never a remote endpoint."""
import json
import secrets
from urllib.request import Request, urlopen
from urllib.error import HTTPError

BASE = "http://127.0.0.1:8000"

def call(method, path, payload=None, key=None):
    headers = {"Accept": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    try:
        with urlopen(Request(BASE + path, data=data, headers=headers, method=method), timeout=10) as r:
            return r.status, json.load(r)
    except HTTPError as exc:
        return exc.code, {}

def main():
    assert call("GET", "/health") == (200, {"ok": True, "mode": "emulator"})
    for product in ("original", "pro", "premium", "ultra_hd"):
        key = secrets.token_hex(32)
        code, registration = call("POST", "/api/device/register", {"app": product, "device_key": key})
        assert code == 201
        path = "/api/device/" + registration["id"]
        code, state = call("GET", path, key=key)
        assert code == 200 and state["app"] == product and state["mac"] == registration["mac"]
        assert state["active"] is False and state["trial_available"] is True
        assert call("GET", path, key=secrets.token_hex(32))[0] != 200
        code, state = call("POST", path + "/trial", key=key)
        assert code == 200 and state["active"] is True
        assert state["expires_at"] - state["server_time"] == 259200
        assert call("POST", path + "/trial", key=key)[0] != 200
        print(product + ": HTTP lifecycle passed")

if __name__ == "__main__":
    main()
