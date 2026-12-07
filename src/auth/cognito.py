from typing import Annotated
from uuid import UUID

import jwt
import structlog
from fastapi import Depends, HTTPException, Query, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, SecurityScopes
from jwt import PyJWKClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.access import SupportAccess
from src.core.config import settings
from src.core.dependencies import get_db, get_main_api
from src.core.enums import Permission
from src.core.redis import RedisManager, get_redis_manager
from src.core.timezones import reporting_timezone
from src.integrations.sellup.client import MainApiClient
from src.integrations.sellup.schemas import MainCredentials
from src.services.credentials.repository import CredentialRepository

logger = structlog.get_logger()


COGNITO_ISSUER = f"https://cognito-idp.{settings.cognito_region}.amazonaws.com/{settings.cognito_user_pool_id}"
JWKS_URL = f"{COGNITO_ISSUER}/.well-known/jwks.json"

jwks_client = PyJWKClient(JWKS_URL, cache_jwk_set=True, lifespan=3600)
bearer_scheme = HTTPBearer()


def _verify_cognito_token(token: str) -> dict:
    """Verify signature, expiry, issuer, and token_use of a Cognito access token."""
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
    except jwt.exceptions.PyJWKClientConnectionError as e:
        logger.error("cognito.jwks_unreachable", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable",
        ) from e
    except jwt.exceptions.InvalidTokenError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        ) from e

    try:
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=COGNITO_ISSUER,
            options={
                "verify_aud": False,  # access tokens carry 'client_id', not 'aud'
                "verify_signature": True,
                "verify_exp": True,
                "verify_iss": True,
                "require": ["token_use", "exp", "iss", "sub"],
            },
            leeway=5,
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expired",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )

    if claims.get("token_use") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type",
        )

    return claims


async def current_user_id(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)) -> UUID:
    return UUID(_verify_cognito_token(credentials.credentials)["user_id"])


async def bearer_token(credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)) -> str:
    return credentials.credentials


async def support_access(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    user_id: UUID = Depends(current_user_id),
    main_api: MainApiClient = Depends(get_main_api),
    redis: RedisManager = Depends(get_redis_manager),
    db: AsyncSession = Depends(get_db),
    organization_id: UUID | None = Query(None),
    group_id: UUID | None = Query(None),
    credential_ids: list[UUID] | None = Query(None),
) -> SupportAccess:
    """Also sets this request's reporting timezone for date output."""
    cached = await redis.find_main_credentials(user_id, organization_id, group_id)
    if cached is None:
        body = await main_api.fetch_credentials(
            token=credentials.credentials,
            organization_id=organization_id,
            group_id=group_id,
            client=None,
            accounts=None,
        )
        await redis.store_main_credentials(user_id, organization_id, group_id, body.model_dump(mode="json"))
    else:
        body = MainCredentials.model_validate(cached)
    held = await CredentialRepository(db).find_held([credential.id for credential in body.credentials])
    access = SupportAccess.from_main(body, credential_ids, held)
    reporting_timezone.set(access.timezone)
    return access


async def require_customer_support(
    security_scopes: SecurityScopes,
    access: SupportAccess = Depends(support_access),
) -> list[UUID]:
    credential_ids = [cid for cid, held in access.permissions.items() if set(security_scopes.scopes) <= set(held)]
    if not credential_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No customer support access",
        )
    return credential_ids


async def reporting_tz(access: SupportAccess = Depends(support_access)) -> str:
    return access.timezone


async def managed_credential_ids(access: SupportAccess = Depends(support_access)) -> list[UUID]:
    return [cid for cid, held in access.permissions.items() if Permission.SUPPORT_MANAGE in held]


SupportCredentialIds = Annotated[list[UUID], Security(require_customer_support, scopes=[Permission.SUPPORT_READ])]
SupportWriteCredentialIds = Annotated[list[UUID], Security(require_customer_support, scopes=[Permission.SUPPORT_WRITE])]
SupportManageCredentialIds = Annotated[
    list[UUID], Security(require_customer_support, scopes=[Permission.SUPPORT_MANAGE])
]
CallsReadCredentialIds = Annotated[list[UUID], Security(require_customer_support, scopes=[Permission.CALLS_READ])]
CallsWriteCredentialIds = Annotated[list[UUID], Security(require_customer_support, scopes=[Permission.CALLS_WRITE])]
ManagedCredentialIds = Annotated[list[UUID], Depends(managed_credential_ids)]
CallerId = Annotated[UUID, Depends(current_user_id)]
BearerToken = Annotated[str, Depends(bearer_token)]
ReportingTz = Annotated[str, Depends(reporting_tz)]
