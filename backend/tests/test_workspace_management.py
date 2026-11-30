from datetime import datetime, timedelta, timezone
from uuid import uuid4
from app.main import app
from app.models import AuthUser, Organization, Patient, PatientDocument, WorkspaceEntry, WorkspaceMenuItem, Membership
from app.security import Principal, get_current_principal


def test_patient_can_create_list_update_and_archive_appointment_request(client, db_session):
    bootstrap = client.post("/api/v1/workspace/bootstrap")
    patient_id = bootstrap.json()["patient_id"]
    created = client.post("/api/v1/workspace/entries", json={
        "resource_type": "appointment_request", "patient_id": patient_id,
        "data": {"reason": "Annual review", "preferred_date": "2026-12-02"},
    })
    assert created.status_code == 201
    entry_id = created.json()["id"]
    assert client.get("/api/v1/workspace/entries?resource_type=appointment_request").json()[0]["id"] == entry_id
    updated = client.patch(f"/api/v1/workspace/entries/{entry_id}", json={
        "data": {"reason": "Annual review", "preferred_date": "2026-12-03"}
    })
    assert updated.status_code == 200
    assert updated.json()["data"]["preferred_date"] == "2026-12-03"
    archived = client.delete(f"/api/v1/workspace/entries/{entry_id}")
    assert archived.status_code == 204
    assert client.get("/api/v1/workspace/entries?resource_type=appointment_request").json() == []


def test_patient_cannot_create_clinical_note(client):
    response = client.post("/api/v1/workspace/entries", json={
        "resource_type": "clinical_note", "data": {"title": "Not allowed"}
    })
    assert response.status_code == 403


def test_patient_cannot_access_another_patients_entry(client, db_session):
    own = client.post("/api/v1/workspace/bootstrap").json()["patient_id"]
    other = Patient(owner_sub="someone-else", display_label="Other patient")
    db_session.add(other)
    db_session.flush()
    row = WorkspaceEntry(resource_type="appointment_request", patient_id=other.id,
        owner_sub="someone-else", data={"reason": "Private"}, created_by="someone-else",
        updated_by="someone-else")
    db_session.add(row)
    db_session.commit()
    response = client.get(f"/api/v1/workspace/entries?resource_type=appointment_request&patient_id={other.id}")
    assert response.status_code == 404


def test_admin_can_create_update_and_archive_role_menu(client, db_session):
    app.dependency_overrides[get_current_principal] = lambda: Principal("admin-1", frozenset({"admin"}))
    created = client.post("/api/v1/workspace/menus", json={
        "key": "clinic-analytics", "label": "Clinic analytics", "path": "/portal/analytics",
        "icon": "chart-no-axes-combined", "roles": ["admin"], "sort_order": 20
    })
    assert created.status_code == 201
    menu_id = created.json()["id"]
    assert client.get("/api/v1/workspace/menus").json()[0]["key"] == "clinic-analytics"
    updated = client.patch(f"/api/v1/workspace/menus/{menu_id}", json={"label": "Analytics"})
    assert updated.status_code == 200
    assert updated.json()["label"] == "Analytics"
    assert client.delete(f"/api/v1/workspace/menus/{menu_id}").status_code == 204
    assert client.get("/api/v1/workspace/menus").json() == []


def test_non_admin_cannot_manage_menus(client):
    response = client.post("/api/v1/workspace/menus", json={
        "key": "hidden-menu", "label": "Hidden", "path": "/hidden",
        "roles": ["patient"]
    })
    assert response.status_code == 403


def test_receptionist_requires_active_membership_for_appointments(client, db_session):
    org = Organization(name="Clinic")
    db_session.add(org)
    db_session.flush()
    patient = Patient(owner_sub="patient-1", organization_id=org.id, display_label="Demo patient")
    db_session.add(patient)
    db_session.commit()
    app.dependency_overrides[get_current_principal] = lambda: Principal("frontdesk-1", frozenset({"receptionist"}))
    denied = client.post("/api/v1/workspace/entries", json={
        "resource_type": "appointment", "patient_id": str(patient.id),
        "data": {"scheduled_at": "2026-12-01T09:00:00Z"}
    })
    assert denied.status_code == 403
    db_session.add(Membership(user_sub="frontdesk-1", organization_id=org.id,
        role="receptionist", status="active"))
    db_session.commit()
    allowed = client.post("/api/v1/workspace/entries", json={
        "resource_type": "appointment", "patient_id": str(patient.id),
        "data": {"scheduled_at": "2026-12-01T09:00:00Z"}
    })
    assert allowed.status_code == 201


def test_dashboard_returns_only_signed_in_patients_live_records(client, db_session):
    patient_id = client.post("/api/v1/workspace/bootstrap").json()["patient_id"]
    own = client.post("/api/v1/workspace/entries", json={
        "resource_type": "appointment_request",
        "patient_id": patient_id,
        "data": {"reason": "Annual review", "preferred_date": "2026-12-12"},
    })
    assert own.status_code == 201
    other = Patient(owner_sub="another-person", display_label="Private patient")
    db_session.add(other)
    db_session.flush()
    db_session.add(WorkspaceEntry(
        resource_type="appointment_request", patient_id=other.id,
        owner_sub="another-person",
        data={"reason": "Private visit", "preferred_date": "2026-12-13"},
        created_by="another-person", updated_by="another-person",
    ))
    db_session.commit()

    response = client.get("/api/v1/workspace/dashboard")
    assert response.status_code == 200
    payload = response.json()
    assert payload["role"] == "patient"
    assert payload["summary"]["appointments"] == 1
    assert len(payload["patients"]) == 1
    assert len(payload["appointments"]) == 1
    assert payload["appointments"][0]["data"]["reason"] == "Annual review"


