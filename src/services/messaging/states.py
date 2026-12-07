from abc import abstractmethod
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol

from src.core.enums import MessageStatus
from src.core.exceptions import AlreadySentError
from src.models import TemplateDispatch

type Reconcile = Callable[[TemplateDispatch], Awaitable[None]]


class DispatchState(Protocol):
    """Sends, resends and delivery verdicts ask the dispatch's status what it allows, so the rules live in one place."""

    claimable: bool

    @abstractmethod
    async def before_resend(self, dispatch: TemplateDispatch, reconcile: Reconcile) -> None: ...

    @abstractmethod
    def after_verdict(self, verdict: MessageStatus) -> MessageStatus | None: ...


class PendingState(DispatchState):
    """A send without a verdict may still land, so it is left alone while in flight and checked with Chatwoot after."""

    IN_FLIGHT = timedelta(minutes=10)
    claimable = False

    async def before_resend(self, dispatch: TemplateDispatch, reconcile: Reconcile) -> None:
        if dispatch.updated_at > datetime.now(UTC).replace(tzinfo=None) - self.IN_FLIGHT:
            raise AlreadySentError
        await reconcile(dispatch)

    def after_verdict(self, verdict: MessageStatus) -> MessageStatus | None:
        return None


class SentState(DispatchState):
    """Meta can still fail a message Chatwoot accepted, so a sent dispatch is only resent once Chatwoot disowns it."""

    claimable = False

    async def before_resend(self, dispatch: TemplateDispatch, reconcile: Reconcile) -> None:
        await reconcile(dispatch)

    def after_verdict(self, verdict: MessageStatus) -> MessageStatus | None:
        return verdict if verdict == MessageStatus.FAILED else None


class FailedState(DispatchState):
    """Nothing went out, so a new send may take the row over, and a late wamid proves it went out after all."""

    claimable = True

    async def before_resend(self, dispatch: TemplateDispatch, reconcile: Reconcile) -> None:
        return None

    def after_verdict(self, verdict: MessageStatus) -> MessageStatus | None:
        return verdict if verdict == MessageStatus.SENT else None


class SkippedState(DispatchState):
    """A skipped stage was never meant to go out, so no send may take it over and no verdict may flip it."""

    claimable = False

    async def before_resend(self, dispatch: TemplateDispatch, reconcile: Reconcile) -> None:
        return None

    def after_verdict(self, verdict: MessageStatus) -> MessageStatus | None:
        return None


DISPATCH_STATES: dict[MessageStatus, DispatchState] = {
    MessageStatus.PENDING: PendingState(),
    MessageStatus.SENT: SentState(),
    MessageStatus.FAILED: FailedState(),
    MessageStatus.SKIPPED: SkippedState(),
}
