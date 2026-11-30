"""Server-side adapter for the SmartAgent public tenant chat API."""
from urllib.parse import quote

import httpx

from app.config import get_settings


class SmartAgentUnavailable(RuntimeError):
    """Raised when the SmartAgent connector is missing or unavailable."""


def _base_and_tenant() -> tuple[str, str]:
    settings = get_settings()
    base = settings.smartagent_api_base_url.rstrip("/")
    tenant = settings.smartagent_tenant_slug.strip()
    if not base or not tenant:
        raise SmartAgentUnavailable("SmartAgent connector is not configured.")
    return base, quote(tenant, safe="")


async def create_conversation(visitor_id: str, role: str) -> dict:
    base, tenant = _base_and_tenant()
    payload = {
        "visitor_id": visitor_id,
        "subject": f"SmartDoctor {role} assistant",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=8)) as client:
            response = await client.post(
                f"{base}/api/public/{tenant}/conversations",
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SmartAgentUnavailable("SmartAgent could not create a conversation.") from exc
    if not data.get("conversation_id") or not data.get("visitor_token"):
        raise SmartAgentUnavailable("SmartAgent returned an incomplete conversation session.")
    return data


async def send_message(conversation_id: str, visitor_token: str, content: str) -> dict:
    base, tenant = _base_and_tenant()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=8)) as client:
            response = await client.post(
                f"{base}/api/public/{tenant}/conversations/{quote(conversation_id, safe='')}/messages",
                params={"visitor_token": visitor_token},
                json={"content": content},
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (404, 409):
            raise SmartAgentUnavailable("The chatbot conversation has expired. Start a new conversation.") from exc
        raise SmartAgentUnavailable("SmartAgent could not process the message.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise SmartAgentUnavailable("SmartAgent could not process the message.") from exc
    if not isinstance(data, dict) or not str(data.get("reply", "")).strip():
        raise SmartAgentUnavailable("SmartAgent returned an empty response.")
    return data
