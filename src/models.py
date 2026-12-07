from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid7

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, INET, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from src.core.enums import (
    AnswerSource,
    ConversationState,
    ManualKind,
    MessageDirection,
    MessageStatus,
    OrderAnswer,
    OrderStatus,
)

SERVICE_WINDOW = timedelta(hours=24)


class Base(DeclarativeBase):
    pass


class ChatwootAccount(Base):
    __tablename__ = "chatwoot_accounts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    api_token: Mapped[str] = mapped_column(Text)
    agent_id: Mapped[int] = mapped_column(Integer)
    webhook_secret: Mapped[str] = mapped_column(Text)


class Credential(Base):
    """id is SellUp's credential uuid, assigned on enrol, so no default here."""

    __tablename__ = "credentials"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    chatwoot_inbox_id: Mapped[int] = mapped_column(Integer)
    chatwoot_account_id: Mapped[int] = mapped_column(ForeignKey("chatwoot_accounts.id"))
    storefront_url: Mapped[str | None] = mapped_column(String(255))


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    emag_id: Mapped[int] = mapped_column(BigInteger)
    credential_id: Mapped[UUID] = mapped_column(ForeignKey("credentials.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str] = mapped_column(String(20))
    whatsapp_phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    address: Mapped[Address] = relationship(back_populates="customer", uselist=False, passive_deletes=True)
    orders: Mapped[list[Order]] = relationship(back_populates="customer", passive_deletes=True)

    __table_args__ = (
        UniqueConstraint("emag_id", "credential_id", name="uq_customer_emag_credential"),
        Index("ix_customers_sent_phone", text("coalesce(whatsapp_phone, phone)")),
    )


class Address(Base):
    __tablename__ = "addresses"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    country: Mapped[str | None] = mapped_column(String(10))
    suburb: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    street: Mapped[str | None] = mapped_column(String(255))

    customer: Mapped[Customer] = relationship(back_populates="address")

    __table_args__ = (UniqueConstraint("customer_id", name="uq_address_customer"),)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    external_id: Mapped[str] = mapped_column(String(64))
    display_name: Mapped[str | None] = mapped_column(String(64))
    credential_id: Mapped[UUID] = mapped_column(ForeignKey("credentials.id", ondelete="CASCADE"), index=True)
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    order_date: Mapped[datetime] = mapped_column(DateTime)
    country: Mapped[str | None] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, native_enum=False, length=16), server_default="FINALIZED", nullable=False
    )
    needs_confirmation: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    customer: Mapped[Customer] = relationship(back_populates="orders")
    order_products: Mapped[list[OrderProduct]] = relationship(back_populates="order", passive_deletes=True)

    __table_args__ = (
        UniqueConstraint("external_id", "credential_id", name="uq_order_external_credential"),
        Index("ix_order_status", "status"),
    )


class Product(Base):
    __tablename__ = "products"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    credential_id: Mapped[UUID] = mapped_column(ForeignKey("credentials.id", ondelete="CASCADE"), index=True)
    emag_id: Mapped[int] = mapped_column(BigInteger)
    pnk: Mapped[str | None] = mapped_column(String(100))
    part_number: Mapped[str | None] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(500))
    display_name: Mapped[str | None] = mapped_column(String(200))
    review_url: Mapped[str | None] = mapped_column(String(1000))
    image_url: Mapped[str | None] = mapped_column(String(1024))
    url: Mapped[str] = mapped_column(String(1024))
    manual_kind: Mapped[ManualKind | None] = mapped_column(Enum(ManualKind, native_enum=False, length=8))

    order_products: Mapped[list[OrderProduct]] = relationship(back_populates="product", passive_deletes=True)

    __table_args__ = (
        UniqueConstraint("emag_id", "credential_id", name="uq_product_emag_credential"),
        Index("ix_product_pnk", "pnk"),
    )


class OrderProduct(Base):
    __tablename__ = "order_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    sale_price_without_vat_per_unit: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    order: Mapped[Order] = relationship(back_populates="order_products")
    product: Mapped[Product] = relationship(back_populates="order_products")

    __table_args__ = (
        UniqueConstraint("order_id", "product_id", name="uq_order_product"),
        Index("ix_order_product_order_id", "order_id"),
        Index("ix_order_product_product_id", "product_id"),
    )


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(64))
    pnk: Mapped[str] = mapped_column(String(100))
    family_id: Mapped[int | None] = mapped_column(BigInteger)
    offer_id: Mapped[int | None] = mapped_column(BigInteger)
    rating: Mapped[int] = mapped_column(SmallInteger)
    title: Mapped[str | None] = mapped_column(String(500))
    content: Mapped[str | None] = mapped_column(Text)
    author_name: Mapped[str | None] = mapped_column(String(255))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_buyer: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    votes: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("external_id", name="uq_review_external_id"),
        Index("ix_reviews_pnk", "pnk"),
        Index("ix_reviews_family_id", "family_id"),
        Index("ix_reviews_reviewed_at", "reviewed_at"),
    )


