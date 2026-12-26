import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from app import create_app
from storage import Store


class ApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite3"
        self.config = {
            "TESTING": True,
            "DATABASE_PATH": self.path,
            "TRACE_CONSOLE": False,
        }
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def create(self, title="Slow checkout"):
        response = self.client.post(
            "/incidents", json={"title": title, "severity": "high"}
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["status"], "open")
        return response.headers["Location"]

    def test_liveness_and_readiness(self):
        self.assertEqual(self.client.get("/health").json, {"status": "healthy"})
        self.assertEqual(self.client.get("/ready").json, {"status": "ready"})
        self.assertIn("/incidents", self.client.get("/").json["endpoints"])

    def test_storage_failure_does_not_leak_details(self):
        with patch.object(
            Store, "counter", side_effect=sqlite3.OperationalError("internal path")
        ):
            with self.assertLogs(self.app.logger, level="ERROR"):
                result = self.client.get("/ready")
            self.assertEqual(result.status_code, 503)
            self.assertNotIn(b"internal path", result.data)
            self.assertEqual(self.client.get("/health").status_code, 200)

    def test_counter_compatibility_and_persistence(self):
        self.assertEqual(self.client.post("/counter", json={}).json, {"counter": 1})
        self.assertEqual(
            self.client.post("/counter", json={"increment": 10}).json, {"counter": 11}
        )
        self.assertEqual(
            self.client.post("/counter", json={"increment": -2}).json, {"counter": 9}
        )
        new = create_app(self.config).test_client()
        self.assertEqual(new.get("/counter").json, {"counter": 9})

    def test_counter_concurrent_writes(self):
        def increment(_):
            return self.app.test_client().post("/counter", json={}).json["counter"]

        with ThreadPoolExecutor(max_workers=6) as pool:
            values = list(pool.map(increment, range(30)))
        self.assertEqual(sorted(values), list(range(1, 31)))

    def test_reject_invalid_counter(self):
        for data in [
            [],
            {"other": 1},
            *({"increment": v} for v in [True, 1.1, "2", None, 1000001]),
        ]:
            with self.subTest(data=data):
                self.assertEqual(
                    self.client.post("/counter", json=data).status_code, 400
                )
        self.assertEqual(self.client.get("/counter").json, {"counter": 0})

    def test_content_and_size(self):
        for body, media, code in [
            ("{}", "text/plain", 415),
            ("{", "application/json", 400),
            ("x" * 17000, "application/json", 413),
        ]:
            result = self.client.post("/incidents", data=body, content_type=media)
            self.assertEqual(result.status_code, code)
            self.assertIn("error", result.json)

    def test_incident_validation(self):
        for data in [
            {},
            {"title": "  "},
            {"title": "z" * 161},
            {"title": "OK", "severity": "bad"},
            {"title": False},
        ]:
            self.assertEqual(self.client.post("/incidents", json=data).status_code, 400)
        self.assertEqual(
            self.client.patch(self.create(), json={"status": "bad"}).status_code, 400
        )

    def test_history_and_idempotency(self):
        url = self.create()
        for status in ["investigating", "investigating", "resolved", "resolved"]:
            self.assertEqual(
                self.client.patch(url, json={"status": status}).json["status"], status
            )
        self.assertEqual(
            self.client.patch(url, json={"status": "open"}).status_code, 409
        )
        detail = create_app(self.config).test_client().get(url).json
        self.assertEqual(
            [event["status"] for event in detail["history"]],
            ["open", "investigating", "resolved"],
        )

    def test_atomic_history(self):
        url = self.create()
        with (
            patch.object(
                Store, "_record", side_effect=sqlite3.OperationalError("write failed")
            ),
            self.assertLogs(self.app.logger, level="ERROR"),
        ):
            self.assertEqual(
                self.client.patch(url, json={"status": "resolved"}).status_code, 503
            )
        self.assertEqual(self.client.get(url).json["status"], "open")

    def test_filters_and_paging(self):
        first = self.create("First")
        self.create("Second")
        self.client.patch(first, json={"status": "resolved"})
        self.assertEqual(
            self.client.get("/incidents?limit=1&offset=1").json["items"][0]["title"],
            "First",
        )
        self.assertEqual(
            [
                r["title"]
                for r in self.client.get("/incidents?status=open").json["items"]
            ],
            ["Second"],
        )
        for q in ["limit=101", "limit=0", "offset=-1", "status=err", "limit=test"]:
            self.assertEqual(self.client.get("/incidents?" + q).status_code, 400)

    def test_unknown_incident(self):
        for method in ["GET", "PATCH"]:
            response = self.client.open(
                "/incidents/42", method=method, json={"status": "resolved"}
            )
            self.assertEqual(response.status_code, 404)
        self.assertEqual(
            self.client.get("/incidents/9223372036854775808").status_code, 404
        )

    def test_metrics_use_bounded_route_names(self):
        self.client.get("/incidents/123456")
        response = self.client.get("/metrics")
        self.assertIn(b'route="/incidents/<int:incident_id>"', response.data)
        self.assertNotIn(b"/incidents/123456", response.data)
        self.assertIn(b"http_request_duration_seconds_bucket", response.data)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_method_errors_preserve_allow_header(self):
        response = self.client.delete("/counter")
        self.assertEqual(response.status_code, 405)
        self.assertIn("POST", response.headers["Allow"])
        self.assertIn("Content-Security-Policy", response.headers)
