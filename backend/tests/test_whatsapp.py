import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import whatsapp
from app.config import Settings, WhatsAppStayBinding, get_settings
from app.errors import AppError
from app.main import app
from app.models import Room
from app.services.whatsapp import verify_webhook

NUMBER = "15551230123"
OTHER = "15559990123"
URL = "/api/v1/whatsapp/webhook"


def _settings() -> Settings:
    return Settings(
        whatsapp_enabled=True,
        whatsapp_app_secret="test-app-secret",
        whatsapp_verify_token="test-verify-token",
        whatsapp_access_token="test-access-token",
        whatsapp_phone_number_id="100200300",
        whatsapp_graph_version="v24.0",
    )


def _event(
    settings: Settings,
    message_id: str,
    sender: str,
    *,
    selection: str | None = None,
    text: str | None = None,
    timestamp: datetime | None = None,
) -> tuple[bytes, str]:
    content = {"type": "text", "text": {"body": text or "hello"}}
    if selection:
        content = {"type": "interactive", "interactive": {"list_reply": {"id": selection}}}
    message = {
        "id": message_id,
        "from": sender,
        "timestamp": int((timestamp or datetime.now(UTC)).timestamp()),
        **content,
    }
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": settings.whatsapp_phone_number_id},
                            "messages": [message],
                        },
                    }
                ]
            }
        ],
    }
    body = json.dumps(payload).encode()
    key = settings.whatsapp_app_secret.get_secret_value().encode()
    return body, "sha256=" + hmac.digest(key, body, "sha256").hex()


def test_webhook_rejects_unsigned_mutations_and_other_phone_ids() -> None:
    settings = _settings()
    body, signature = _event(settings, "wamid.verified", NUMBER)
    assert verify_webhook(body, signature, settings)[0].sender == NUMBER
    with pytest.raises(AppError) as error:
        verify_webhook(body + b" ", signature, settings)
    assert error.value.status_code == 403
    settings.whatsapp_phone_number_id = "222333444"
    body, signature = _event(settings, "wamid.foreign", NUMBER)
    settings.whatsapp_phone_number_id = "100200300"
    assert verify_webhook(body, signature, settings) == []
    settings.whatsapp_enabled = False
    with pytest.raises(AppError) as error:
        verify_webhook(body, signature, settings)
    assert error.value.status_code == 404


def test_webhook_guest_flow_with_mocked_cloud_transport(
    client: TestClient, db_session: Session, monkeypatch
) -> None:
    settings = _settings()
    room = db_session.scalar(select(Room).where(Room.number == "101"))
    settings.whatsapp_stay_bindings = {
        NUMBER: WhatsAppStayBinding(
            stay_id=room.current_stay_id, verified_at=datetime.now(UTC) - timedelta(minutes=2)
        ),
    }
    sent = []

    class Transport:
        def __init__(self, _settings):
            pass

        def send(self, recipient, content):
            sent.append((recipient, content))

    monkeypatch.setattr(whatsapp, "CloudTransport", Transport)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    challenge = client.get(
        URL,
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "test-verify-token",
            "hub.challenge": "123",
        },
    )
    assert challenge.status_code == 200 and challenge.text == "123"

    def webhook(message_id, sender=NUMBER, **kwargs):
        body, signature = _event(settings, message_id, sender, **kwargs)
        response = client.post(URL, content=body, headers={"X-Hub-Signature-256": signature})
        assert response.status_code == 200, response.text

    webhook("wamid.menu")
    assert sent[-1][1]["type"] == "interactive"
    webhook("wamid.towels", selection="service:towels")
    webhook("wamid.towels", selection="service:towels")
    assert len(sent) == 2
    webhook("wamid.unknown", OTHER, selection="service:towels")
    assert sent[-1][0] == OTHER and "verify" in sent[-1][1]["text"]["body"]
    webhook("wamid.old", timestamp=datetime.now(UTC) - timedelta(days=2))
    assert len(sent) == 3
    webhook("wamid.natural", text="Could I have something comfortable?")
    requests = [
        req for req in client.get("/api/v1/guest-requests").json() if req["channel"] == "whatsapp"
    ]
    assert len(requests) == 2
    quick = next(req for req in requests if req["action_code"] == "towels")
    natural = next(req for req in requests if req["action_code"] is None)
    assert quick["external_message_id"] == "wamid.towels" and len(quick["tasks"]) == 1
    assert natural["status"] == "needs_review" and not natural["tasks"]
    assert client.post(f"/api/v1/tasks/{quick['tasks'][0]['id']}/complete").status_code == 200
    webhook("wamid.status", text="status")
    assert f"Request #{quick['id']}: completed" in sent[-1][1]["text"]["body"]
