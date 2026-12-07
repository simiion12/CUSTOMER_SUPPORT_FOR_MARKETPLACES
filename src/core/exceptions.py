from arq import Retry


class AppError(Exception):
    default_message: str = "An unexpected error occurred"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        Exception.__init__(self, self.message)


class RetryableError(Retry):
    def __init__(self, *, retry_after: int | None = None) -> None:
        Retry.__init__(self, defer=retry_after)
        self.retry_after = retry_after


class NotFoundError(AppError):
    default_message = "Resource not found"


class ConflictError(AppError):
    default_message = "Resource state conflicts with the request"


class MessageRuleNotFoundError(NotFoundError):
    default_message = "Message rule vanished between enqueue and send"


class InvalidUploadError(AppError):
    default_message = "The uploaded file is not acceptable"


class ServiceWindowClosedError(AppError):
    default_message = "Outside the 24h service window — a template is required to reach this customer."


class InvalidClickTokenError(AppError):
    default_message = "Click token is malformed or forged"


class DuplicateSendError(AppError):
    default_message = "A send with this idempotency key is already in progress."


class AlreadySentError(AppError):
    default_message = "This message was already sent, or is being sent, for the order."


class MainApiRejectedError(AppError):
    default_message = "Main API rejected the request"

    def __init__(self, message: str | None = None, *, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class MainApiUnavailableError(AppError):
    default_message = "Main API is unavailable"


class MainApiSignatureError(AppError):
    default_message = "Main API refused this service's signature"


class ChatwootError(AppError):
    default_message = "Chatwoot operation failed"


class ChatwootApiError(ChatwootError):
    default_message = "Chatwoot API call failed"

    def __init__(self, message: str | None = None, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RetryableChatwootApiError(ChatwootApiError, RetryableError):
    def __init__(
        self,
        message: str | None = None,
        *,
        status_code: int | None = None,
        retry_after: int | None = None,
    ) -> None:
        ChatwootApiError.__init__(self, message, status_code=status_code)
        RetryableError.__init__(self, retry_after=retry_after)


class PermanentChatwootApiError(ChatwootApiError):
    pass


class SearchRefNotAcceptedError(AppError):
    default_message = "search_ids carries a kind this view does not filter on"
