"""LLMError must survive being raised inside a span.

Each provider client raises LLMError inside
`with tracer.start_as_current_span(...)`. That context manager is built
on contextlib, which assigns `exc.__traceback__` as the exception leaves
the block. A frozen dataclass refuses the assignment, so LLMError turned
into FrozenInstanceError, the router's `except LLMError` caught nothing,
and retries, the NIM fallback and the circuit breaker never ran.

The other suites mock the whole router, so none of them exercised this
path. These tests go through a real span and the real router.
"""
from unittest.mock import patch

import pytest
from opentelemetry import trace

from app.core import llm_router, providers
from app.core.llm_errors import LLMError
from app.services import gemini_client


class _Upstream503(Exception):
    """Shaped like an SDK error: carries an HTTP status."""
    status_code = 503


def test_llm_error_survives_a_span():
    tracer = trace.get_tracer("test")
    with pytest.raises(LLMError) as info:
        with tracer.start_as_current_span("chat test-model"):
            raise LLMError("upstream_5xx", "gcp.gemini", "m", 503, "boom")
    assert info.value.error_type == "upstream_5xx"


def test_gemini_failure_surfaces_as_llm_error():
    with patch.object(gemini_client.client.models, "generate_content",
                      side_effect=_Upstream503("service unavailable")):
        with pytest.raises(LLMError) as info:
            gemini_client.generate_sql("how many orders", {"T1": ["C1"]})
    assert info.value.error_type == "upstream_5xx"
    assert info.value.is_transient


def test_router_falls_back_to_nim_when_gemini_fails():
    llm_router.gemini_breaker.record_success()   # start from a closed breaker
    with patch.object(gemini_client.client.models, "generate_content",
                      side_effect=_Upstream503("service unavailable")) as gemini, \
         patch.object(llm_router.nvidia_client, "generate_sql",
                      return_value="SELECT 1") as nim, \
         patch.object(llm_router.time, "sleep"):
        sql, provider = llm_router.LLMRouter().generate_sql("how many orders", {"T1": ["C1"]})

    assert (sql, provider) == ("SELECT 1", providers.NIM)
    assert gemini.call_count == llm_router.MAX_ATTEMPTS   # transient: retried
    nim.assert_called_once()
    llm_router.gemini_breaker.record_success()   # leave no state for other tests
