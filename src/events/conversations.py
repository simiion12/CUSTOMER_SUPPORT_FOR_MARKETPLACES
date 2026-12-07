from typing import Literal

from src.events.base import Event


class WindowClosingEvent(Event):
    event: Literal["window_closing"] = "window_closing"
    conversation_id: int
    message_id: int
