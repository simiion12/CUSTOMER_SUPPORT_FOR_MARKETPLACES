import asyncio
import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context

import structlog

from src.core.exceptions import InvalidUploadError

logger = structlog.get_logger()


async def run_confined(work: Callable[[bytes], bytes], data: bytes) -> bytes:
    """An uploaded file is parsed in a throwaway process, so a hostile one cannot take the service down with it."""
    with ProcessPoolExecutor(1, mp_context=get_context("spawn"), initializer=_confine) as pool:
        try:
            return await asyncio.get_running_loop().run_in_executor(pool, work, data)
        except BrokenProcessPool as exc:
            logger.warning("upload.child_failed", work=work.__name__, size=len(data))
            raise InvalidUploadError("file could not be processed") from exc


def _confine() -> None:
    import resource

    os.environ.clear()
    resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
