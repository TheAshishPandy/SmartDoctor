"""Role-aware navigation and workspace record CRUD endpoints."""
from datetime import datetime, timezone
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.authorization import authorize_patient_read
from app.db import get_db
from app.models import AuthUser, AuditEvent, CareRelationship, ConsentGrant, Membership, Organization, Patient, PatientDocument, WorkspaceEntry, WorkspaceMenuItem
from app.security import Principal, get_current_principal, DEMO_ORGANIZATION_ID
from app.integrations.notifications import dispatch_workspace_entry_notifications

router = APIRouter(prefix="/api/v1/workspace", tags=["workspace-management"])
VALID_ROLES = {"patient", "doctor", "admin", "receptionist"}
ROLE_TYPES = {
    "patient": {"appointment_request", "profile_note"},
    "doctor": {"clinical_note", "encounter", "diagnosis", "vital", "allergy", "condition",
        "prescription", "medication", "lab_order", "lab_result", "care_plan", "follow_up"},
    "receptionist": {"appointment", "patient_intake", "check_in"},
    "admin": {"appointment", "patient_intake", "check_in", "department", "clinic_notice"},
}
ROLE_READ_TYPES = {
    "patient": {"appointment_request", "profile_note", "appointment", "clinical_note", "encounter",
        "diagnosis", "vital", "allergy", "condition", "prescription", "medication", "lab_order",
        "lab_result", "care_plan", "follow_up"},
    "doctor": ROLE_TYPES["doctor"] | {"appointment", "patient_intake", "check_in", "department"},
    "receptionist": {"appointment", "appointment_request", "patient_intake", "check_in", "department"},
    "admin": ROLE_TYPES["admin"] | {"appointment_request", "clinical_note", "encounter", "diagnosis", "vital", "allergy",
        "condition", "prescription", "medication", "lab_order", "lab_result", "care_plan", "follow_up"},
}
ARCHIVABLE_TYPES = {"appointment", "appointment_request", "patient_intake", "check_in", "department", "clinic_notice", "lab_order"}


def _role(principal: Principal) -> str:
    for role in ("admin", "receptionist", "doctor", "patient"):
        if role in principal.roles or (role == "doctor" and "clinician" in principal.roles):
            return role
    raise HTTPException(status_code=403, detail="A supported workspace role is required")


def _audit(db: Session, principal: Principal, action: str, kind: str, resource_id: str) -> None:
    db.add(AuditEvent(actor_sub=principal.subject, actor_role=",".join(sorted(principal.roles)),
        action=action, resource_type=kind, resource_id=resource_id, outcome="allowed"))


def _staff_org(db: Session, principal: Principal, role: str) -> UUID:
    if principal.is_demo:
        return UUID(principal.organization_id or DEMO_ORGANIZATION_ID)
    membership_role = "clinician" if role == "doctor" else role
    membership = db.scalar(select(Membership).where(
        Membership.user_sub == principal.subject,
        Membership.role == membership_role,
        Membership.status == "active",
    ).order_by(Membership.created_at))
    if membership is None:
        raise HTTPException(status_code=403, detail="An active clinic membership is required")
    if principal.organization_id and str(membership.organization_id) != principal.organization_id:
        raise HTTPException(status_code=403, detail="Active clinic membership is required")
    return membership.organization_id


def _entry_json(row: WorkspaceEntry) -> dict:
    return {"id": str(row.id), "resource_type": row.resource_type,
        "patient_id": str(row.patient_id) if row.patient_id else None,
        "data": row.data, "status": row.status, "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat()}


class MenuCreate(BaseModel):
    key: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    label: str = Field(min_length=1, max_length=100)
    path: str = Field(min_length=1, max_length=180)
    icon: str = Field(default="layout-dashboard", max_length=60)
    parent_id: UUID | None = None
    roles: list[str] = Field(min_length=1)
    sort_order: int = Field(default=0, ge=0, le=10000)


class MenuUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=100)
    path: str | None = Field(default=None, min_length=1, max_length=180)
    icon: str | None = Field(default=None, max_length=60)
    parent_id: UUID | None = None
    roles: list[str] | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    is_active: bool | None = None


