from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, UploadFile, status

from src.auth.cognito import SupportManageCredentialIds
from src.core.dependencies import get_cdn, get_message_rule_service
from src.core.search import SearchPage, SearchQuery
from src.integrations.cdn.client import CdnClient
from src.models import MessageRule
from src.services.message_rules.header import MAX_HEADER_BYTES
from src.services.message_rules.schemas import (
    MessageRuleIn,
    MessageRuleOut,
    MessageRuleSummaryOut,
    MessageRuleUpdate,
    RuleProductFilter,
    RuleProductOut,
    RuleSummaryFilter,
)
from src.services.message_rules.service import MessageRuleService

router = APIRouter(prefix="/api/message-rules", tags=["message-rules"])


@router.get("", response_model=list[MessageRuleOut])
async def list_message_rules(
    credential_ids: SupportManageCredentialIds,
    service: MessageRuleService = Depends(get_message_rule_service),
) -> list[MessageRule]:
    return await service.list_rules(credential_ids=credential_ids)


@router.get("/summary", response_model=MessageRuleSummaryOut)
async def summarize_message_rules(
    filters: Annotated[RuleSummaryFilter, Query()],
    credential_ids: SupportManageCredentialIds,
    service: MessageRuleService = Depends(get_message_rule_service),
) -> MessageRuleSummaryOut:
    return await service.summary(credential_ids=credential_ids, filters=filters)


@router.get("/products", response_model=SearchPage[RuleProductOut])
async def search_rule_products(
    filters: Annotated[RuleProductFilter, Query()],
    search: SearchQuery,
    credential_ids: SupportManageCredentialIds,
    service: MessageRuleService = Depends(get_message_rule_service),
) -> SearchPage[RuleProductOut]:
    return await service.search_products(credential_ids=credential_ids, filters=filters, search=search)


@router.get("/{rule_id}", response_model=MessageRuleOut)
async def get_message_rule(
    rule_id: UUID,
    credential_ids: SupportManageCredentialIds,
    service: MessageRuleService = Depends(get_message_rule_service),
) -> MessageRule:
    return await service.get(credential_ids=credential_ids, rule_id=rule_id)


@router.post("", response_model=MessageRuleOut, status_code=status.HTTP_201_CREATED)
async def create_message_rule(
    data: MessageRuleIn,
    credential_ids: SupportManageCredentialIds,
    service: MessageRuleService = Depends(get_message_rule_service),
) -> MessageRule:
    return await service.create(credential_ids=credential_ids, data=data)


@router.put("/{rule_id}", response_model=MessageRuleOut)
async def update_message_rule(
    rule_id: UUID,
    data: MessageRuleUpdate,
    credential_ids: SupportManageCredentialIds,
    service: MessageRuleService = Depends(get_message_rule_service),
) -> MessageRule:
    return await service.update(credential_ids=credential_ids, rule_id=rule_id, data=data)


@router.put("/{rule_id}/header", response_model=MessageRuleOut)
async def replace_rule_header(
    rule_id: UUID,
    image: UploadFile,
    credential_ids: SupportManageCredentialIds,
    service: MessageRuleService = Depends(get_message_rule_service),
    cdn: CdnClient = Depends(get_cdn),
) -> MessageRule:
    data = await image.read(MAX_HEADER_BYTES + 1)
    return await service.set_header(credential_ids=credential_ids, rule_id=rule_id, data=data, cdn=cdn)


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_message_rule(
    rule_id: UUID,
    credential_ids: SupportManageCredentialIds,
    service: MessageRuleService = Depends(get_message_rule_service),
) -> Response:
    await service.delete(credential_ids=credential_ids, rule_id=rule_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
