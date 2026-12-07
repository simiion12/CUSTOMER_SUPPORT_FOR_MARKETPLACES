from src.events.clicks import LinkClickedEvent
from src.services.clicks.repository import ClickRepository


class LinkClickedHandler:
    async def handle(self, event: LinkClickedEvent, repo: ClickRepository) -> None:
        await repo.add_click(event)
