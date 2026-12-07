import traceback as tb
from contextlib import asynccontextmanager
from typing import Any

from arq import Retry

from src.models import DeadLetterJob


@asynccontextmanager
async def dead_letter_on_failure(ctx: dict[str, Any], job_name: str, payload: dict[str, Any]):
    try:
        yield
    except Exception as exc:
        if not isinstance(exc, Retry) or ctx["job_try"] >= ctx["max_tries"]:
            async with ctx["session_factory"]() as session:
                session.add(
                    DeadLetterJob(
                        job_name=job_name,
                        payload=payload,
                        error=str(exc),
                        traceback=tb.format_exc(),
                        attempts=ctx["job_try"],
                    )
                )
                await session.commit()
        raise