class ReviewOrder(Base):
    __tablename__ = "review_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"))
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))

    __table_args__ = (
        UniqueConstraint("review_id", "order_id", name="uq_review_order"),
        Index("ix_review_orders_order_id", "order_id"),
    )


class ReviewCredential(Base):
    __tablename__ = "review_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int] = mapped_column(ForeignKey("reviews.id", ondelete="CASCADE"))
    credential_id: Mapped[UUID] = mapped_column(ForeignKey("credentials.id", ondelete="CASCADE"))
    order_count: Mapped[int] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("review_id", "credential_id", name="uq_review_credential"),
        Index("ix_review_credentials_credential_id", "credential_id"),
    )


class TemplateDispatch(Base):
    __tablename__ = "template_dispatches"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    template_name: Mapped[str] = mapped_column(String(100))
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    to_number: Mapped[str] = mapped_column(String(20))
    chatwoot_conversation_id: Mapped[str | None] = mapped_column(String(100))
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    chatwoot_message_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    button_url: Mapped[str | None] = mapped_column(Text)
    header_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), server_default=MessageStatus.PENDING.value, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    triggered_by_user_id: Mapped[UUID | None] = mapped_column(Uuid)
    sent_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    order: Mapped[Order] = relationship()
    product: Mapped[Product] = relationship()

    __table_args__ = (
        UniqueConstraint("order_id", "stage", name="uq_dispatch_order_stage"),
        Index("ix_msglog_order_id", "order_id"),
        Index("ix_msglog_template_name", "template_name"),
        Index("ix_msglog_status_updated", "status", "updated_at"),
        Index("ix_dispatch_conversation_id", "conversation_id"),
    )


