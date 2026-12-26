"""Generate a small, bounded stream of synthetic traffic for the local dashboard."""

import time

from smoke import call


def main():
    for batch in range(6):
        resource = call(
            "POST",
            "/incidents",
            {"title": f"Demo {batch + 1}: delayed jobs", "severity": "medium"},
            201,
        )
        path = f"/incidents/{resource['id']}"
        call("PATCH", path, {"status": "investigating"})
        for _ in range(2 + batch % 3):
            call("GET", path)
            call("GET", "/incidents?status=investigating")
            time.sleep(1)
        call("PATCH", path, {"status": "resolved"})
        if batch % 2:
            call("PATCH", path, {"status": "open"}, 409)
        time.sleep(3)
    print(
        "Created and resolved six demo incidents. Three invalid reopens returned 409."
    )


if __name__ == "__main__":
    main()
