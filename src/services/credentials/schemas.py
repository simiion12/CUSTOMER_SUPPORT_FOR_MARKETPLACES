from uuid import UUID

from pydantic import BaseModel


class CredentialPayload(BaseModel):
    credential_id: UUID
    name: str
    chatwoot_inbox_id: int
    chatwoot_account_id: int
