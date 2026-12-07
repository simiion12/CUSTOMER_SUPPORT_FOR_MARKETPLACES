from enum import Enum, StrEnum


class OrderStatus(int, Enum):
    CANCELLED = 0
    NEW = 1
    IN_PROGRESS = 2
    PREPARED = 3
    FINALIZED = 4
    RETURNED = 5

    @classmethod
    def from_emag(cls, emag_status: int) -> OrderStatus:
        mapping = {
            0: cls.CANCELLED,
            1: cls.NEW,
            2: cls.IN_PROGRESS,
            3: cls.PREPARED,
            4: cls.FINALIZED,
            5: cls.RETURNED,
        }
        return mapping.get(emag_status, cls.NEW)


class MessageStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"


class MessageDirection(StrEnum):
    INCOMING = "incoming"
    OUTGOING = "outgoing"
    TEMPLATE = "template"

    @classmethod
    def from_chatwoot(cls, code: int) -> MessageDirection:
        return {0: cls.INCOMING, 1: cls.OUTGOING, 3: cls.TEMPLATE}[code]


class TemplateStage(StrEnum):
    POST_ORDER = "post_order"
    ORDER_CONFIRMATION = "order_confirmation"
    REVIEW_REQUEST = "review_request"
    CALL_FOLLOWUP = "call_followup"
    UNHAPPY = "unhappy"


class Delivery(StrEnum):
    SCHEDULED = "scheduled"
    MANUAL = "manual"


class ManualKind(StrEnum):
    PDF = "pdf"
    HTML = "html"


class ConversationState(StrEnum):
    NEEDS_RESPONSE = "needs_response"
    MISSED = "missed"
    AWAITING_CUSTOMER = "awaiting_customer"
    SNOOZED = "snoozed"
    RESOLVED = "resolved"


class ConversationOrder(StrEnum):
    WAITING = "waiting"
    NEWEST = "newest"
    OLDEST = "oldest"


class Permission(StrEnum):
    SUPPORT_READ = "support:read"
    SUPPORT_WRITE = "support:write"
    SUPPORT_MANAGE = "support:manage"
    CALLS_READ = "calls:read"
    CALLS_WRITE = "calls:write"


class CallState(StrEnum):
    TO_CALL = "to_call"
    CALL_BACK = "call_back"
    UNHAPPY = "unhappy"
    DONE = "done"
    GAVE_UP = "gave_up"


class CallListFlag(StrEnum):
    NEEDS_RESPONSE = "needs_response"
    MISSED = "missed"
    VOUCHER = "voucher"
    CALL_FOLLOWUP = "call_followup"


class CallListOrderSort(StrEnum):
    ORDER = "order"
    WAITING = "waiting"
    LAST_CALL = "last_call"


class CallOutcome(StrEnum):
    SATISFIED = "satisfied"
    UNREACHABLE = "unreachable"
    NOT_USED_YET = "not_used_yet"
    UNHAPPY = "unhappy"
    GIFT = "gift"
    OTHER = "other"


class CallPurpose(StrEnum):
    REVIEW = "review"
    CONFIRMATION = "confirmation"


class ConfirmationPhase(StrEnum):
    WAITING = "waiting"
    DUE = "due"
    ALL = "all"


class OrderAnswer(StrEnum):
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class AnswerSource(StrEnum):
    CUSTOMER = "customer"
    AGENT = "agent"


class ReviewIntent(StrEnum):
    WILL_REVIEW = "will_review"
    REFUSES = "refuses"


class SearchRefKind(StrEnum):
    CONVERSATION = "conversation"
    ORDER = "order"
    PRODUCT = "product"
    CALL_LIST = "call_list"
    AGENT = "agent"


class StatisticsGroupBy(StrEnum):
    PRODUCT = "product"
    AGENT = "agent"
    CALL_LIST = "call_list"


class CallMetric(StrEnum):
    CALLED = "called"
    REACHED = "reached"
    SATISFIED = "satisfied"
    SATISFIED_RATE = "satisfied_rate"
    WILL_REVIEW = "will_review"
    TAPS = "taps"
    REVIEWS = "reviews"
    CALLED_REVIEW_RATE = "called_review_rate"
    TAPPED_REVIEW_RATE = "tapped_review_rate"
    LOW_RATINGS = "low_ratings"
    GIFT = "gift"
    NOT_USED_YET = "not_used_yet"
    OTHER = "other"
    UNHAPPY = "unhappy"


class CallNoteSort(StrEnum):
    CALLED_AT = "called_at"


class MetricOperator(StrEnum):
    EQ = "eq"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"


class SortOrder(StrEnum):
    ASC = "asc"
    DESC = "desc"


class IntegrationMode(StrEnum):
    LIVE = "live"
    FAKE = "fake"
