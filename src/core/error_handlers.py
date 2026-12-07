import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.exc import DataError, IntegrityError

from src.core.exceptions import (
    AlreadySentError,
    ConflictError,
    DuplicateSendError,
    InvalidClickTokenError,
    InvalidUploadError,
    MainApiRejectedError,
    MainApiSignatureError,
    MainApiUnavailableError,
    NotFoundError,
    PermanentChatwootApiError,
    RetryableChatwootApiError,
    SearchRefNotAcceptedError,
    ServiceWindowClosedError,
)

logger = structlog.get_logger()


async def db_conflict_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.error("db.conflict", exc_info=exc)
    return JSONResponse(status_code=409, content={"detail": "Data conflict"})


def _status_handler(status_code: int):
    async def handler(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status_code, content={"detail": str(exc)})

    return handler


async def invalid_click_token_handler(_: Request, __: InvalidClickTokenError) -> RedirectResponse:
    """The customer tapped a link; land them on eMAG instead of an error page."""
    fallback_url = "https://www.emag.ro"
    return RedirectResponse(fallback_url, status_code=302)


async def main_api_rejected_handler(_: Request, exc: MainApiRejectedError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(IntegrityError, db_conflict_handler)
    app.add_exception_handler(DataError, db_conflict_handler)
    app.add_exception_handler(NotFoundError, _status_handler(404))
    app.add_exception_handler(MainApiRejectedError, main_api_rejected_handler)
    app.add_exception_handler(MainApiSignatureError, _status_handler(502))
    app.add_exception_handler(MainApiUnavailableError, _status_handler(503))
    app.add_exception_handler(InvalidClickTokenError, invalid_click_token_handler)
    app.add_exception_handler(ServiceWindowClosedError, _status_handler(422))
    app.add_exception_handler(InvalidUploadError, _status_handler(422))
    app.add_exception_handler(SearchRefNotAcceptedError, _status_handler(400))
    app.add_exception_handler(ConflictError, _status_handler(409))
    app.add_exception_handler(DuplicateSendError, _status_handler(409))
    app.add_exception_handler(AlreadySentError, _status_handler(409))
    app.add_exception_handler(RetryableChatwootApiError, _status_handler(503))
    app.add_exception_handler(PermanentChatwootApiError, _status_handler(502))
