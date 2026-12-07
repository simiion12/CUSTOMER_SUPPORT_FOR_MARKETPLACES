from fastapi import Depends

from src.auth.signatures import AgentHeaders, verify_agent_signature
from src.services.credentials.schemas import CredentialPayload


async def credential_payload(
    signed: tuple[bytes, AgentHeaders] = Depends(verify_agent_signature),
) -> CredentialPayload:
    body, _ = signed
    return CredentialPayload.model_validate_json(body)