def test_admin_can_assign_verified_doctor_and_publish_slots(client, db_session):
    organization = Organization(name="Team Clinic", status="active")
    doctor = AuthUser(email="new-doctor@example.test", password_hash="x",
        display_name="Dr New", role="doctor", is_verified=True, is_active=True)
    db_session.add_all([organization, doctor])
    db_session.flush()
    db_session.add(Membership(user_sub="clinic-admin", organization_id=organization.id,
        role="admin", status="active"))
    db_session.commit()
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        "clinic-admin", frozenset({"admin"}), organization_id=str(organization.id)
    )
    slot = (datetime.now(timezone.utc) + timedelta(days=3)).replace(second=0, microsecond=0).isoformat()
    response = client.post("/api/v1/workspace/memberships", json={
        "user_email": "new-doctor@example.test",
        "role": "doctor",
        "specialties": ["Cardiology"],
        "availability": {"slots": [slot]},
    })
    assert response.status_code == 201
    body = response.json()
    assert body["role"] == "clinician"
    assert body["specialties"] == ["Cardiology"]
    assert body["availability"]["slots"] == [slot]



def test_admin_dashboard_excludes_patient_clinical_records_and_documents(client, db_session):
    organization = Organization(name="Admin Scope Clinic")
    db_session.add(organization)
    db_session.flush()
    patient = Patient(owner_sub="patient-admin-scope", organization_id=organization.id,
        display_label="Synthetic patient")
    db_session.add(patient)
    db_session.flush()
    db_session.add_all([
        Membership(user_sub="clinic-admin-scope", organization_id=organization.id,
            role="admin", status="active"),
        WorkspaceEntry(resource_type="clinical_note", organization_id=organization.id,
            patient_id=patient.id, data={"title": "Private clinical note", "body": "synthetic"},
            created_by="doctor", updated_by="doctor"),
        PatientDocument(patient_id=patient.id, organization_id=organization.id,
            uploaded_by="patient-admin-scope", filename="synthetic.pdf",
            content_type="application/pdf", storage_key=f"{patient.id}/synthetic.pdf",
            status="ready", chunk_count=1),
    ])
    db_session.commit()
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        "clinic-admin-scope", frozenset({"admin"}), organization_id=str(organization.id)
    )

    response = client.get("/api/v1/workspace/dashboard")
    assert response.status_code == 200
    payload = response.json()
    assert payload["patients"] and payload["patients"][0]["display_label"] == "Synthetic patient"
    assert payload["records"] == []
    assert payload["documents"] == []
    assert payload["summary"]["records"] == 0


def test_receptionist_dashboard_excludes_clinical_data_and_only_lists_doctors(client, db_session):
    organization = Organization(name="Front Desk Scope Clinic")
    db_session.add(organization)
    db_session.flush()
    patient = Patient(owner_sub="patient-frontdesk-scope", organization_id=organization.id,
        display_label="Synthetic patient")
    doctor = AuthUser(email="scope-doctor@example.test", password_hash="x",
        display_name="Dr Scope", role="doctor", is_verified=True, is_active=True)
    other_staff = AuthUser(email="scope-admin@example.test", password_hash="x",
        display_name="Clinic Admin", role="admin", is_verified=True, is_active=True)
    db_session.add_all([patient, doctor, other_staff])
    db_session.flush()
    db_session.add_all([
        Membership(user_sub="frontdesk-scope", organization_id=organization.id,
            role="receptionist", status="active"),
        Membership(user_sub=str(doctor.id), organization_id=organization.id,
            role="clinician", status="active"),
        Membership(user_sub=str(other_staff.id), organization_id=organization.id,
            role="admin", status="active"),
        WorkspaceEntry(resource_type="clinical_note", organization_id=organization.id,
            patient_id=patient.id, data={"title": "Private clinical note", "body": "synthetic"},
            created_by=str(doctor.id), updated_by=str(doctor.id)),
        PatientDocument(patient_id=patient.id, organization_id=organization.id,
            uploaded_by="patient-frontdesk-scope", filename="synthetic.pdf",
            content_type="application/pdf", storage_key=f"{patient.id}/frontdesk.pdf",
            status="ready", chunk_count=1),
    ])
    db_session.commit()
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        "frontdesk-scope", frozenset({"receptionist"}), organization_id=str(organization.id)
    )

    response = client.get("/api/v1/workspace/dashboard")
    assert response.status_code == 200
    payload = response.json()
    assert payload["records"] == []
    assert payload["documents"] == []
    assert {item["role"] for item in payload["team"]} == {"doctor"}
    assert all("email" not in item for item in payload["team"])
