"""Request metrics use route templates, never individual URLs or incident titles."""

import time

from flask import Response, g, request
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.trace import StatusCode
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)


def instrument(app):
    registry = CollectorRegistry()
    requests = Counter(
        "http_requests",
        "Responses by route",
        ["method", "route", "status"],
        registry=registry,
    )
    latency = Histogram(
        "http_request_duration_seconds",
        "Time to create a response",
        ["route"],
        registry=registry,
    )
    tracer = trace.get_tracer(__name__)
    if app.config["TRACE_CONSOLE"]:
        provider = TracerProvider(
            resource=Resource.create({"service.name": "incident-api"})
        )
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        tracer = provider.get_tracer(__name__)

    @app.before_request
    def start_request():
        g.started = time.perf_counter()
        g.route = request.url_rule.rule if request.url_rule else "unmatched"
        g.method = (
            request.method
            if request.method in {"GET", "POST", "PATCH", "HEAD", "OPTIONS"}
            else "OTHER"
        )
        g.span = tracer.start_span(f"{g.method} {g.route}", kind=trace.SpanKind.SERVER)

    @app.after_request
    def record_response(response):
        if request.endpoint != "metrics":
            requests.labels(g.method, g.route, str(response.status_code)).inc()
            latency.labels(g.route).observe(time.perf_counter() - g.started)
        g.span.set_attribute("http.response.status_code", response.status_code)
        if response.status_code >= 500:
            g.span.set_status(StatusCode.ERROR)
        return response

    @app.teardown_request
    def end_request(error):
        span = g.pop("span", None)
        if span is not None:
            if error is not None:
                span.set_status(StatusCode.ERROR)
            span.end()

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)