class EntryCreate(BaseModel):
    resource_type: str = Field(min_length=2, max_length=50, pattern=r"^[a-z][a-z0-9_]*$")
    patient_id: UUID | None = None
    data: dict = Field(default_factory=dict)
    status: str = Field(default="active", min_length=1, max_length=40)


class EntryUpdate(BaseModel):
    data: dict | None = None
    status: str | None = Field(default=None, min_length=1, max_length=40)


@router.get("/menus")
def list_menus(principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db)) -> list[dict]:
    role = _role(principal)
    rows = db.scalars(select(WorkspaceMenuItem).where(WorkspaceMenuItem.is_active.is_(True))
        .order_by(WorkspaceMenuItem.sort_order, WorkspaceMenuItem.label)).all()
    return [{"id": str(row.id), "key": row.key, "label": row.label, "path": row.path,
        "icon": row.icon, "parent_id": str(row.parent_id) if row.parent_id else None,
        "roles": row.roles, "sort_order": row.sort_order}
        for row in rows if role in row.roles or "admin" in principal.roles]


@router.post("/menus", status_code=201)
def create_menu(payload: MenuCreate, principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db)) -> dict:
    if "admin" not in principal.roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    if not payload.path.startswith("/") or payload.path.startswith("//"):
        raise HTTPException(status_code=422, detail="Menu path must be an internal application path")
    if any(role not in VALID_ROLES for role in payload.roles):
        raise HTTPException(status_code=422, detail="Menu contains an unsupported role")
    if db.scalar(select(WorkspaceMenuItem).where(WorkspaceMenuItem.key == payload.key)):
        raise HTTPException(status_code=409, detail="Menu key already exists")
    if payload.parent_id and db.get(WorkspaceMenuItem, payload.parent_id) is None:
        raise HTTPException(status_code=404, detail="Parent menu not found")
    row = WorkspaceMenuItem(**payload.model_dump())
    db.add(row)
    db.flush()
    _audit(db, principal, "menu.create", "workspace_menu", str(row.id))
    db.commit()
    return {"id": str(row.id), "key": row.key, "label": row.label}


