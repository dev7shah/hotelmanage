import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import cloudflare
from app.ai.cloudflare import CloudflareExtractor
from app.ai.extractor import (
    AIExtractionResult,
    ExtractionProviderError,
    ExtractionTimeoutError,
    ExtractionValidationError,
    validate_and_normalize_extraction,
)
from app.api.deps import get_extractor
from app.config import Settings
from app.main import app
from scripts.eval_ai import DATASET_PATH, matches_expected

ACCOUNT_ID = "a" * 32
API_TOKEN = "test-cloudflare-token"


def _mock_transport(monkeypatch, handler) -> None:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient
    monkeypatch.setattr(
        cloudflare.httpx, "AsyncClient", lambda **opts: client(transport=transport, **opts)
    )


def _build_cloudflare_extractor(account_id: str = ACCOUNT_ID):
    return CloudflareExtractor(
        Settings(
            cloudflare_account_id=account_id,
            cloudflare_api_token=API_TOKEN,
        ),
        "Keep the request grounded in the guest message.",
    )


@pytest.mark.parametrize("serialized", [False, True])
def test_cloudflare_uses_schema_mode_and_parses_both_response_shapes(
    monkeypatch, serialized: bool
) -> None:
    case = next(
        case
        for case in json.loads(DATASET_PATH.read_text())
        if case["id"] == "required_mixed_request"
    )
    expected = AIExtractionResult.model_validate(case["expected"])
    output = expected.model_dump(mode="json")

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == (
            f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}"
            "/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
        )
        assert request.headers["Authorization"] == f"Bearer {API_TOKEN}"
        sent = json.loads(request.content)
        assert sent["messages"][0]["content"] == "Keep the request grounded in the guest message."
        assert case["message"] in sent["messages"][1]["content"]
        assert sent["response_format"]["type"] == "json_schema"
        schema = sent["response_format"]["json_schema"]
        assert set(schema["required"]) == set(AIExtractionResult.model_fields)
        assert schema["additionalProperties"] is False
        content = json.dumps(output) if serialized else output
        return httpx.Response(200, json={"success": True, "result": {"response": content}})

    _mock_transport(monkeypatch, handler)
    raw = _build_cloudflare_extractor().extract(case["message"])
    result = validate_and_normalize_extraction(case["message"], raw)
    assert matches_expected(result, expected)


@pytest.mark.parametrize("content", ["not valid JSON", {}, {"tasks": []}])
def test_cloudflare_rejects_invalid_or_incomplete_extraction(monkeypatch, content) -> None:
    _mock_transport(
        monkeypatch,
        lambda request: httpx.Response(
            200, json={"success": True, "result": {"response": content}}
        ),
    )
    with pytest.raises(ExtractionValidationError, match="invalid or incomplete JSON"):
        _build_cloudflare_extractor().extract("Bring towels.")


def test_cloudflare_maps_timeout(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private detail", request=request)

    _mock_transport(monkeypatch, handler)
    with pytest.raises(ExtractionTimeoutError, match="Cloudflare extraction timed out"):
        _build_cloudflare_extractor().extract("Bring towels.")


def test_cloudflare_deadline_cancels_the_in_flight_request(monkeypatch) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(2)
        pytest.fail("Cloudflare should have been cancelled before completion")

    monkeypatch.setattr(cloudflare, "CLOUDFLARE_DEADLINE_SECONDS", 0.02)
    _mock_transport(monkeypatch, handler)
    with pytest.raises(ExtractionTimeoutError):
        _build_cloudflare_extractor().extract("Bring towels.")


def test_cloudflare_network_failure_hides_private_details(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("private detail", request=request)

    _mock_transport(monkeypatch, handler)
    with pytest.raises(ExtractionProviderError, match="Could not connect to Cloudflare") as error:
        _build_cloudflare_extractor().extract("Bring towels.")
    assert "private detail" not in str(error.value)


def test_cloudflare_rejects_bad_account_id_before_sending(monkeypatch) -> None:
    _mock_transport(monkeypatch, lambda request: pytest.fail("Expected no provider call"))
    with pytest.raises(ExtractionProviderError, match="CLOUDFLARE_ACCOUNT_ID"):
        _build_cloudflare_extractor(account_id="").extract("Bring towels.")


@pytest.mark.parametrize("status", [401, 403, 429, 503, 200])
def test_cloudflare_failure_preserves_request_and_returns_a_guest_receipt(
    client: TestClient, monkeypatch, status: int
) -> None:
    envelope = (
        {"success": True, "result": {"response": "private detail"}}
        if status == 200
        else {"errors": [{"message": "private detail"}]}
    )
    _mock_transport(
        monkeypatch,
        lambda request: httpx.Response(status, json=envelope),
    )
    app.dependency_overrides[get_extractor] = _build_cloudflare_extractor
    room = client.get("/api/v1/guest-requests/demo-room").json()
    message = "Could we get more towels?"
    response = client.post(
        "/api/v1/guest-requests/demo",
        json={"room_id": room["room_id"], "stay_id": room["stay_id"], "message": message},
    )
    assert response.status_code == 201
    assert response.json() == {"processing_state": "needs_review"}
    inbox = client.get("/api/v1/guest-requests", params={"status": "attention"}).json()
    body = next(item for item in inbox if item["original_message"] == message)
    assert body["processing_state"] == "needs_review"
    assert body["original_message"] == message
    assert body["tasks"] == body["notes"] == []
    expected = "invalid or incomplete JSON" if status == 200 else f"HTTP {status}"
    assert expected in body["failure_reason"]
    assert "private detail" not in body["failure_reason"]
