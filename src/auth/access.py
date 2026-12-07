from dataclasses import dataclass
from typing import Self
from uuid import UUID

from src.core.exceptions import NotFoundError
from src.integrations.sellup.schemas import MainCredentials


@dataclass(frozen=True)
class SupportAccess:
    permissions: dict[UUID, list[str]]
    accounts: dict[UUID, str]
    timezone: str

    @classmethod
    def from_main(cls, body: MainCredentials, credential_ids: list[UUID] | None, held: set[UUID]) -> Self:
        """A credential never enrolled here owns no row, so it drops out like one the caller cannot reach."""
        enrolled = [credential for credential in body.credentials if credential.id in held]
        return cls(
            permissions={
                credential.id: credential.permissions
                for credential in enrolled
                if credential.has_customer_support and (credential_ids is None or credential.id in credential_ids)
            },
            accounts={credential.id: credential.display_name for credential in enrolled},
            timezone=body.timezone,
        )


def get_credential_id(credential_ids: list[UUID], credential_id: UUID) -> UUID:
    if credential_id not in credential_ids:
        raise NotFoundError(f"credential {credential_id} not accessible")
    return credential_id