class LinkClick(Base):
    __tablename__ = "link_clicks"

    id: Mapped[int] = mapped_column(primary_key=True)
    dispatch_id: Mapped[int] = mapped_column(
        ForeignKey("template_dispatches.id", ondelete="CASCADE"), index=True, nullable=False
    )
    clicked_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True)
    dispatch_id: Mapped[int] = mapped_column(ForeignKey("template_dispatches.id", ondelete="CASCADE"))
    answer: Mapped[OrderAnswer] = mapped_column(Enum(OrderAnswer, native_enum=False, length=16))
    source: Mapped[AnswerSource] = mapped_column(Enum(AnswerSource, native_enum=False, length=16))
    agent_user_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    changed_to: Mapped[OrderAnswer | None] = mapped_column(Enum(OrderAnswer, native_enum=False, length=16))
    changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DispatchRun(Base):
    __tablename__ = "dispatch_runs"

    run_date: Mapped[date] = mapped_column(Date, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    enqueued: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"), nullable=False)


class MessageTemplate(Base):
    __tablename__ = "message_templates"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    credential_id: Mapped[UUID] = mapped_column(ForeignKey("credentials.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(32))
    language: Mapped[str] = mapped_column(String(8), server_default="ro")
    body: Mapped[str] = mapped_column(Text)
    button_param: Mapped[str | None] = mapped_column(String(100))
    button_text: Mapped[str | None] = mapped_column(String(25))
    button_url: Mapped[str | None] = mapped_column(String(1000))
    second_button_text: Mapped[str | None] = mapped_column(String(25))
    second_button_url: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (UniqueConstraint("credential_id", "name", name="uq_template_credential_name"),)

    def render(self, **kwargs: str) -> str:
        text_ = self.body
        for key, value in kwargs.items():
            text_ = text_.replace(f"{{{{{key}}}}}", value)
        return text_


class MessageRule(Base):
    __tablename__ = "message_rules"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    credential_id: Mapped[UUID] = mapped_column(ForeignKey("credentials.id", ondelete="CASCADE"), index=True)
    name: Mapped[str | None] = mapped_column(String(100))
    stage: Mapped[str] = mapped_column(String(32))
    template_id: Mapped[UUID] = mapped_column(ForeignKey("message_templates.id", ondelete="RESTRICT"))
    media_url: Mapped[str | None] = mapped_column(String(1000))
    body_params: Mapped[list[str]] = mapped_column(ARRAY(Text))
    delivery: Mapped[str] = mapped_column(String(16), server_default="scheduled")
    day_offset: Mapped[int] = mapped_column(Integer)
    allowed_weekdays: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger), server_default=text("'{0,1,2,3,4,5,6}'"))
    enforce_send_window: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    all_products: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    template: Mapped[MessageTemplate] = relationship(lazy="joined")
    products: Mapped[list[MessageRuleProduct]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        Index(
            "uq_message_rule_credential_stage_all_products",
            "credential_id",
            "stage",
            unique=True,
            postgresql_where=text("enabled AND all_products"),
        ),
        CheckConstraint("delivery IN ('scheduled', 'manual')", name="ck_message_rule_delivery"),
    )

    @property
    def product_ids(self) -> list[UUID]:
        return sorted(link.product_id for link in self.products)

    def is_allowed_weekday(self, now: datetime) -> bool:
        return now.weekday() in self.allowed_weekdays


class MessageRuleProduct(Base):
    __tablename__ = "message_rule_products"

    message_rule_id: Mapped[UUID] = mapped_column(ForeignKey("message_rules.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)


class DeadLetterJob(Base):
    __tablename__ = "dead_letter_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_name: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict] = mapped_column(JSONB)
    error: Mapped[str] = mapped_column(Text)
    traceback: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer)
    failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    retried_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        Index(
            "ix_conversations_needs_response",
            "last_inbound_at",
            postgresql_where=text(f"status = '{ConversationState.NEEDS_RESPONSE}'"),
        ),
        Index("ix_conversations_inbox_phone", "chatwoot_inbox_id", "phone"),
        UniqueConstraint("chatwoot_account_id", "chatwoot_id", name="uq_conversation_account_chatwoot"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    chatwoot_account_id: Mapped[int] = mapped_column(ForeignKey("chatwoot_accounts.id"))
    chatwoot_id: Mapped[int] = mapped_column(Integer)
    meta_conversation_id: Mapped[str | None] = mapped_column(String(100), index=True)
    chatwoot_inbox_id: Mapped[int | None] = mapped_column(Integer)
    chatwoot_contact_id: Mapped[int | None] = mapped_column(Integer)
    phone: Mapped[str | None] = mapped_column(String(20))
    customer_id: Mapped[UUID | None] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(
        String(20), server_default=ConversationState.AWAITING_CUSTOMER.value, nullable=False
    )
    additional_attributes: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    customer: Mapped[Customer | None] = relationship()
    order: Mapped[Order | None] = relationship()
    messages: Mapped[list[Message]] = relationship(back_populates="conversation", passive_deletes=True)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    chatwoot_id: Mapped[int] = mapped_column(Integer, unique=True)
    external_id: Mapped[str | None] = mapped_column(String(200), index=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    direction: Mapped[str] = mapped_column(String(20))
    content: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str | None] = mapped_column(String(50))
    content_attributes: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    is_private: Mapped[bool] = mapped_column(server_default=text("false"))
    sent_by_user_id: Mapped[UUID | None] = mapped_column(Uuid)
    status: Mapped[str | None] = mapped_column(String(20))
    chatwoot_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    attachments: Mapped[list[MessageAttachment]] = relationship(back_populates="message", passive_deletes=True)

    __table_args__ = (
        Index("ix_message_conv_created", "conversation_id", "chatwoot_created_at"),
        Index(
            "ix_message_conv_incoming",
            "conversation_id",
            "direction",
            postgresql_where=text(f"direction = '{MessageDirection.INCOMING}'"),
        ),
    )


class MessageAttachment(Base):
    __tablename__ = "message_attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    chatwoot_attachment_id: Mapped[int] = mapped_column(Integer, unique=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    file_type: Mapped[str] = mapped_column(String(20))
    content_type: Mapped[str] = mapped_column(String(100))
    extension: Mapped[str | None] = mapped_column(String(10))
    file_size: Mapped[int] = mapped_column(Integer)
    chatwoot_data_url: Mapped[str] = mapped_column(Text)
    chatwoot_thumb_url: Mapped[str | None] = mapped_column(Text)
    storage_path: Mapped[str | None] = mapped_column(Text)
    storage_sha256: Mapped[str | None] = mapped_column(String(64))
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    message: Mapped[Message] = relationship(back_populates="attachments")

    __table_args__ = (
        Index(
            "ix_message_attachments_pending",
            "id",
            postgresql_where=text("storage_path IS NULL"),
        ),
    )


class CallList(Base):
    __tablename__ = "call_lists"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    credential_id: Mapped[UUID] = mapped_column(ForeignKey("credentials.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    deadline: Mapped[date | None] = mapped_column(Date)
    assigned_user_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(Uuid), server_default=text("'{}'")
    )  # START_SELL_BACK users.id
    created_by_user_id: Mapped[UUID] = mapped_column(Uuid)  # START_SELL_BACK users.id
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_call_list_credential_closed", "credential_id", "closed_at"),)


class CallListOrder(Base):
    __tablename__ = "call_list_orders"

    call_list_id: Mapped[UUID] = mapped_column(ForeignKey("call_lists.id", ondelete="CASCADE"), primary_key=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True, index=True)


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    call_list_id: Mapped[UUID | None] = mapped_column(ForeignKey("call_lists.id", ondelete="SET NULL"))
    agent_user_id: Mapped[UUID] = mapped_column(Uuid)  # START_SELL_BACK users.id
    purpose: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(32))
    review_intent: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by_user_id: Mapped[UUID | None] = mapped_column(Uuid)  # START_SELL_BACK users.id


class VoucherPromise(Base):
    __tablename__ = "voucher_promises"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3))
    email: Mapped[str] = mapped_column(String(255))
    promised_by_user_id: Mapped[UUID] = mapped_column(Uuid)  # START_SELL_BACK users.id
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by_user_id: Mapped[UUID | None] = mapped_column(Uuid)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issued_by_user_id: Mapped[UUID | None] = mapped_column(Uuid)
