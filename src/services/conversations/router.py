from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    UploadFile,
    status,
)

from src.auth.cognito import CallerId, SupportCredentialIds, SupportWriteCredentialIds
from src.core.dependencies import get_conversation_service
from src.core.enums import ConversationOrder, ConversationState, SearchRefKind
from src.core.search import Search, SearchPage, SearchQuery, SearchRefs
from src.integrations.chatwoot.schemas import OutboundAttachment
from src.models import Conversation, Message
from src.services.conversations.schemas import (
    ConversationCountsOut,
    ConversationOut,
    ConversationSearchItem,
    ConversationStatusOut,
    MessageOut,
)
from src.services.conversations.service import ConversationService

router = APIRouter(prefix="/api/conversations", tags=["conversations"])

# WhatsApp caps media at 16MB; keep a little headroom and reject early.
MAX_ATTACHMENTS = 5
MAX_ATTACHMENT_BYTES = 16 * 1024 * 1024


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    credential_ids: SupportCredentialIds,
    status: ConversationState | None = None,
    open: bool | None = None,
    failed: bool | None = None,
    picked: dict[SearchRefKind, list[int | UUID]] = Depends(
        SearchRefs(SearchRefKind.CONVERSATION, SearchRefKind.ORDER, SearchRefKind.PRODUCT)
    ),
    order_by: ConversationOrder | None = Query(None, description="Omitted keeps the existing order."),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: ConversationService = Depends(get_conversation_service),
) -> list[Conversation]:
    return await service.list_conversations(
        order_by=order_by,
        credential_ids=credential_ids,
        status=status,
        open=open,
        failed=failed,
        conversation_ids=picked[SearchRefKind.CONVERSATION],
        order_ids=picked[SearchRefKind.ORDER],
        product_ids=picked[SearchRefKind.PRODUCT],
        limit=limit,
        offset=offset,
    )


@router.get("/counts", response_model=ConversationCountsOut)
async def count_conversations(
    credential_ids: SupportCredentialIds,
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationCountsOut:
    return await service.count_conversations(credential_ids=credential_ids)


@router.get("/search", response_model=SearchPage[ConversationSearchItem])
async def search_conversations(
    credential_ids: SupportCredentialIds,
    search: SearchQuery,
    service: ConversationService = Depends(get_conversation_service),
) -> SearchPage[ConversationSearchItem]:
    return await service.search_conversations(credential_ids=credential_ids, search=search)


@router.get("/search/picks", response_model=SearchPage[ConversationSearchItem])
async def get_conversation_picks(
    credential_ids: SupportCredentialIds,
    picked: dict[SearchRefKind, list[int | UUID]] = Depends(
        SearchRefs(SearchRefKind.CONVERSATION, SearchRefKind.ORDER, SearchRefKind.PRODUCT)
    ),
    service: ConversationService = Depends(get_conversation_service),
) -> SearchPage[ConversationSearchItem]:
    return await service.search_conversations(credential_ids=credential_ids, search=Search.from_refs(picked))


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_conversation_messages(
    conversation_id: int,
    credential_ids: SupportCredentialIds,
    limit: int = Query(50, ge=1, le=200),
    before_id: int | None = Query(None),
    service: ConversationService = Depends(get_conversation_service),
) -> list[MessageOut]:
    return await service.list_messages(
        credential_ids=credential_ids,
        conversation_id=conversation_id,
        limit=limit,
        before_id=before_id,
    )


@router.post("/{conversation_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def send_reply(
    conversation_id: int,
    credential_ids: SupportWriteCredentialIds,
    caller_id: CallerId,
    content: str = Form(""),
    attachments: list[UploadFile] | None = File(None),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    service: ConversationService = Depends(get_conversation_service),
) -> Message:
    content = content.strip()
    attachments = attachments or []
    if not content and not attachments:
        raise HTTPException(422, "a reply needs text or at least one attachment")
    if len(attachments) > MAX_ATTACHMENTS:
        raise HTTPException(422, f"at most {MAX_ATTACHMENTS} attachments per message")

    outbound: list[OutboundAttachment] = []
    for upload in attachments:
        data = await upload.read()
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise HTTPException(422, f"{upload.filename} exceeds the 16MB limit")
        outbound.append(
            OutboundAttachment(
                filename=upload.filename or "attachment",
                content=data,
                content_type=upload.content_type or "application/octet-stream",
            )
        )

    return await service.send_reply(
        credential_ids=credential_ids,
        conversation_id=conversation_id,
        content=content,
        attachments=outbound,
        idempotency_key=idempotency_key,
        caller_id=caller_id,
    )


@router.post("/{conversation_id}/resolve", response_model=ConversationStatusOut)
async def resolve_conversation(
    conversation_id: int,
    credential_ids: SupportWriteCredentialIds,
    service: ConversationService = Depends(get_conversation_service),
) -> Conversation:
    return await service.resolve(credential_ids=credential_ids, conversation_id=conversation_id)


@router.post("/{conversation_id}/snooze", response_model=ConversationStatusOut)
async def snooze_conversation(
    conversation_id: int,
    credential_ids: SupportWriteCredentialIds,
    service: ConversationService = Depends(get_conversation_service),
) -> Conversation:
    return await service.snooze(credential_ids=credential_ids, conversation_id=conversation_id)
