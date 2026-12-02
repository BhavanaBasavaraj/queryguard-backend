"""Exporter selection and behaviour (Step 2.3).

These build exporters directly instead of calling setup_tracing(), which
registers a global provider once per process and is switched off for the
suite in conftest. Every setting is set explicitly: a developer's .env
may say OTEL_EXPORTER=otlp, and a test that relied on the default would
pass on one machine and fail on another.
"""
import http.server
import threading
import time

import pytest
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExportResult,
)

from app.config import settings
from app.core import telemetry


def test_console_selected(monkeypatch):
    monkeypatch.setattr(settings, "otel_exporter", "console")
    assert type(telemetry._build_exporter()) is ConsoleSpanExporter


def test_otlp_selected_case_insensitively(monkeypatch):
    monkeypatch.setattr(settings, "otel_exporter", " OTLP ")
    assert isinstance(telemetry._build_exporter(), OTLPSpanExporter)


def test_unknown_exporter_fails_at_startup(monkeypatch):
    # A typo must not fall back to console: that would look like tracing
    # works while LogWatch receives nothing.
    monkeypatch.setattr(settings, "otel_exporter", "otel")
    with pytest.raises(ValueError, match="'console' or 'otlp'"):
        telemetry._build_exporter()


class _Capture(http.server.BaseHTTPRequestHandler):
    """Stands in for the Collector and records the one request it gets."""
    received = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _Capture.received.append((self.path, self.headers["Content-Type"], body))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


def test_otlp_exporter_posts_protobuf_to_the_endpoint(monkeypatch):
    server = http.server.HTTPServer(("127.0.0.1", 0), _Capture)
    port = server.server_address[1]
    worker = threading.Thread(target=server.handle_request, daemon=True)
    worker.start()

    monkeypatch.setattr(settings, "otel_exporter", "otlp")
    monkeypatch.setattr(settings, "otel_exporter_otlp_endpoint",
                        f"http://127.0.0.1:{port}/v1/traces")
    monkeypatch.setattr(settings, "otel_exporter_otlp_timeout", 5.0)

    provider = TracerProvider()
    # Simple, not Batch: export happens synchronously when the span ends,
    # so the request has arrived by the time the assertions run.
    provider.add_span_processor(SimpleSpanProcessor(telemetry._build_exporter()))
    with provider.get_tracer("test").start_as_current_span("chat test-model"):
        pass
    worker.join(timeout=5)
    provider.shutdown()
    server.server_close()

    path, content_type, body = _Capture.received[-1]
    assert path == "/v1/traces"
    assert content_type == "application/x-protobuf"
    assert b"chat test-model" in body


def test_otlp_export_to_absent_collector_gives_up_within_timeout(monkeypatch):
    # Port 9 (discard) has nothing listening on a dev machine. The export
    # must fail and return, not hang: this runs on the BatchSpanProcessor
    # thread, and a hung export would let the queue fill and drop spans.
    monkeypatch.setattr(settings, "otel_exporter", "otlp")
    monkeypatch.setattr(settings, "otel_exporter_otlp_endpoint",
                        "http://127.0.0.1:9/v1/traces")
    monkeypatch.setattr(settings, "otel_exporter_otlp_timeout", 1.0)
    exporter = telemetry._build_exporter()

    provider = TracerProvider()
    span = provider.get_tracer("test").start_span("chat test-model")
    span.end()

    started = time.monotonic()
    result = exporter.export([span])
    elapsed = time.monotonic() - started
    exporter.shutdown()

    assert result is SpanExportResult.FAILURE
    assert elapsed < 3.0
