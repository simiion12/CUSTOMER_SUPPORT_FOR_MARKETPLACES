from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import RedirectResponse

from src.auth.signatures import verify_click_token, verify_order_token
from src.core.dependencies import get_click_service, get_publisher
from src.core.enums import OrderAnswer
from src.events.clicks import LinkClickedEvent
from src.events.event_publisher import EventPublisher
from src.services.clicks.schemas import ClickToken, OrderToken
from src.services.clicks.service import ClickService

router = APIRouter(tags=["clicks"])


@router.get("/r/{token}", include_in_schema=False)
async def redirect_review(
    request: Request,
    background: BackgroundTasks,
    click: ClickToken = Depends(verify_click_token),
    publisher: EventPublisher = Depends(get_publisher),
) -> RedirectResponse:
    background.add_task(
        publisher.publish,
        LinkClickedEvent(
            dispatch_id=click.dispatch_id,
            clicked_at=datetime.now(UTC).replace(tzinfo=None),
            ip=request.headers.get("x-real-ip"),
            user_agent=request.headers.get("user-agent"),
        ),
    )
    return RedirectResponse(f"https://www.emag.ro/product-feedback/-/pd/{click.pnk}/review/add", status_code=302)


@router.get("/m/{token}", include_in_schema=False)
async def redirect_manual(
    request: Request,
    background: BackgroundTasks,
    click: ClickToken = Depends(verify_click_token),
    publisher: EventPublisher = Depends(get_publisher),
) -> RedirectResponse:
    background.add_task(
        publisher.publish,
        LinkClickedEvent(
            dispatch_id=click.dispatch_id,
            clicked_at=datetime.now(UTC).replace(tzinfo=None),
            ip=request.headers.get("x-real-ip"),
            user_agent=request.headers.get("user-agent"),
        ),
    )
    return RedirectResponse(f"https://cdn.sellup.ro/manuals/{click.pnk}.pdf", status_code=302)


@router.get("/oc/{answer}/{token}", include_in_schema=False)
async def answer_order(
    answer: OrderAnswer,
    token: OrderToken = Depends(verify_order_token),
    service: ClickService = Depends(get_click_service),
) -> RedirectResponse:
    return RedirectResponse(await service.answer_order(token, answer), status_code=302)
