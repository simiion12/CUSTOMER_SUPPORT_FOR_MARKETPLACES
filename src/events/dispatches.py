from typing import Literal

from src.events.base import Event


class DispatchRetryEvent(Event):
    event: Literal["dispatch_retry"] = "dispatch_retry"
    dispatch_id: int
    attempt: int
