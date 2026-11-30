"""Authenticated connectors for SmartAgent and the role-scoped notification inbox."""
import hashlib
import hmac
import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.integrations.smartagent import SmartAgentUnavailable, create_conversation, send_message
from app.models import AppNotification, ChatbotConversation, Membership, Patient
from app.api.workspace import chat_store
from app.api.management import dashboard_data
from app.security import Principal, get_current_principal

router = APIRouter(prefix="/api/v1/integrations", tags=["application integrations"])


class ChatbotMessageInput(BaseModel):
    visitor_token: str = Field(min_length=20, max_length=200)
    content: str = Field(min_length=1, max_length=8000)


def _chatbot_role(principal: Principal) -> str:
    roles = set(principal.roles)
    if roles.intersection({"admin", "super_admin", "receptionist"}):
        raise HTTPException(status_code=403, detail="The SmartDoctor chatbot is available only to patients and doctors.")
    if "patient" in roles and not roles.intersection({"doctor", "clinician"}):
        return "patient"
    if roles.intersection({"doctor", "clinician"}) and "patient" not in roles:
        return "doctor"
    raise HTTPException(status_code=403, detail="The SmartDoctor chatbot is available only to patients and doctors.")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _organization_id(principal: Principal) -> UUID | None:
    try:
        return UUID(principal.organization_id) if principal.organization_id else None
    except ValueError:
        return None



def _mongo_organization(principal: Principal) -> str:
    organization_id = _organization_id(principal)
    return str(organization_id) if organization_id else f"personal:{principal.subject}"



def _authorized_workspace_context(principal: Principal, db: Session, question: str) -> str:
    keywords = ("appointment", "schedule", "patient", "record", "lab", "prescription",
        "medication", "clinical", "note", "follow-up", "follow up", "care plan", "my data")
    if not any(word in question.casefold() for word in keywords):
        return ""
    try:
        snapshot = dashboard_data(principal=principal, db=db)
    except HTTPException:
        return ""
    patients = snapshot.get("patients", [])[:30]
    appointments = snapshot.get("appointments", [])[:15]
    records = snapshot.get("records", [])[:15]
    documents = snapshot.get("documents", [])[:10]
    if not (patients or appointments or records or documents):
        return ""
    patient_names = {item["id"]: item["display_label"] for item in patients}
    compact_entries = []
    for item in appointments + records:
        compact_entries.append({
            "type": item.get("resource_type"),
            "patient": patient_names.get(item.get("patient_id"), "Clinic-wide"),
            "status": item.get("status"),
            "created_at": item.get("created_at"),
            "data": json.dumps(item.get("data") or {}, ensure_ascii=False, default=str)[:1200],
        })
    context = {
        "signed_in_role": snapshot.get("role"),
        "authorized_patients": [{"id": p["id"], "name": p["display_label"]} for p in patients],
        "appointments_and_requests": compact_entries[:15],
        "documents": [{
            "patient": patient_names.get(d.get("patient_id"), "Authorized patient"),
            "filename": d.get("filename"), "status": d.get("status"),
        } for d in documents],
    }
    return (
        "LIVE SMARTDOCTOR WORKSPACE DATA (retrieved for this authenticated user; "
        "patient visibility already passed the application's relationship and consent checks).\n"
        "Use this data only when relevant to the user's question. Do not infer a diagnosis, "
        "prescribe treatment, or make clinical decisions. Do not claim to change records; "
        "this chat currently has read-only record access.\n"
        + json.dumps(context, ensure_ascii=False, default=str)
    )


@router.get("/chatbot/status")
def chatbot_status(principal: Principal = Depends(get_current_principal)) -> dict:
    role = _chatbot_role(principal)
    settings = get_settings()
    return {
        "enabled": bool(settings.smartagent_api_base_url and settings.smartagent_tenant_slug),
        "provider": "SmartAgent",
        "role": role,
        "tenant": settings.smartagent_tenant_slug,
    }


