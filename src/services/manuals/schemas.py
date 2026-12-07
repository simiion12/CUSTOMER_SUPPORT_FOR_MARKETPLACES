from uuid import UUID

from pydantic import BaseModel, computed_field

from src.core.config import settings
from src.core.enums import ManualKind


class ManualFilter(BaseModel):
    credential_id: UUID
    has_manual: bool | None = None


class ManualCountFilter(BaseModel):
    credential_id: UUID


class ManualOut(BaseModel):
    id: UUID
    name: str
    pnk: str | None
    image_url: str | None
    manual_kind: ManualKind | None

    @computed_field
    @property
    def manual_url(self) -> str | None:
        return f"{settings.manuals.cdn_url}/manuals/{self.pnk}" if self.manual_kind else None


class ManualCountsOut(BaseModel):
    missing: int
