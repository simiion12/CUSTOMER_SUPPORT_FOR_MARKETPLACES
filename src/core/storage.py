from abc import abstractmethod
from typing import Protocol


class FileStorage(Protocol):
    """Services publish files through this, so they stay independent of the provider that hosts them."""

    @abstractmethod
    async def put(self, key: str, data: bytes, *, content_type: str, cache_control: str) -> str: ...

    @abstractmethod
    async def delete(self, key: str) -> None: ...

    @abstractmethod
    async def invalidate(self, *keys: str) -> None: ...