@router.patch("/menus/{menu_id}")
def update_menu(menu_id: UUID, payload: MenuUpdate,
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict:
    if "admin" not in principal.roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    row = db.get(WorkspaceMenuItem, menu_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Menu item not found")
    changes = payload.model_dump(exclude_unset=True)
    if "path" in changes and (not changes["path"].startswith("/") or changes["path"].startswith("//")):
        raise HTTPException(status_code=422, detail="Menu path must be an internal application path")
    if "roles" in changes and (not changes["roles"] or any(role not in VALID_ROLES for role in changes["roles"])):
        raise HTTPException(status_code=422, detail="Menu contains an unsupported role")
    if changes.get("parent_id") == menu_id:
        raise HTTPException(status_code=422, detail="A menu cannot be its own parent")
    if changes.get("parent_id") and db.get(WorkspaceMenuItem, changes["parent_id"]) is None:
        raise HTTPException(status_code=404, detail="Parent menu not found")
    for key, value in changes.items():
        setattr(row, key, value)
    row.updated_at = datetime.now(timezone.utc)
    _audit(db, principal, "menu.update", "workspace_menu", str(row.id))
    db.commit()
    return {"id": str(row.id), "key": row.key, "label": row.label, "is_active": row.is_active}


@router.delete("/menus/{menu_id}", status_code=204)
def delete_menu(menu_id: UUID, principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db)) -> None:
    if "admin" not in principal.roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    row = db.get(WorkspaceMenuItem, menu_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Menu item not found")
    row.is_active = False
    for child in db.scalars(select(WorkspaceMenuItem).where(WorkspaceMenuItem.parent_id == menu_id)).all():
        child.is_active = False
    _audit(db, principal, "menu.archive", "workspace_menu", str(row.id))
    db.commit()


def _authorize_entry_scope(db: Session, principal: Principal, role: str,
    resource_type: str, patient_id: UUID | None, organization_id: UUID | None = None,
    write: bool = True) -> tuple[UUID | None, str | None]:
    allowed_types = ROLE_TYPES[role] if write else ROLE_READ_TYPES[role]
    if resource_type not in allowed_types:
        raise HTTPException(status_code=403, detail="This role cannot manage this workspace resource")
    if role == "patient":
        patient = db.scalar(select(Patient).where(Patient.owner_sub == principal.subject))
        if patient is None:
            raise HTTPException(status_code=409, detail="Create your patient workspace before adding records")
        if patient_id and patient_id != patient.id:
            raise HTTPException(status_code=404, detail="Patient not found")
        return patient.id, principal.subject
    if role in {"admin", "receptionist"}:
        org_id = _staff_org(db, principal, role)
        if patient_id is None:
            if resource_type in {"patient_intake", "department", "clinic_notice"}:
                return None, None
            raise HTTPException(status_code=422, detail="A patient must be selected for this resource")
        patient = db.get(Patient, patient_id)
        if patient is None or patient.organization_id != org_id:
            raise HTTPException(status_code=404, detail="Patient not found")
        return patient.id, None
    if patient_id is None:
        raise HTTPException(status_code=422, detail="A patient must be selected for this resource")
    patient = authorize_patient_read(db, principal, patient_id)
    return patient.id, None


@router.get("/entries")
def list_entries(resource_type: str = Query(min_length=2, max_length=50),
    patient_id: UUID | None = None, include_archived: bool = False,
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> list[dict]:
    role = _role(principal)
    if role == "patient":
        patient, owner = _authorize_entry_scope(db, principal, role, resource_type, patient_id, write=False)
        query = select(WorkspaceEntry).where(WorkspaceEntry.patient_id == patient,
            WorkspaceEntry.resource_type == resource_type)
    elif role == "doctor":
        patient, _ = _authorize_entry_scope(db, principal, role, resource_type, patient_id, write=False)
        query = select(WorkspaceEntry).where(WorkspaceEntry.patient_id == patient,
            WorkspaceEntry.resource_type == resource_type)
    else:
        org_id = _staff_org(db, principal, role)
        if resource_type not in ROLE_READ_TYPES[role]:
            raise HTTPException(status_code=403, detail="This role cannot view this workspace resource")
        query = select(WorkspaceEntry).where(WorkspaceEntry.organization_id == org_id,
            WorkspaceEntry.resource_type == resource_type)
        if patient_id:
            query = query.where(WorkspaceEntry.patient_id == patient_id)
    if not include_archived:
        query = query.where(WorkspaceEntry.is_archived.is_(False))
    rows = db.scalars(query.order_by(WorkspaceEntry.created_at.desc())).all()
    return [_entry_json(row) for row in rows]


REQUIRED_FIELDS = {
    "appointment_request": {"preferred_date", "reason"},
    "profile_note": {"full_name"},
    "patient_intake": {"full_name"},
    "appointment": {"scheduled_at"},
    "check_in": {"arrival_time"},
    "clinical_note": {"title", "body"},
    "encounter": {"encounter_date", "chief_complaint", "assessment"},
    "diagnosis": {"code", "description"},
    "vital": {"measured_at"},
    "allergy": {"substance", "reaction"},
    "condition": {"name", "status"},
    "prescription": {"medication_name", "instructions", "prescribed_at"},
    "medication": {"medication_name", "status"},
    "lab_order": {"test_name", "ordered_at"},
    "lab_result": {"test_name", "result", "resulted_at"},
    "care_plan": {"title", "goals"},
    "follow_up": {"title", "due_date"},
    "department": {"name"},
    "clinic_notice": {"title", "message"},
}


def _validate_entry(resource_type: str, data: dict) -> None:
    required = REQUIRED_FIELDS.get(resource_type)
    if required is None:
        raise HTTPException(status_code=422, detail="Unsupported workspace resource type")
    missing = sorted(key for key in required if not str(data.get(key, "")).strip())
    if missing:
        raise HTTPException(status_code=422, detail="Required fields missing: " + ", ".join(missing))
    if len(str(data).encode("utf-8")) > 65536:
        raise HTTPException(status_code=413, detail="Record data exceeds the 64 KB limit")
    if resource_type in {"appointment", "appointment_request"}:
        if data.get("status") not in (None, "requested", "scheduled", "confirmed", "checked_in", "in_progress", "completed", "cancelled", "no_show"):
            raise HTTPException(status_code=422, detail="Unsupported appointment status")


@router.post("/entries", status_code=201)
def create_entry(payload: EntryCreate, principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db)) -> dict:
    role = _role(principal)
    patient_id, owner_sub = _authorize_entry_scope(db, principal, role,
        payload.resource_type, payload.patient_id)
    _validate_entry(payload.resource_type, payload.data)
    org_id = None
    if role == "patient":
        patient = db.get(Patient, patient_id)
        org_id = patient.organization_id
    elif role == "doctor":
        org_id = db.get(Patient, patient_id).organization_id
    else:
        org_id = _staff_org(db, principal, role)
    row = WorkspaceEntry(resource_type=payload.resource_type, organization_id=org_id,
        patient_id=patient_id, owner_sub=owner_sub, data=payload.data, status=payload.status,
        created_by=principal.subject, updated_by=principal.subject)
    db.add(row)
    db.flush()
    _audit(db, principal, f"{payload.resource_type}.create", payload.resource_type, str(row.id))
    db.commit()
    db.refresh(row)
    try:
        dispatch_workspace_entry_notifications(db, row, role, created=True)
    except Exception:
        db.rollback()
    return _entry_json(row)


@router.patch("/entries/{entry_id}")
def update_entry(entry_id: UUID, payload: EntryUpdate,
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict:
    role = _role(principal)
    row = db.get(WorkspaceEntry, entry_id)
    if row is None or row.is_archived:
        raise HTTPException(status_code=404, detail="Workspace record not found")
    patient_id, owner_sub = _authorize_entry_scope(db, principal, role, row.resource_type, row.patient_id)
    if role == "patient" and row.owner_sub != owner_sub:
        raise HTTPException(status_code=404, detail="Workspace record not found")
    if role in {"admin", "receptionist"} and row.organization_id != _staff_org(db, principal, role):
        raise HTTPException(status_code=404, detail="Workspace record not found")
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("data") is not None:
        merged = {**row.data, **changes["data"]}
        _validate_entry(row.resource_type, merged)
        changes["data"] = merged
    for key, value in changes.items():
        setattr(row, key, value)
    row.updated_by = principal.subject
    row.updated_at = datetime.now(timezone.utc)
    _audit(db, principal, f"{row.resource_type}.update", row.resource_type, str(row.id))
    db.commit()
    db.refresh(row)
    try:
        dispatch_workspace_entry_notifications(db, row, role, created=False)
    except Exception:
        db.rollback()
    return _entry_json(row)


@router.delete("/entries/{entry_id}", status_code=204)
def archive_entry(entry_id: UUID, principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db)) -> None:
    role = _role(principal)
    row = db.get(WorkspaceEntry, entry_id)
    if row is None or row.is_archived:
        raise HTTPException(status_code=404, detail="Workspace record not found")
    if row.resource_type not in ARCHIVABLE_TYPES:
        raise HTTPException(status_code=409, detail="Clinical and legal records cannot be deleted; use an amendment workflow")
    _authorize_entry_scope(db, principal, role, row.resource_type, row.patient_id)
    if role == "patient" and row.owner_sub != principal.subject:
        raise HTTPException(status_code=404, detail="Workspace record not found")
    if role in {"admin", "receptionist"} and row.organization_id != _staff_org(db, principal, role):
        raise HTTPException(status_code=404, detail="Workspace record not found")
    row.is_archived = True
    row.status = "archived"
    row.updated_by = principal.subject
    _audit(db, principal, f"{row.resource_type}.archive", row.resource_type, str(row.id))
    db.commit()



@router.get("/dashboard")
def dashboard_data(principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db)) -> dict:
    """Return live, role-scoped workspace data; never substitute synthetic records."""
    role = _role(principal)
    organization_id = None
    if role == "patient":
        patient_rows = db.scalars(select(Patient).where(
            Patient.owner_sub == principal.subject).order_by(Patient.created_at.desc()).limit(20)).all()
    elif role == "doctor":
        organization_id = _staff_org(db, principal, role)
        now = datetime.now(timezone.utc)
        patient_rows = db.scalars(select(Patient).join(CareRelationship,
            CareRelationship.patient_id == Patient.id).join(ConsentGrant,
            ConsentGrant.patient_id == Patient.id).where(
            Patient.organization_id == organization_id,
            CareRelationship.clinician_sub == principal.subject,
            CareRelationship.organization_id == organization_id,
            CareRelationship.status == "active",
            CareRelationship.starts_at <= now,
            (CareRelationship.ends_at.is_(None) | (CareRelationship.ends_at > now)),
            ConsentGrant.grantee_sub == principal.subject,
            ConsentGrant.scope == "patient.read",
            ConsentGrant.status == "active",
            ConsentGrant.revoked_at.is_(None),
            (ConsentGrant.expires_at.is_(None) | (ConsentGrant.expires_at > now)),
        ).distinct().order_by(Patient.created_at.desc()).limit(200)).all()
    else:
        organization_id = _staff_org(db, principal, role)
        patient_rows = db.scalars(select(Patient).where(
            Patient.organization_id == organization_id).order_by(Patient.created_at.desc()).limit(500)).all()

    patient_ids = [row.id for row in patient_rows]
    patients_payload = []
    patient_labels = {}
    for patient in patient_rows:
        try:
            account = db.get(AuthUser, UUID(patient.owner_sub))
        except (ValueError, TypeError):
            account = None
        label = patient.display_label or (account.display_name if account else "Patient")
        patient_labels[str(patient.id)] = label
        patients_payload.append({
            "id": str(patient.id), "display_label": label,
            "email": account.email if account else None,
            "created_at": patient.created_at.isoformat(),
        })

    allowed_types = ROLE_READ_TYPES[role]
    query = select(WorkspaceEntry).where(
        WorkspaceEntry.is_archived.is_(False),
        WorkspaceEntry.resource_type.in_(sorted(allowed_types)),
    )
    if role == "patient" or role == "doctor":
        query = query.where(WorkspaceEntry.patient_id.in_(patient_ids)) if patient_ids else query.where(WorkspaceEntry.id.is_(None))
    else:
        query = query.where(WorkspaceEntry.organization_id == organization_id)
    entries = db.scalars(query.order_by(WorkspaceEntry.created_at.desc()).limit(500)).all()
    entries_payload = [_entry_json(row) for row in entries]
    appointments = [item for item in entries_payload if item["resource_type"] in {"appointment", "appointment_request"}]
    clinical_types = {"clinical_note", "encounter", "diagnosis", "vital", "allergy", "condition",
        "prescription", "medication", "lab_order", "lab_result", "care_plan", "follow_up", "profile_note"}
    records = [item for item in entries_payload if item["resource_type"] in clinical_types]
    front_desk = [item for item in entries_payload if item["resource_type"] in {"patient_intake", "check_in", "department", "clinic_notice"}]

    documents = []
    # Clinical document metadata is visible only to the patient and consent-authorized doctor.
    if patient_ids and role in {"patient", "doctor"}:
        documents = db.scalars(select(PatientDocument).where(
            PatientDocument.patient_id.in_(patient_ids),
            PatientDocument.organization_id.is_not(None),
        ).order_by(PatientDocument.created_at.desc()).limit(300)).all()
    document_payload = [{
        "id": str(row.id), "patient_id": str(row.patient_id),
        "filename": row.filename, "status": row.status,
        "chunk_count": row.chunk_count, "created_at": row.created_at.isoformat(),
        "error": row.error_message,
    } for row in documents]

    team_payload = []
    if role == "admin" and organization_id:
        members = db.scalars(select(Membership).where(
            Membership.organization_id == organization_id).order_by(Membership.created_at.desc()).limit(200)).all()
        for member in members:
            try:
                account = db.get(AuthUser, UUID(member.user_sub))
            except (ValueError, TypeError):
                account = None
            team_payload.append({
                "id": str(member.id), "user_id": member.user_sub,
                "display_name": account.display_name if account else member.user_sub,
                "email": account.email if account else None,
                "role": "doctor" if member.role == "clinician" else member.role,
                "status": member.status,
                "specialties": member.specialties or [],
                "availability": member.availability or {},
            })
    elif role == "receptionist" and organization_id:
        # Front desk can select an active clinician for scheduling, but cannot browse staff accounts.
        members = db.scalars(select(Membership).where(
            Membership.organization_id == organization_id,
            Membership.role == "clinician", Membership.status == "active"
        ).order_by(Membership.created_at.desc()).limit(100)).all()
        for member in members:
            try:
                account = db.get(AuthUser, UUID(member.user_sub))
            except (ValueError, TypeError):
                account = None
            team_payload.append({
                "id": str(member.id), "user_id": member.user_sub,
                "display_name": account.display_name if account else "Clinic clinician",
                "role": "doctor", "status": member.status,
            })

    resource_ids = [str(row.id) for row in entries[:200]]
    audit_payload = []
    if resource_ids and role == "admin":
        audit_rows = db.scalars(select(AuditEvent).where(
            AuditEvent.resource_id.in_(resource_ids)).order_by(AuditEvent.created_at.desc()).limit(100)).all()
        audit_payload = [{
            "id": str(row.id), "action": row.action, "actor": row.actor_sub,
            "resource_type": row.resource_type, "resource_id": row.resource_id,
            "time": row.created_at.isoformat(), "status": row.outcome,
        } for row in audit_rows]

    now = datetime.now(timezone.utc)
    upcoming = 0
    pending = 0
    for item in appointments:
        data = item.get("data") or {}
        when = data.get("scheduled_at") or data.get("preferred_date")
        if when:
            try:
                parsed = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                if parsed >= now:
                    upcoming += 1
            except ValueError:
                pass
        if item.get("status") in {"requested", "pending"}:
            pending += 1
    active_medications = sum(1 for item in records if item["resource_type"] in {"medication", "prescription"}
        and str((item.get("data") or {}).get("status", item.get("status", "active"))).lower()
        not in {"stopped", "discontinued", "cancelled", "archived"})
    summary = {
        "patients": len(patient_rows),
        "appointments": len(appointments),
        "upcoming_appointments": upcoming,
        "pending_appointments": pending,
        "records": len(records) + len(document_payload),
        "active_medications": active_medications,
        "team_members": len(team_payload),
        "pending_reviews": sum(1 for item in records if item["resource_type"] in {"clinical_note", "lab_result"}
            and item.get("status") in {"pending", "review"}),
    }
    return {
        "role": role,
        "organization_id": str(organization_id) if organization_id else None,
        "summary": summary,
        "patients": patients_payload,
        "appointments": appointments,
        "records": records,
        "documents": document_payload,
        "front_desk": front_desk,
        "team": team_payload,
        "audit": audit_payload,
        "generated_at": now.isoformat(),
    }


class OrganizationBootstrap(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class MembershipCreate(BaseModel):
    user_id: UUID | None = None
    user_email: EmailStr | None = None
    role: str = Field(pattern=r"^(admin|doctor|receptionist)$")
    specialties: list[str] = Field(default_factory=list, max_length=20)
    availability: dict = Field(default_factory=dict)


class MembershipUpdate(BaseModel):
    role: str | None = Field(default=None, pattern=r"^(admin|doctor|receptionist)$")
    status: str | None = Field(default=None, pattern=r"^(active|suspended|revoked)$")
    specialties: list[str] | None = Field(default=None, max_length=20)
    availability: dict | None = None


@router.post("/organization/bootstrap", status_code=201)
def bootstrap_organization(payload: OrganizationBootstrap,
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict:
    if "admin" not in principal.roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    existing = db.scalar(select(Membership).where(
        Membership.user_sub == principal.subject, Membership.role == "admin",
        Membership.status == "active"))
    if existing:
        organization = db.get(Organization, existing.organization_id)
        return {"organization_id": str(existing.organization_id),
            "organization_name": organization.name if organization else payload.name}
    organization = Organization(name=payload.name.strip(), status="active")
    db.add(organization)
    db.flush()
    db.add(Membership(user_sub=principal.subject, organization_id=organization.id,
        role="admin", status="active"))
    _audit(db, principal, "organization.bootstrap", "organization", str(organization.id))
    db.commit()
    return {"organization_id": str(organization.id), "organization_name": organization.name}


@router.get("/memberships")
def list_memberships(principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db)) -> list[dict]:
    if "admin" not in principal.roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    org_id = _staff_org(db, principal, "admin")
    rows = db.scalars(select(Membership).where(
        Membership.organization_id == org_id).order_by(Membership.created_at.desc())).all()
    result = []
    for row in rows:
        try:
            user = db.get(AuthUser, UUID(row.user_sub))
        except ValueError:
            user = None
        result.append({"id": str(row.id), "user_id": row.user_sub,
            "display_name": user.display_name if user else row.user_sub,
            "email": user.email if user else None, "role": row.role,
            "status": row.status, "specialties": row.specialties or [],
            "availability": row.availability or {}, "created_at": row.created_at.isoformat()})
    return result


@router.post("/memberships", status_code=201)
def create_membership(payload: MembershipCreate,
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict:
    if "admin" not in principal.roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    org_id = _staff_org(db, principal, "admin")
    if not payload.user_id and not payload.user_email:
        raise HTTPException(status_code=422, detail="Provide a verified account ID or email")
    user = db.get(AuthUser, payload.user_id) if payload.user_id else db.scalar(
        select(AuthUser).where(AuthUser.email == str(payload.user_email).lower()))
    if user is None or not user.is_verified or not user.is_active:
        raise HTTPException(status_code=404, detail="Active verified user account not found")
    if user.role != payload.role:
        raise HTTPException(status_code=409, detail=f"The account must already have the '{payload.role}' platform role")
    membership_role = "clinician" if payload.role == "doctor" else payload.role
    specialties = [item.strip() for item in payload.specialties if item.strip()][:20] if payload.role == "doctor" else []
    availability = payload.availability if payload.role == "doctor" else {}
    slots = availability.get("slots", [])
    if not isinstance(slots, list) or len(slots) > 100:
        raise HTTPException(status_code=422, detail="Doctor availability slots must be a list of at most 100 timestamps")
    for slot in slots:
        try:
            parsed = datetime.fromisoformat(str(slot).replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Each availability slot must be an ISO date-time") from exc
        if parsed.tzinfo is None or parsed <= datetime.now(timezone.utc):
            raise HTTPException(status_code=422, detail="Availability slots must be future date-times with a timezone")
    row = db.scalar(select(Membership).where(Membership.user_sub == str(user.id),
        Membership.organization_id == org_id))
    if row is None:
        row = Membership(user_sub=str(user.id), organization_id=org_id,
            role=membership_role, status="active", specialties=specialties, availability=availability)
        db.add(row)
    else:
        row.role = membership_role
        row.status = "active"
        row.specialties = specialties
        row.availability = availability
    db.flush()
    _audit(db, principal, "membership.assign", "membership", str(row.id))
    db.commit()
    return {"id": str(row.id), "user_id": str(user.id), "role": row.role, "status": row.status,
        "specialties": row.specialties or [], "availability": row.availability or {}}


@router.patch("/memberships/{membership_id}")
def update_membership(membership_id: UUID, payload: MembershipUpdate,
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict:
    if "admin" not in principal.roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    org_id = _staff_org(db, principal, "admin")
    row = db.get(Membership, membership_id)
    if row is None or row.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Membership not found")
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("role") == "doctor":
        changes["role"] = "clinician"
    if "specialties" in changes:
        changes["specialties"] = [item.strip() for item in (changes["specialties"] or []) if item.strip()][:20]
    if "availability" in changes:
        availability = changes["availability"] or {}
        slots = availability.get("slots", [])
        if not isinstance(slots, list) or len(slots) > 100:
            raise HTTPException(status_code=422, detail="Doctor availability slots must be a list of at most 100 timestamps")
        for slot in slots:
            try:
                parsed = datetime.fromisoformat(str(slot).replace("Z", "+00:00"))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Each availability slot must be an ISO date-time") from exc
            if parsed.tzinfo is None or parsed <= datetime.now(timezone.utc):
                raise HTTPException(status_code=422, detail="Availability slots must be future date-times with a timezone")
        changes["availability"] = availability
    for key, value in changes.items():
        setattr(row, key, value)
    if row.role != "clinician":
        row.specialties = []
        row.availability = {}
    _audit(db, principal, "membership.update", "membership", str(row.id))
    db.commit()
    return {"id": str(row.id), "role": row.role, "status": row.status,
        "specialties": row.specialties or [], "availability": row.availability or {}}


@router.delete("/memberships/{membership_id}", status_code=204)
def revoke_membership(membership_id: UUID,
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> None:
    if "admin" not in principal.roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    org_id = _staff_org(db, principal, "admin")
    row = db.get(Membership, membership_id)
    if row is None or row.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Membership not found")
    if row.user_sub == principal.subject and row.role == "admin":
        raise HTTPException(status_code=409, detail="You cannot revoke your own administrator membership")
    row.status = "revoked"
    _audit(db, principal, "membership.revoke", "membership", str(row.id))
    db.commit()
