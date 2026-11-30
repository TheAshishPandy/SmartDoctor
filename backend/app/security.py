"""Access-token verification and the shared Principal abstraction."""
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from app.config import get_settings
from app.db import get_db
from app.models import AuthUser

bearer_scheme = HTTPBearer(auto_error=False)
DEMO_ORGANIZATION_ID = "00000000-0000-0000-0000-000000000001"


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: frozenset[str]
    organization_id: str | None = None
    is_demo: bool = False
    display_name: str | None = None


async def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Principal:
    """Validate a local access JWT and resolve current roles from the database.

    Role claims in a token are intentionally not authoritative: a suspended user
    or changed role loses access on the next request, even before token expiry.
    """
    settings = get_settings()
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    if credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Bearer authentication required")
    if not settings.auth_jwt_secret or len(settings.auth_jwt_secret) < 32:
        raise HTTPException(status_code=503, detail="Authentication signing secret is not configured")
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.auth_jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "iat", "sub"]},
        )
        if claims.get("typ") != "access":
            raise jwt.InvalidTokenError("Wrong token type")
        user_id = UUID(str(claims["sub"]))
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=401, detail="Invalid access token") from exc

    user = db.get(AuthUser, user_id)
    if user is None or not user.is_active or not user.is_verified:
        raise HTTPException(status_code=401, detail="Authentication required")
    if user.role not in {"patient", "doctor", "admin", "receptionist", "super_admin"}:
        raise HTTPException(status_code=403, detail="Unsupported account role")
    roles = {user.role}
    if user.role == "doctor":
        roles.add("clinician")
    return Principal(str(user.id), frozenset(roles), display_name=user.display_name)
