import os
import sqlite3
from pathlib import Path

from flask import Flask, jsonify, request, url_for
from werkzeug.exceptions import BadRequest, Conflict, HTTPException, NotFound

from storage import InvalidTransition, Store
from telemetry import instrument

STATUSES = ("open", "investigating", "resolved")
SEVERITIES = ("low", "medium", "high")


def payload(*fields):
    data = request.get_json()
    if not isinstance(data, dict) or data.keys() - set(fields):
        raise BadRequest("Expected a JSON object with only the documented fields.")
    return data


def page_number(name, default, minimum, maximum):
    raw = request.args.get(name, str(default))
    if (
        len(raw) > 10
        or not raw.isascii()
        or not raw.isdecimal()
        or not minimum <= int(raw) <= maximum
    ):
        raise BadRequest(f"{name} must be between {minimum} and {maximum}.")
    return int(raw)


def create_app(config=None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        DATABASE_PATH=os.getenv(
            "DATABASE_PATH", str(Path(app.instance_path) / "service.sqlite3")
        ),
        MAX_CONTENT_LENGTH=16384,
        TRACE_CONSOLE=os.getenv("TRACE_CONSOLE") == "1",
    )
    app.config.update(config or {})
    path = Path(app.config["DATABASE_PATH"])
    path.parent.mkdir(parents=True, exist_ok=True)
    store = Store(path)
    instrument(app)

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'"
        )
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        response = error.get_response()
        response.data = app.json.dumps({"error": error.description})
        response.content_type = "application/json"
        return response

    @app.errorhandler(sqlite3.OperationalError)
    def storage_unavailable(error):
        app.logger.exception("Database operation failed")
        return jsonify(error="Storage unavailable"), 503

    @app.get("/")
    def index():
        return jsonify(
            service="incident-api",
            endpoints=["/health", "/ready", "/counter", "/incidents", "/metrics"],
        )

    @app.get("/health")
    def health():
        return jsonify(status="healthy")

    @app.get("/ready")
    def ready():
        store.counter()
        return jsonify(status="ready")

    @app.route("/counter", methods=["GET", "POST"])
    def counter():
        if request.method != "POST":
            return jsonify(counter=store.counter())
        amount = payload("increment").get("increment", 1)
        if type(amount) is not int or not -1000000 <= amount <= 1000000:
            raise BadRequest(
                "increment must be an integer between -1000000 and 1000000."
            )
        try:
            return jsonify(counter=store.counter(amount))
        except sqlite3.IntegrityError as error:
            raise Conflict("Counter limit reached.") from error

    @app.post("/incidents")
    def create_incident():
        data = payload("title", "severity")
        title = data.get("title")
        severity = data.get("severity", "medium")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 160:
            raise BadRequest("title must contain 1 to 160 characters.")
        if severity not in SEVERITIES:
            raise BadRequest("severity must be low, medium or high.")
        row = store.create(title.strip(), severity)
        return (
            jsonify(row),
            201,
            {"Location": url_for("incident", incident_id=row["id"])},
        )

    @app.get("/incidents")
    def list_incidents():
        status = request.args.get("status")
        if status is not None and status not in STATUSES:
            raise BadRequest("Invalid status.")
        limit = page_number("limit", 20, 1, 100)
        offset = page_number("offset", 0, 0, 1000000000)
        return jsonify(
            items=store.list_incidents(status, limit, offset),
            limit=limit,
            offset=offset,
        )

    @app.route("/incidents/<int:incident_id>", methods=["GET", "PATCH"])
    def incident(incident_id):
        if incident_id > 2**63 - 1:
            raise NotFound()
        if request.method == "PATCH":
            status = payload("status").get("status")
            if status not in STATUSES:
                raise BadRequest("Invalid status.")
            try:
                row = store.transition(incident_id, status)
            except InvalidTransition as error:
                raise Conflict("Cannot move an incident backwards.") from error
        else:
            row = store.detail(incident_id)
        if row is None:
            raise NotFound()
        return jsonify(row)

    return app


if __name__ == "__main__":
    create_app().run()
