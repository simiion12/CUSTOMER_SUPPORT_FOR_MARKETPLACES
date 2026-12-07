from fastapi import Depends

from src.auth.signatures import AgentHeaders, verify_agent_signature
from src.services.syncer.schemas import BatchOrderPayload, BatchReviewPayload


async def batch_payload(
    signed: tuple[bytes, AgentHeaders] = Depends(verify_agent_signature),
) -> BatchOrderPayload:
    body, _ = signed
    return BatchOrderPayload.model_validate_json(body)


async def review_batch_payload(
    signed: tuple[bytes, AgentHeaders] = Depends(verify_agent_signature),
) -> BatchReviewPayload:
    body, _ = signed
    return BatchReviewPayload.model_validate_json(body)
