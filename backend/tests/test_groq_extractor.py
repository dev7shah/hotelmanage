import json

import httpx
import pytest

from app.ai import groq
from app.ai.extractor import (
    ExtractionProviderError,
    ExtractionTimeoutError,
    ExtractionValidationError,
    validate_and_normalize_extraction,
)
from app.ai.providers import build_extractor
from app.config import Settings


def _mock_transport(monkeypatch, handler) -> None:
    transport = httpx.MockTransport(handler)
    client = httpx.Client
    monkeypatch.setattr(groq.httpx, "Client", lambda **opts: client(transport=transport, **opts))


def _build_groq_extractor():
    return build_extractor(
        Settings(ai_provider="groq", groq_api_key="test-groq-token"),
        "Housekeeping evaluation prompt.",
    )


def test_groq_uses_strict_schema_and_shared_validator(monkeypatch) -> None:
    message = "Can I have extra towels, and please skip cleaning today?"
    output = {
        "tasks": [
            {
                "type": "amenity_delivery",
                "description": "Deliver extra towels",
                "quantity": None,
                "source_excerpt": "extra towels",
            }
        ],
        "notes": [
            {
                "type": "skip_cleaning",
                "content": "Skip cleaning today",
                "duration": "today",
                "source_excerpt": "skip cleaning today",
            }
        ],
        "unhandled_clauses": [],
        "needs_review": False,
        "review_reason": None,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == groq.GROQ_COMPLETIONS_URL
        assert request.headers["Authorization"] == "Bearer test-groq-token"
        sent = json.loads(request.content)
        assert sent["model"] == "openai/gpt-oss-20b"
        assert sent["messages"][0]["content"] == "Housekeeping evaluation prompt."
        assert message in sent["messages"][1]["content"]
        response_format = sent["response_format"]
        assert response_format["type"] == "json_schema"
        assert response_format["json_schema"]["strict"]
        schema = response_format["json_schema"]["schema"]
        for entry in (schema, schema["$defs"]["ExtractedTask"], schema["$defs"]["ExtractedNote"]):
            assert set(entry["required"]) == set(entry["properties"])
            assert entry["additionalProperties"] is False
        quantity = schema["$defs"]["ExtractedTask"]["properties"]["quantity"]
        assert {"type": "null"} in quantity["anyOf"]
        assert "default" not in quantity
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(output)}, "finish_reason": "stop"}]
            },
        )

    _mock_transport(monkeypatch, handler)
    result = validate_and_normalize_extraction(message, _build_groq_extractor().extract(message))

    assert not result.needs_review
    assert len(result.tasks) == len(result.notes) == 1
    assert result.tasks[0].quantity is None
    assert result.notes[0].duration == "today"


def test_groq_rate_limit_does_not_expose_provider_response(monkeypatch) -> None:
    _mock_transport(
        monkeypatch,
        lambda request: httpx.Response(429, json={"error": {"message": "hidden response body"}}),
    )
    with pytest.raises(ExtractionProviderError, match="HTTP 429") as error:
        _build_groq_extractor().extract("Bring towels.")
    assert "hidden response body" not in str(error.value)


def test_groq_rejects_incomplete_output(monkeypatch) -> None:
    _mock_transport(
        monkeypatch,
        lambda request: httpx.Response(
            200,
            json={"choices": [{"message": {"content": "{}"}, "finish_reason": "length"}]},
        ),
    )
    with pytest.raises(ExtractionValidationError, match="incomplete"):
        _build_groq_extractor().extract("Bring towels.")


def test_groq_maps_network_timeout_to_extraction_timeout(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private diagnostic", request=request)

    _mock_transport(monkeypatch, handler)
    with pytest.raises(ExtractionTimeoutError, match="Groq extraction timed out"):
        _build_groq_extractor().extract("Bring towels.")
