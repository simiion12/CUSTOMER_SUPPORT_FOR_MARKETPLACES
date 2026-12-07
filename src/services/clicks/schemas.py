from dataclasses import dataclass

from src.core.config import settings
from src.core.signing import url_signature


@dataclass(frozen=True)
class ClickToken:
    dispatch_id: int
    pnk: str

    def sign(self) -> str:
        payload = f"{self.dispatch_id}.{self.pnk}"
        return f"{payload}.{url_signature(settings.click_token_secret, payload)}"


@dataclass(frozen=True)
class OrderToken:
    dispatch_id: int
    storefront: str

    def sign(self) -> str:
        """The purpose prefix keeps an order token and a ClickToken from ever verifying as each other."""
        payload = f"{self.dispatch_id}.{self.storefront}"
        return f"{payload}.{url_signature(settings.click_token_secret, f'order:{payload}')}"
