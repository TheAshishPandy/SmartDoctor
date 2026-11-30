from uuid import uuid4

import pytest
from fastapi import HTTPException
from app.api import integrations
from app.main import app
from app.models import AppNotification, Organization, Patient
from app.security import Principal, get_current_principal


def test_chatbot_role_policy_allows_only_patients_and_doctors():
    assert integrations._chatbot_role(Principal("p", frozenset({"patient"}))) == "patient"
    assert integrations._chatbot_role(Principal("d", frozenset({"doctor", "clinician"}))) == "doctor"
    for role in ("admin", "receptionist", "super_admin"):
        with pytest.raises(HTTPException) as error:
            integrations._chatbot_role(Principal("staff", frozenset({role})))
        assert error.value.status_code == 403


def test_patient_can_create_and_send_to_smartagent(client, monkeypatch):
    stored_conversations = {}

    async def mongo_create(**kwargs):
        key = (kwargs["organization_id"], kwargs["owner_subject"], kwargs["conversation_id"])
        stored_conversations[key] = {"messages": []}
    async def mongo_append(**kwargs):
        key = (kwargs["organization_id"], kwargs["owner_subject"], kwargs["conversation_id"])
        if key not in stored_conversations:
            return False
        stored_conversations[key]["messages"].append(kwargs["message"])
        return True
    async def mongo_get(**kwargs):
        key = (kwargs["organization_id"], kwargs["owner_subject"], kwargs["conversation_id"])
        return stored_conversations.get(key)
    monkeypatch.setattr(integrations.chat_store, "create_conversation", mongo_create)
    monkeypatch.setattr(integrations.chat_store, "append_message", mongo_append)
    monkeypatch.setattr(integrations.chat_store, "get_conversation", mongo_get)

    async def create(visitor_id, role):
        assert visitor_id.startswith("sd-")
        assert role == "patient"
        return {"conversation_id": "remote-conversation-1", "visitor_token": "v" * 48, "status": "bot"}

    async def send(conversation_id, visitor_token, content):
        assert conversation_id == "remote-conversation-1"
        assert visitor_token == "v" * 48
        assert content == "Where can I find my appointment details?"
        return {"reply": "Open My appointments in your SmartDoctor workspace.", "status": "bot", "citations": []}

    monkeypatch.setattr(integrations, "create_conversation", create)
    monkeypatch.setattr(integrations, "send_message", send)

    created = client.post("/api/v1/integrations/chatbot/conversations")
    assert created.status_code == 201
    session = created.json()
    assert session["role"] == "patient"

    response = client.post(
        f"/api/v1/integrations/chatbot/conversations/{session['conversation_id']}/messages",
        json={"visitor_token": session["visitor_token"], "content": "Where can I find my appointment details?"},
    )
    assert response.status_code == 200
    assert "My appointments" in response.json()["reply"]

    history = client.get(f"/api/v1/integrations/chatbot/conversations/{session['conversation_id']}")
    assert history.status_code == 200
    messages = history.json()["messages"]
    assert [message["role"] for message in messages] == ["assistant", "user", "assistant"]
    assert messages[1]["content"] == "Where can I find my appointment details?"
    assert "My appointments" in messages[2]["content"]


def test_admin_cannot_create_chatbot_conversation(client):
    app.dependency_overrides[get_current_principal] = lambda: Principal("admin-user", frozenset({"admin"}))
    try:
        response = client.post("/api/v1/integrations/chatbot/conversations")
        assert response.status_code == 403
    finally:
        app.dependency_overrides[get_current_principal] = lambda: Principal("patient-owner", frozenset({"patient"}))


def test_notification_inbox_is_scoped_to_signed_in_user(client, db_session):
    organization_id = uuid4()
    db_session.add(Organization(id=organization_id, name="Test Clinic", status="active"))
    db_session.add(Patient(owner_sub="patient-owner", organization_id=organization_id, display_label="Test Patient"))
    db_session.add_all([
        AppNotification(
            recipient_sub="patient-owner", recipient_role="patient", organization_id=organization_id,
            event="appointment.updated", title="Appointment updated", message="Review your appointment.",
            idempotency_key="test-notification-one", email_status="simulated",
        ),
        AppNotification(
            recipient_sub="another-patient", recipient_role="patient", organization_id=organization_id,
            event="appointment.updated", title="Private appointment", message="Not yours.",
            idempotency_key="test-notification-two", email_status="simulated",
        ),
    ])
    db_session.commit()
    response = client.get("/api/v1/integrations/notifications")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["title"] == "Appointment updated"
