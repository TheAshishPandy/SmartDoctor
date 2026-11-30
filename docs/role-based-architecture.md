# SmartDoctor Role-Based Application Architecture

## Role model

SmartDoctor uses four clinic roles and one platform role. Roles are account-level identity attributes; clinic memberships scope staff to an organization. A role alone never grants access to a patient's clinical chart.

| Role | Primary workspace | Permitted scope |
|---|---|---|
| Patient | Personal care workspace | Own profile, own appointments, own records and documents, own conversations, consent management |
| Doctor | Clinical workspace | Patients with active clinic membership, active care relationship and valid patient consent; clinical notes and care workflows |
| Receptionist | Front desk | Clinic patient directory for intake, appointment requests/scheduling, check-in and clinician availability; no clinical documents or clinical notes |
| Clinic Admin | Clinic operations | Organization settings, staff memberships, role assignment within the clinic, departments, operational appointments and audit administration; no default access to clinical chart content |
| Super Admin | Platform console | Organization lifecycle and account/role administration across tenants; privileged actions are audited and do not implicitly grant patient-chart access |

## Authentication and session lifecycle

- FastAPI owns email/password authentication, email OTP verification, password recovery and local HS256 JWT access tokens.
- Passwords and OTPs are hashed. OTPs expire, have bounded attempts and resend throttling.
- Refresh tokens are random opaque values stored only as hashes, rotated on use and delivered through HttpOnly cookies.
- Access tokens are short-lived. Every API request validates the signature and then resolves the user's current active/verified state and role from PostgreSQL. JWT role claims are not an authorization source.
- Role changes and account suspension therefore take effect immediately, without waiting for access-token expiry.
- Public registration creates a Patient account only. Doctor, Receptionist and Clinic Admin access is granted through an authorized invitation or clinic membership workflow. Super Admin is bootstrap-only / platform-controlled.
- The web application redirects unauthenticated users to login and refreshes sessions; FastAPI remains the authorization boundary.

## Organization and patient authorization

A staff member must have an active membership in the target organization. A Doctor additionally needs all of:
1. An active clinician membership in the same organization.
2. An active care relationship with the patient, within its effective dates.
3. An active, unrevoked, unexpired consent grant for the requested scope.

Patient access is owner-only. Receptionist and Clinic Admin access to the patient directory is limited to the minimum administrative identity and scheduling fields. Neither role can read patient documents, clinical notes, diagnostic results or AI conversations by virtue of clinic membership.

## Feature access matrix

| Feature | Patient | Doctor | Receptionist | Clinic Admin | Super Admin |
|---|---:|---:|---:|---:|---:|
| Personal profile | Own | Own | Own | Own | Own |
| Patient directory | Own | Assigned + consent | Clinic intake scope | Clinic directory | Platform metadata |
| Appointments | Own requests | Assigned panel | Schedule / check-in | Operational oversight | Platform-level config |
| Clinical records and documents | Own | Assigned + consent | No | No by default | No implicit access |
| Clinical note authoring | No | Yes, assigned + consent | No | No | No |
| Patient AI assistant | Own data | Assigned + consent | No clinical context | No clinical context | No clinical context |
| Team and membership management | No | No | No | Own clinic | Platform |
| Audit and observability | No | No | No | Own clinic / platform health | Platform |
| Organization administration | No | No | No | Own clinic | All organizations |

## Data and AI boundaries

- PostgreSQL remains the transactional source of truth; object storage retains original files; Qdrant contains derived, ACL-scoped embeddings; MongoDB stores conversation history; Redis is ephemeral.
- Every document/chat/RAG request first authorizes the patient and organization in FastAPI. Vector filters are defense-in-depth, never the authorization boundary.
- Retrieved chunks are filtered by organization and patient. A doctor must still pass live relationship and consent checks on every request.
- The patient chatbot is educational and evidence-grounded. It must not diagnose, prescribe or autonomously change clinical records.
- AI-generated clinical text is a draft only. A Doctor must review and explicitly approve it before any clinical write-back.
- Chatbot conversations are private to the authorized owner / care context; staff roles do not inherit access to conversation history.
- Audit events record actor, role, action, resource, outcome, correlation ID and timestamp without copying PHI into logs.

## Delivery status and production gates

The repository already contains role-aware workspace routes, memberships, care relationships, consent grants, JWT/OTP auth, dashboards, RAG and audit models. The implementation must continue to be tested against the access matrix above. Remaining production gates include rate limiting and abuse controls, CSRF protection for cookie-authenticated mutations, invitation acceptance, consent grant/revocation UX, immutable audit export, malware scanning/OCR isolation, privacy/legal review, clinical governance, backup/restore tests and penetration testing. This development foundation is not a certified medical system.
