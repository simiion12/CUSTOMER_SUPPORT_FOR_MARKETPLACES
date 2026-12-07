from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_db
from src.services.credentials.dependencies import credential_payload
from src.services.credentials.repository import CredentialRepository
from src.services.credentials.schemas import CredentialPayload

router = APIRouter(prefix="/api")


@router.post("/credentials", status_code=204)
async def enrol_credential(
    payload: CredentialPayload = Depends(credential_payload),
    db: AsyncSession = Depends(get_db),
) -> None:
    await CredentialRepository(db).upsert(payload)
    await db.commit()