@router.post("/chatbot/conversations", status_code=201)
async def create_chatbot_conversation(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    role = _chatbot_role(principal)
    settings = get_settings()
    visitor_id = "sd-" + hashlib.sha256(f"{principal.subject}:{role}".encode()).hexdigest()[:56]
    try:
        remote = await create_conversation(visitor_id, role)
    except SmartAgentUnavailable as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    row = ChatbotConversation(
        remote_conversation_id=str(remote["conversation_id"]),
        remote_tenant_slug=settings.smartagent_tenant_slug,
        owner_sub=principal.subject,
        role=role,
        organization_id=_organization_id(principal),
        visitor_token_hash=_token_hash(str(remote["visitor_token"])),
    )
    db.add(row)
    db.commit()
    mongo_org = _mongo_organization(principal)
    welcome = (
        "Hello! I’m SmartAgent. I can help with approved clinic information and support knowledge. "
        "Do not enter information you are not authorized to share."
        if role == "doctor" else
        "Hello! I’m SmartAgent. I can help with general clinic information and support knowledge. "
        "For personal medical decisions, contact your care team."
    )
    try:
        await chat_store.create_conversation(
            organization_id=mongo_org, owner_subject=principal.subject,
            conversation_id=row.remote_conversation_id,
        )
        await chat_store.append_message(
            organization_id=mongo_org, owner_subject=principal.subject,
            conversation_id=row.remote_conversation_id,
            message={"role": "assistant", "content": welcome, "created_at": datetime.now(timezone.utc)},
        )
    except Exception as exc:
        db.delete(row)
        db.commit()
        raise HTTPException(status_code=503, detail="Conversation history storage is unavailable. Please try again.") from exc
    return {
        "conversation_id": row.remote_conversation_id,
        "visitor_token": remote["visitor_token"],
        "status": remote.get("status", "bot"),
        "role": role,
        "welcome": welcome,
    }


@router.get("/chatbot/conversations/{conversation_id}")
async def get_chatbot_conversation(
    conversation_id: str,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    role = _chatbot_role(principal)
    row = db.scalar(select(ChatbotConversation).where(
        ChatbotConversation.remote_conversation_id == conversation_id,
        ChatbotConversation.owner_sub == principal.subject,
        ChatbotConversation.role == role,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    conversation = await chat_store.get_conversation(
        organization_id=_mongo_organization(principal),
        owner_subject=principal.subject,
        conversation_id=conversation_id,
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation history not found.")
    return {
        "conversation_id": conversation_id,
        "messages": conversation.get("messages", []),
        "created_at": conversation.get("created_at"),
        "updated_at": conversation.get("updated_at"),
    }


@router.post("/chatbot/conversations/{conversation_id}/messages")
async def send_chatbot_message(
    conversation_id: str,
    payload: ChatbotMessageInput,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    role = _chatbot_role(principal)
    row = db.scalar(select(ChatbotConversation).where(
        ChatbotConversation.remote_conversation_id == conversation_id,
        ChatbotConversation.owner_sub == principal.subject,
        ChatbotConversation.role == role,
    ))
    if row is None or not hmac.compare_digest(row.visitor_token_hash, _token_hash(payload.visitor_token)):
        raise HTTPException(status_code=404, detail="Chatbot conversation not found.")
    mongo_org = _mongo_organization(principal)
    timestamp = datetime.now(timezone.utc)
    stored = await chat_store.append_message(
        organization_id=mongo_org, owner_subject=principal.subject,
        conversation_id=conversation_id,
        message={"role": "user", "content": payload.content.strip(), "created_at": timestamp},
    )
    if not stored:
        raise HTTPException(status_code=503, detail="Conversation history could not be saved.")
    workspace_context = _authorized_workspace_context(principal, db, payload.content.strip())
    agent_content = payload.content.strip() + ("\n\n" + workspace_context if workspace_context else "")
    try:
        result = await send_message(conversation_id, payload.visitor_token, agent_content)
    except SmartAgentUnavailable as exc:
        await chat_store.append_message(
            organization_id=mongo_org, owner_subject=principal.subject,
            conversation_id=conversation_id,
            message={"role": "system", "content": str(exc), "created_at": datetime.now(timezone.utc)},
        )
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    citations = result.get("citations", [])
    stored = await chat_store.append_message(
        organization_id=mongo_org, owner_subject=principal.subject,
        conversation_id=conversation_id,
        message={"role": "assistant", "content": result["reply"], "status": result.get("status", "bot"),
            "citations": citations, "created_at": datetime.now(timezone.utc)},
    )
    if not stored:
        raise HTTPException(status_code=503, detail="The reply was generated but could not be saved to conversation history.")
    row.last_message_at = datetime.now(timezone.utc)
    db.commit()
    return {
        "reply": result["reply"],
        "status": result.get("status", "bot"),
        "citations": citations,
    }


def _notification_organizations(db: Session, principal: Principal) -> set[UUID]:
    """Resolve notification visibility from the user's active patient/staff relationships."""
    organization_ids: set[UUID] = set()
    if "patient" in principal.roles:
        organization_ids.update(db.scalars(select(Patient.organization_id).where(
            Patient.owner_sub == principal.subject,
            Patient.organization_id.is_not(None),
        )).all())
    membership_roles = set()
    if "doctor" in principal.roles or "clinician" in principal.roles:
        membership_roles.add("clinician")
    for role in ("admin", "receptionist"):
        if role in principal.roles:
            membership_roles.add(role)
    if membership_roles:
        organization_ids.update(db.scalars(select(Membership.organization_id).where(
            Membership.user_sub == principal.subject,
            Membership.role.in_(membership_roles),
            Membership.status == "active",
        )).all())
    if principal.organization_id:
        try:
            claimed_organization = UUID(principal.organization_id)
        except ValueError:
            return set()
        organization_ids.intersection_update({claimed_organization})
    return organization_ids


@router.get("/notifications")
def list_my_notifications(
    limit: int = 50,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    limit = max(1, min(limit, 100))
    organization_ids = _notification_organizations(db, principal)
    if not organization_ids:
        return {"items": [], "unread_count": 0}
    rows = db.scalars(select(AppNotification).where(
        AppNotification.recipient_sub == principal.subject,
        AppNotification.recipient_role.in_(list(principal.roles)),
        AppNotification.organization_id.in_(organization_ids),
    ).order_by(AppNotification.created_at.desc()).limit(limit)).all()
    return {
        "items": [{
            "id": str(row.id),
            "event": row.event,
            "title": row.title,
            "message": row.message,
            "email_status": row.email_status,
            "read": row.read_at is not None,
            "created_at": row.created_at.isoformat(),
        } for row in rows],
        "unread_count": sum(1 for row in rows if row.read_at is None),
    }


@router.patch("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    organization_ids = _notification_organizations(db, principal)
    if not organization_ids:
        raise HTTPException(status_code=404, detail="Notification not found.")
    row = db.scalar(select(AppNotification).where(
        AppNotification.id == notification_id,
        AppNotification.recipient_sub == principal.subject,
        AppNotification.recipient_role.in_(list(principal.roles)),
        AppNotification.organization_id.in_(organization_ids),
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found.")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.commit()
    return {"id": str(row.id), "read": True}
