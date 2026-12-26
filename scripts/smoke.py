"""Local smoke test. Run against an isolated Compose project only."""

import json
import os
import subprocess
from http.client import HTTPConnection


def call(method, path, data=None, expected=200):
    conn = HTTPConnection("127.0.0.1", int(os.getenv("API_PORT", "5000")), timeout=10)
    try:
        body = json.dumps(data) if data is not None else None
        conn.request(method, path, body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        raw = response.read()
        if response.status != expected:
            raise RuntimeError(
                f"{method} {path}: {response.status}, expected {expected}"
            )
        return raw.decode() if path == "/metrics" else json.loads(raw)
    finally:
        conn.close()


def main():
    if not os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("smoke-"):
        raise SystemExit("Use a dedicated COMPOSE_PROJECT_NAME starting with smoke-")
    call("GET", "/ready")
    call("POST", "/counter", {"increment": True}, 400)
    count = call("POST", "/counter", {"increment": 5})
    resource = call(
        "POST", "/incidents", {"title": "Synthetic queue lag", "severity": "high"}, 201
    )
    path = f"/incidents/{resource['id']}"
    call("PATCH", path, {"status": "resolved"})
    call("PATCH", path, {"status": "open"}, 409)
    if "http_requests_total" not in call("GET", "/metrics"):
        raise RuntimeError("Missing metrics")
    subprocess.run(
        [
            "docker",
            "compose",
            "up",
            "-d",
            "--no-build",
            "--force-recreate",
            "--wait",
            "--wait-timeout",
            "60",
            "api",
        ],
        check=True,
    )
    history = call("GET", path)["history"]
    if [e["status"] for e in history] != ["open", "resolved"] or call(
        "GET", "/counter"
    ) != count:
        raise RuntimeError("Data changed after container recreation")
    print("HTTP checks and data persistence after container recreation passed.")


if __name__ == "__main__":
    main()
