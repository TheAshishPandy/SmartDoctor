"""Role-scoped in-app and email notifications through Notification Platform."""
import logging
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AppNotification, AuthUser, Membership, Patient

logger = logging.getLogger(__name__)


def send_email_notification(
    recipient: str,
    subject: str,
    message: str,
    idempotency_key: str,
    metadata: dict | None = None,
) -> dict | None:
    settings = get_settings()
    base = settings.notification_platform_api_base_url.rstrip("/")
    tenant_id = settings.notification_platform_tenant_id
    api_key = settings.notification_platform_api_key
    if not all((base, tenant_id, api_key)):
        return None
    payload = {
        "channel": "email",
        "recipient": recipient,
        "payload": {
            "subject": subject,
            "message": message,
            "metadata": {"application": "SmartDoctor", **(metadata or {})},
        },
        "idempotency_key": idempotency_key,
    }
    try:
        response = httpx.post(
            f"{base}/notifications",
            json=payload,
            headers={"X-Tenant-Id": tenant_id, "X-Api-Key": api_key},
            timeout=12.0,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Notification Platform email request failed: %s", type(exc).__name__)
        raise


def _recipient_user(db: Session, user_sub: str, role: str, organization_id: UUID) -> AuthUser | None:
    try:
        user_id = UUID(user_sub)
    except (ValueError, TypeError):
        return None
    user = db.get(AuthUser, user_id)
    if user is None or not user.is_active or not user.is_verified or user.role != role:
        return None
    if role == "patient":
        patient = db.scalar(select(Patient.id).where(
            Patient.owner_sub == user_sub,
            Patient.organization_id == organization_id,
        ).limit(1))
        return user if patient else None
    membership_role = "clinician" if role == "doctor" else role
    membership = db.scalar(select(Membership.id).where(
        Membership.user_sub == user_sub,
        Membership.organization_id == organization_id,
        Membership.role == membership_role,
        Membership.status == "active",
    ).limit(1))
    return user if membership else None


def notify_user(
    db: Session,
    user_sub: str,
    role: str,
    organization_id: UUID,
    event: str,
    title: str,
    message: str,
    resource_id: str,
) -> None:
    if role not in {"patient", "doctor", "admin", "receptionist"}:
        return
    settings = get_settings()
    user = _recipient_user(db, user_sub, role, organization_id)
    if user is None:
        return
    idempotency_key = f"smartdoctor:{event}:{resource_id}:{user_sub}"[:200]
    existing = db.scalar(select(AppNotification.id).where(
        AppNotification.idempotency_key == idempotency_key
    ))
    if existing:
        return
    item = AppNotification(
        recipient_sub=user_sub,
        recipient_role=role,
        organization_id=organization_id,
        event=event,
        title=title[:180],
        message=message[:3000],
        idempotency_key=idempotency_key,
        email_status="pending",
    )
    db.add(item)
    db.commit()
    try:
        result = send_email_notification(
            user.email,
            title,
            message,
            idempotency_key,
            {"event": event, "recipient_role": role, "resource_id": resource_id},
        )
        if result:
            item.email_status = (
                "simulated"
                if settings.notification_platform_channel_mode.lower() == "simulated"
                else str(result.get("status", "accepted"))[:30]
            )
        else:
            item.email_status = "not_configured"
        if result and result.get("notification_id"):
            item.external_notification_id = str(result["notification_id"])[:80]
    except Exception:
        item.email_status = "failed"
    db.commit()


def notify_role_group(
    db: Session,
    organization_id: UUID,
    roles: set[str],
    event: str,
    title: str,
    message: str,
    resource_id: str,
) -> None:
    for role in roles:
        if role == "patient":
            recipients = db.scalars(select(Patient.owner_sub).where(
                Patient.organization_id == organization_id
            ).distinct()).all()
        else:
            membership_role = "clinician" if role == "doctor" else role
            recipients = db.scalars(select(Membership.user_sub).where(
                Membership.organization_id == organization_id,
                Membership.role == membership_role,
                Membership.status == "active",
            ).distinct()).all()
        for user_sub in recipients:
            notify_user(db, user_sub, role, organization_id, event, title, message, resource_id)


def notify_patient(
    db: Session,
    patient_id: UUID | None,
    event: str,
    title: str,
    message: str,
    resource_id: str,
) -> None:
    if patient_id is None:
        return
    patient = db.get(Patient, patient_id)
    if patient is None or patient.organization_id is None:
        return
    notify_user(
        db, patient.owner_sub, "patient", patient.organization_id,
        event, title, message, resource_id,
    )


def dispatch_workspace_entry_notifications(
    db: Session,
    row,
    actor_role: str,
    *,
    created: bool,
) -> None:
    """Deliver only the role-relevant event notices; never include clinical record content."""
    if row.organization_id is None:
        return
    event_id = str(row.id)
    kind = row.resource_type
    if kind == "appointment_request" and created and actor_role == "patient":
        notify_role_group(
            db, row.organization_id, {"receptionist"},
            "appointment.requested", "New appointment request",
            "A patient has submitted an appointment request. Sign in to SmartDoctor to review it.",
            event_id,
        )
    elif kind == "appointment":
        notify_patient(
            db, row.patient_id, "appointment.updated",
            "Appointment updated",
            "Your appointment details have changed. Sign in to SmartDoctor to review the latest information.",
            event_id,
        )
        doctor_sub = str((row.data or {}).get("doctor_user_id") or (row.data or {}).get("doctor_id") or "")
        if doctor_sub:
            notify_user(
                db, doctor_sub, "doctor", row.organization_id,
                "appointment.assigned", "Appointment assigned",
                "An appointment in your clinic schedule has been created or updated.",
                event_id,
            )
    elif kind in {"clinical_note", "lab_result", "prescription", "care_plan", "follow_up"} and created and actor_role == "doctor":
        notify_patient(
            db, row.patient_id, f"{kind}.added",
            "Your care record was updated",
            "A new item has been added to your care record. Sign in to SmartDoctor to review it with your care team.",
            event_id,
        )
    elif kind == "clinic_notice" and created and actor_role == "admin":
        data = row.data or {}
        title = str(data.get("title") or "Clinic notice")
        message = str(data.get("message") or "A new clinic notice is available in SmartDoctor.")
        notify_role_group(
            db, row.organization_id, {"patient", "doctor", "admin", "receptionist"},
            "clinic.notice", title, message, event_id,
        )
    elif kind == "patient_intake" and created and actor_role == "receptionist":
        notify_role_group(
            db, row.organization_id, {"admin"},
            "patient.intake.created", "New patient intake",
            "A new patient intake is ready for clinic administration review.",
            event_id,
        )
