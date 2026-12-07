import asyncio
import time
from typing import Any, NamedTuple, Self

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.encryption import decrypt
from src.core.enums import MessageDirection
from src.core.exceptions import PermanentChatwootApiError, RetryableChatwootApiError
from src.integrations.chatwoot.schemas import ChatwootConversation, TemplateParams
from src.models import ChatwootAccount


class OutboundAttachment(NamedTuple):
    filename: str
    content: bytes
    content_type: str


def _parse_retry_after(value: str | None) -> int | None:
    """Chatwoot's Rack::Attack returns Retry-After as integer seconds.

    Spec also allows an HTTP-date; ignore that form (treat as None).
    """
    if not value:
        return None
    try:
        return max(1, int(value.strip()))
    except TypeError, ValueError:
        return None


def _classify(
    status_code: int,
    body: str,
    *,
    method: str,
    url: str,
    retry_after: int | None = None,
) -> Exception:
    msg = f"{method} {url} -> {status_code}: {body}"
    if status_code == 429 or status_code >= 500:
        return RetryableChatwootApiError(msg, status_code=status_code, retry_after=retry_after)
    if _is_query_timeout(status_code, body):
        return RetryableChatwootApiError(
            msg, status_code=status_code, retry_after=ChatwootApiClient.QUERY_TIMEOUT_RETRY_AFTER
        )
    return PermanentChatwootApiError(msg, status_code=status_code)


def _is_query_timeout(status_code: int, body: str) -> bool:
    return status_code == 422 and "took too long to complete" in body


def _is_phone_taken(exc: PermanentChatwootApiError) -> bool:
    return exc.status_code == 422 and "has already been taken" in str(exc)


class _RateGate:
    DEFAULT_CHATWOOT_RPM = 50

    def __init__(self) -> None:
        self._min_interval = 60.0 / self.DEFAULT_CHATWOOT_RPM
        self._last = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = self._min_interval - (now - self._last)
            if delay > 0:
                await asyncio.sleep(delay)
            self._last = time.monotonic()


type ChatwootClients = dict[int, ChatwootApiClient]


async def load_clients(session: AsyncSession) -> ChatwootClients:
    """Built once at startup; an account added later needs a restart."""
    accounts = (await session.execute(select(ChatwootAccount))).scalars().all()
    return {account.id: ChatwootApiClient.from_account(account) for account in accounts}


class ChatwootApiClient:
    QUERY_TIMEOUT_ATTEMPTS = 3
    QUERY_TIMEOUT_RETRY_AFTER = 60

    def __init__(
        self,
        *,
        base_url: str,
        account_id: int,
        api_token: str,
        agent_id: int,
        webhook_secret: str,
        timeout: float = 15.0,
    ) -> None:
        self._account_path = f"/api/v1/accounts/{account_id}"
        self._agent_id = agent_id
        self.webhook_secret = webhook_secret
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"api_access_token": api_token},
            timeout=timeout,
        )
        self._gate = _RateGate()

    @classmethod
    def from_account(cls, account: ChatwootAccount) -> Self:
        return cls(
            base_url=settings.chatwoot.base_url,
            account_id=account.id,
            api_token=decrypt(account.api_token),
            agent_id=account.agent_id,
            webhook_secret=decrypt(account.webhook_secret),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def find_or_create_contact(self, *, phone: str, name: str, inbox_id: int) -> int:
        """
        POST /contacts/filter, else POST /contacts

        Exact phone match on Chatwoot's (phone_number, account_id) index; /contacts/search ILIKEs four columns and
        times out. A 422 "has already been taken" means a concurrent send created the contact, so it is looked up again.
        """
        if hits := await self._fetch_contacts_by_phone(phone):
            return int(hits[0]["id"])
        try:
            created = await self._request(
                method="POST",
                path=f"{self._account_path}/contacts",
                json={"inbox_id": inbox_id, "name": name, "phone_number": phone},
            )
        except PermanentChatwootApiError as exc:
            if not _is_phone_taken(exc):
                raise
            return int((await self._fetch_contacts_by_phone(phone))[0]["id"])
        return int(created["payload"]["contact"]["id"])

    async def _fetch_contacts_by_phone(self, phone: str) -> list[dict[str, Any]]:
        found = await self._request(
            method="POST",
            path=f"{self._account_path}/contacts/filter",
            json={
                "payload": [
                    {
                        "attribute_key": "phone_number",
                        "filter_operator": "equal_to",
                        "values": [phone],
                        "query_operator": None,
                    }
                ]
            },
        )
        return found["payload"]

    async def create_conversation(
        self,
        *,
        source_id: str,
        contact_id: int,
        inbox_id: int,
    ) -> ChatwootConversation:
        created = await self._request(
            method="POST",
            path=f"{self._account_path}/conversations",
            json={
                "inbox_id": inbox_id,
                "contact_id": contact_id,
                "source_id": source_id,
                "assignee_id": self._agent_id,
            },
        )
        return ChatwootConversation.model_validate(created)

    async def list_messages(self, conversation_id: int) -> list[dict[str, Any]]:
        found = await self._request(
            method="GET",
            path=f"{self._account_path}/conversations/{conversation_id}/messages",
        )
        return found.get("payload", [])

    async def create_message(
        self,
        *,
        conversation_id: int,
        content: str,
        message_type: MessageDirection = MessageDirection.OUTGOING,
        private: bool = False,
        template_params: TemplateParams | None = None,
        attachments: list[OutboundAttachment] | None = None,
    ) -> dict[str, Any]:
        path = f"{self._account_path}/conversations/{conversation_id}/messages"
        body: dict[str, Any] = {
            "content": content,
            "message_type": message_type,
            **(
                {"template_params": template_params.model_dump(exclude_none=True)}
                if template_params is not None
                else {}
            ),
        }
        if not attachments:
            return await self._request(method="POST", path=path, json=body | {"private": private})
        return await self._request(
            method="POST",
            path=path,
            data=body | {"private": str(private).lower()},
            files=[("attachments[]", (a.filename, a.content, a.content_type)) for a in attachments],
        )

    async def _request(
        self,
        *,
        method: str,
        path: str,
        params: dict | None = None,
        json: dict | None = None,
        data: dict | None = None,
        files: list | None = None,
    ) -> dict:
        for attempt in range(1, self.QUERY_TIMEOUT_ATTEMPTS + 1):
            await self._gate.wait()
            try:
                response = await self._client.request(method, path, params=params, json=json, data=data, files=files)
            except httpx.TransportError as exc:
                raise RetryableChatwootApiError(f"{method} {path} -> {exc!r}") from exc
            if not _is_query_timeout(response.status_code, response.text) or attempt == self.QUERY_TIMEOUT_ATTEMPTS:
                break
            await asyncio.sleep(attempt)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise _classify(
                exc.response.status_code,
                exc.response.text,
                method=method,
                url=path,
                retry_after=_parse_retry_after(exc.response.headers.get("Retry-After")),
            ) from exc
        return response.json()
