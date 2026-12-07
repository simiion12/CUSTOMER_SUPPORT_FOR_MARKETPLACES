"""initial schema

Revision ID: 3de4425d982f
Revises:
Create Date: 2026-12-07 12:03:32.520745

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "3de4425d982f"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Constraint and sequence names match the existing databases, so a later revision applies the same on both."""
    op.create_table(
        "chatwoot_accounts",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("api_token", sa.Text(), nullable=False),
        sa.Column("agent_id", sa.Integer(), nullable=False),
        sa.Column("webhook_secret", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "dead_letter_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_name", sa.String(length=100), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("traceback", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("failed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("retried_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "dispatch_runs",
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("started_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column(
            "enqueued", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.PrimaryKeyConstraint("run_date"),
    )
    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(length=64), nullable=False),
        sa.Column("pnk", sa.String(length=100), nullable=False),
        sa.Column("family_id", sa.BigInteger(), nullable=True),
        sa.Column("offer_id", sa.BigInteger(), nullable=True),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("author_name", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("modified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_buyer", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("votes", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("external_id", name="uq_review_external_id"),
    )
    op.create_index("ix_reviews_family_id", "reviews", ["family_id"], unique=False)
    op.create_index("ix_reviews_pnk", "reviews", ["pnk"], unique=False)
    op.create_index("ix_reviews_reviewed_at", "reviews", ["reviewed_at"], unique=False)
    op.create_table(
        "credentials",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("chatwoot_inbox_id", sa.Integer(), nullable=False),
        sa.Column("chatwoot_account_id", sa.Integer(), nullable=False),
        sa.Column("storefront_url", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["chatwoot_account_id"], ["chatwoot_accounts.id"], name="fk_credentials_chatwoot_account_id"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "call_lists",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("assigned_user_ids", postgresql.ARRAY(sa.Uuid()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["credential_id"], ["credentials.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_call_list_credential_closed", "call_lists", ["credential_id", "closed_at"], unique=False)
    op.create_index(op.f("ix_call_lists_credential_id"), "call_lists", ["credential_id"], unique=False)
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("emag_id", sa.BigInteger(), nullable=False),
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("whatsapp_phone", sa.String(length=20), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["credential_id"], ["credentials.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("emag_id", "credential_id", name="uq_customer_emag_credential"),
    )
    op.create_index(op.f("ix_customers_credential_id"), "customers", ["credential_id"], unique=False)
    op.create_index(
        "ix_customers_sent_phone", "customers", [sa.literal_column("coalesce(whatsapp_phone, phone)")], unique=False
    )
    op.create_table(
        "message_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("language", sa.String(length=8), server_default="ro", nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("button_param", sa.String(length=100), nullable=True),
        sa.Column("button_text", sa.String(length=25), nullable=True),
        sa.Column("button_url", sa.String(length=1000), nullable=True),
        sa.Column("second_button_text", sa.String(length=25), nullable=True),
        sa.Column("second_button_url", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["credential_id"], ["credentials.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("credential_id", "name", name="uq_template_credential_name"),
    )
    op.create_index(op.f("ix_message_templates_credential_id"), "message_templates", ["credential_id"], unique=False)
    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("emag_id", sa.BigInteger(), nullable=False),
        sa.Column("pnk", sa.String(length=100), nullable=True),
        sa.Column("part_number", sa.String(length=100), nullable=True),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column("review_url", sa.String(length=1000), nullable=True),
        sa.Column("image_url", sa.String(length=1024), nullable=True),
        sa.Column("url", sa.String(length=1024), nullable=False),
        sa.Column("manual_kind", sa.Enum("PDF", "HTML", name="manualkind", native_enum=False, length=8), nullable=True),
        sa.ForeignKeyConstraint(["credential_id"], ["credentials.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("emag_id", "credential_id", name="uq_product_emag_credential"),
    )
    op.create_index("ix_product_pnk", "products", ["pnk"], unique=False)
    op.create_index(op.f("ix_products_credential_id"), "products", ["credential_id"], unique=False)
    op.create_table(
        "review_credentials",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("review_id", sa.Integer(), nullable=False),
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("order_count", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["credential_id"], ["credentials.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["review_id"], ["reviews.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("review_id", "credential_id", name="uq_review_credential"),
    )
    op.create_index("ix_review_credentials_credential_id", "review_credentials", ["credential_id"], unique=False)
    op.create_table(
        "addresses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("country", sa.String(length=10), nullable=True),
        sa.Column("suburb", sa.String(length=100), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("street", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("customer_id", name="uq_address_customer"),
    )
    op.create_table(
        "message_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=True),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("template_id", sa.Uuid(), nullable=False),
        sa.Column("media_url", sa.String(length=1000), nullable=True),
        sa.Column("body_params", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("delivery", sa.String(length=16), server_default="scheduled", nullable=False),
        sa.Column("day_offset", sa.Integer(), nullable=False),
        sa.Column(
            "allowed_weekdays",
            postgresql.ARRAY(sa.SmallInteger()),
            server_default=sa.text("'{0,1,2,3,4,5,6}'"),
            nullable=False,
        ),
        sa.Column("enforce_send_window", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("all_products", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("delivery IN ('scheduled', 'manual')", name="ck_message_rule_delivery"),
        sa.ForeignKeyConstraint(["credential_id"], ["credentials.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["template_id"], ["message_templates.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_message_rules_credential_id"), "message_rules", ["credential_id"], unique=False)
    op.create_index(
        "uq_message_rule_credential_stage_all_products",
        "message_rules",
        ["credential_id", "stage"],
        unique=True,
        postgresql_where=sa.text("enabled AND all_products"),
    )
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=64), nullable=True),
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("order_date", sa.DateTime(), nullable=False),
        sa.Column("country", sa.String(length=10), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "CANCELLED",
                "NEW",
                "IN_PROGRESS",
                "PREPARED",
                "FINALIZED",
                "RETURNED",
                name="orderstatus",
                native_enum=False,
                length=16,
            ),
            server_default="FINALIZED",
            nullable=False,
        ),
        sa.Column("needs_confirmation", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["credential_id"], ["credentials.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("external_id", "credential_id", name="uq_order_external_credential"),
    )
    op.create_index("ix_order_status", "orders", ["status"], unique=False)
    op.create_index(op.f("ix_orders_credential_id"), "orders", ["credential_id"], unique=False)
    op.create_table(
        "call_list_orders",
        sa.Column("call_list_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["call_list_id"], ["call_lists.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("call_list_id", "order_id"),
    )
    op.create_index(op.f("ix_call_list_orders_order_id"), "call_list_orders", ["order_id"], unique=False)
    op.create_table(
        "calls",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("call_list_id", sa.Uuid(), nullable=True),
        sa.Column("agent_user_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("review_intent", sa.String(length=32), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("called_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by_user_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["call_list_id"], ["call_lists.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_calls_order_id"), "calls", ["order_id"], unique=False)
    op.create_table(
        "conversations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chatwoot_account_id", sa.Integer(), nullable=False),
        sa.Column("chatwoot_id", sa.Integer(), nullable=False),
        sa.Column("meta_conversation_id", sa.String(length=100), nullable=True),
        sa.Column("chatwoot_inbox_id", sa.Integer(), nullable=True),
        sa.Column("chatwoot_contact_id", sa.Integer(), nullable=True),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("customer_id", sa.Uuid(), nullable=True),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="awaiting_customer", nullable=False),
        sa.Column(
            "additional_attributes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["chatwoot_account_id"], ["chatwoot_accounts.id"], name="fk_conversations_chatwoot_account_id"
        ),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["order_id"], ["orders.id"], name="fk_conversations_order_id_orders", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chatwoot_account_id", "chatwoot_id", name="uq_conversation_account_chatwoot"),
    )
    op.create_index(op.f("ix_conversations_customer_id"), "conversations", ["customer_id"], unique=False)
    op.create_index("ix_conversations_inbox_phone", "conversations", ["chatwoot_inbox_id", "phone"], unique=False)
    op.create_index(op.f("ix_conversations_last_inbound_at"), "conversations", ["last_inbound_at"], unique=False)
    op.create_index(
        op.f("ix_conversations_meta_conversation_id"), "conversations", ["meta_conversation_id"], unique=False
    )
    op.create_index(
        "ix_conversations_needs_response",
        "conversations",
        ["last_inbound_at"],
        unique=False,
        postgresql_where=sa.text("status = 'needs_response'"),
    )
    op.create_index(op.f("ix_conversations_order_id"), "conversations", ["order_id"], unique=False)
    op.create_table(
        "message_rule_products",
        sa.Column("message_rule_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["message_rule_id"], ["message_rules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("message_rule_id", "product_id"),
    )
    op.create_table(
        "order_products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("sale_price_without_vat_per_unit", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id", "product_id", name="uq_order_product"),
    )
    op.create_index("ix_order_product_order_id", "order_products", ["order_id"], unique=False)
    op.create_index("ix_order_product_product_id", "order_products", ["product_id"], unique=False)
    op.create_table(
        "review_orders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("review_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["review_id"], ["reviews.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("review_id", "order_id", name="uq_review_order"),
    )
    op.create_index("ix_review_orders_order_id", "review_orders", ["order_id"], unique=False)
    op.create_table(
        "voucher_promises",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("promised_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_by_user_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id"),
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chatwoot_id", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(length=200), nullable=True),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("direction", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("content_type", sa.String(length=50), nullable=True),
        sa.Column(
            "content_attributes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("is_private", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("sent_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=True),
        sa.Column("chatwoot_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chatwoot_id"),
    )
    op.create_index("ix_message_conv_created", "messages", ["conversation_id", "chatwoot_created_at"], unique=False)
    op.create_index(
        "ix_message_conv_incoming",
        "messages",
        ["conversation_id", "direction"],
        unique=False,
        postgresql_where=sa.text("direction = 'incoming'"),
    )
    op.create_index(op.f("ix_messages_external_id"), "messages", ["external_id"], unique=False)
    op.execute("CREATE SEQUENCE message_logs_id_seq AS integer")
    op.create_table(
        "template_dispatches",
        sa.Column(
            "id", sa.Integer(), server_default=sa.text("nextval('message_logs_id_seq'::regclass)"), nullable=False
        ),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("template_name", sa.String(length=100), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("to_number", sa.String(length=20), nullable=False),
        sa.Column("chatwoot_conversation_id", sa.String(length=100), nullable=True),
        sa.Column("conversation_id", sa.Integer(), nullable=True),
        sa.Column("chatwoot_message_id", sa.BigInteger(), nullable=True),
        sa.Column("button_url", sa.Text(), nullable=True),
        sa.Column("header_url", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("triggered_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], name="message_logs_order_id_fkey", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], name="message_logs_product_id_fkey", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="message_logs_pkey"),
        sa.UniqueConstraint("order_id", "stage", name="uq_dispatch_order_stage"),
    )
    op.execute("ALTER SEQUENCE message_logs_id_seq OWNED BY template_dispatches.id")
    op.create_index("ix_dispatch_conversation_id", "template_dispatches", ["conversation_id"], unique=False)
    op.create_index("ix_msglog_order_id", "template_dispatches", ["order_id"], unique=False)
    op.create_index("ix_msglog_status_updated", "template_dispatches", ["status", "updated_at"], unique=False)
    op.create_index("ix_msglog_template_name", "template_dispatches", ["template_name"], unique=False)
    op.create_index(
        op.f("ix_template_dispatches_chatwoot_message_id"), "template_dispatches", ["chatwoot_message_id"], unique=False
    )
    op.create_table(
        "link_clicks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dispatch_id", sa.Integer(), nullable=False),
        sa.Column("clicked_at", sa.DateTime(), nullable=False),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["dispatch_id"], ["template_dispatches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_link_clicks_dispatch_id"), "link_clicks", ["dispatch_id"], unique=False)
    op.create_table(
        "message_attachments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chatwoot_attachment_id", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("file_type", sa.String(length=20), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("extension", sa.String(length=10), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("chatwoot_data_url", sa.Text(), nullable=False),
        sa.Column("chatwoot_thumb_url", sa.Text(), nullable=True),
        sa.Column("storage_path", sa.Text(), nullable=True),
        sa.Column("storage_sha256", sa.String(length=64), nullable=True),
        sa.Column("downloaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chatwoot_attachment_id", name="uq_message_attachments_chatwoot_id"),
    )
    op.create_index(op.f("ix_message_attachments_message_id"), "message_attachments", ["message_id"], unique=False)
    op.create_index(
        "ix_message_attachments_pending",
        "message_attachments",
        ["id"],
        unique=False,
        postgresql_where=sa.text("storage_path IS NULL"),
    )
    op.create_table(
        "order_confirmations",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("dispatch_id", sa.Integer(), nullable=False),
        sa.Column(
            "answer",
            sa.Enum("CONFIRMED", "CANCELLED", name="orderanswer", native_enum=False, length=16),
            nullable=False,
        ),
        sa.Column(
            "source", sa.Enum("CUSTOMER", "AGENT", name="answersource", native_enum=False, length=16), nullable=False
        ),
        sa.Column("agent_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column(
            "changed_to",
            sa.Enum("CONFIRMED", "CANCELLED", name="orderanswer", native_enum=False, length=16),
            nullable=True,
        ),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["dispatch_id"], ["template_dispatches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("order_id"),
    )
    not_null_names = {
        ("call_lists", "id"): "call_lists_public_id_not_null",
        ("call_lists", "credential_id"): "call_lists_credential_uuid_not_null",
        ("credentials", "id"): "credentials_public_id_not_null",
        ("customers", "credential_id"): "customers_credential_uuid_not_null",
        ("template_dispatches", "id"): "message_logs_id_not_null",
        ("template_dispatches", "order_id"): "message_logs_order_id_not_null",
        ("template_dispatches", "product_id"): "message_logs_product_id_not_null",
        ("template_dispatches", "template_name"): "message_logs_template_name_not_null",
        ("template_dispatches", "to_number"): "message_logs_to_number_not_null",
        ("template_dispatches", "sent_at"): "message_logs_sent_at_not_null",
        ("template_dispatches", "status"): "message_logs_status_not_null",
        ("template_dispatches", "attempts"): "message_logs_attempts_not_null",
        ("template_dispatches", "updated_at"): "message_logs_updated_at_not_null",
        ("message_rule_products", "message_rule_id"): "automation_products_automation_id_not_null",
        ("message_rule_products", "product_id"): "automation_products_product_id_not_null",
        ("message_rules", "id"): "automations_id_not_null",
        ("message_rules", "stage"): "automations_stage_not_null",
        ("message_rules", "template_id"): "automations_template_id_not_null",
        ("message_rules", "day_offset"): "automations_day_offset_not_null",
        ("message_rules", "allowed_weekdays"): "automations_allowed_weekdays_not_null",
        ("message_rules", "enforce_send_window"): "automations_enforce_send_window_not_null",
        ("message_rules", "enabled"): "automations_enabled_not_null",
        ("message_rules", "all_products"): "automations_all_products_not_null",
        ("message_rules", "created_at"): "automations_created_at_not_null",
        ("message_rules", "updated_at"): "automations_updated_at_not_null",
        ("message_rules", "credential_id"): "message_rules_credential_uuid_not_null",
        ("message_templates", "credential_id"): "message_templates_credential_uuid_not_null",
        ("orders", "external_id"): "orders_emag_id_not_null",
        ("orders", "credential_id"): "orders_credential_uuid_not_null",
        ("products", "credential_id"): "products_credential_uuid_not_null",
        ("review_credentials", "credential_id"): "review_credentials_credential_uuid_not_null",
    }
    for (table, column), name in not_null_names.items():
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {table}_{column}_not_null TO {name}")


def downgrade() -> None:
    op.drop_table("order_confirmations")
    op.drop_index(
        "ix_message_attachments_pending",
        table_name="message_attachments",
        postgresql_where=sa.text("storage_path IS NULL"),
    )
    op.drop_index(op.f("ix_message_attachments_message_id"), table_name="message_attachments")
    op.drop_table("message_attachments")
    op.drop_index(op.f("ix_link_clicks_dispatch_id"), table_name="link_clicks")
    op.drop_table("link_clicks")
    op.drop_index(op.f("ix_template_dispatches_chatwoot_message_id"), table_name="template_dispatches")
    op.drop_index("ix_msglog_template_name", table_name="template_dispatches")
    op.drop_index("ix_msglog_status_updated", table_name="template_dispatches")
    op.drop_index("ix_msglog_order_id", table_name="template_dispatches")
    op.drop_index("ix_dispatch_conversation_id", table_name="template_dispatches")
    op.drop_table("template_dispatches")
    op.drop_index(op.f("ix_messages_external_id"), table_name="messages")
    op.drop_index("ix_message_conv_incoming", table_name="messages", postgresql_where=sa.text("direction = 'incoming'"))
    op.drop_index("ix_message_conv_created", table_name="messages")
    op.drop_table("messages")
    op.drop_table("voucher_promises")
    op.drop_index("ix_review_orders_order_id", table_name="review_orders")
    op.drop_table("review_orders")
    op.drop_index("ix_order_product_product_id", table_name="order_products")
    op.drop_index("ix_order_product_order_id", table_name="order_products")
    op.drop_table("order_products")
    op.drop_table("message_rule_products")
    op.drop_index(op.f("ix_conversations_order_id"), table_name="conversations")
    op.drop_index(
        "ix_conversations_needs_response",
        table_name="conversations",
        postgresql_where=sa.text("status = 'needs_response'"),
    )
    op.drop_index(op.f("ix_conversations_meta_conversation_id"), table_name="conversations")
    op.drop_index(op.f("ix_conversations_last_inbound_at"), table_name="conversations")
    op.drop_index("ix_conversations_inbox_phone", table_name="conversations")
    op.drop_index(op.f("ix_conversations_customer_id"), table_name="conversations")
    op.drop_table("conversations")
    op.drop_index(op.f("ix_calls_order_id"), table_name="calls")
    op.drop_table("calls")
    op.drop_index(op.f("ix_call_list_orders_order_id"), table_name="call_list_orders")
    op.drop_table("call_list_orders")
    op.drop_index(op.f("ix_orders_credential_id"), table_name="orders")
    op.drop_index("ix_order_status", table_name="orders")
    op.drop_table("orders")
    op.drop_index(
        "uq_message_rule_credential_stage_all_products",
        table_name="message_rules",
        postgresql_where=sa.text("enabled AND all_products"),
    )
    op.drop_index(op.f("ix_message_rules_credential_id"), table_name="message_rules")
    op.drop_table("message_rules")
    op.drop_table("addresses")
    op.drop_index("ix_review_credentials_credential_id", table_name="review_credentials")
    op.drop_table("review_credentials")
    op.drop_index(op.f("ix_products_credential_id"), table_name="products")
    op.drop_index("ix_product_pnk", table_name="products")
    op.drop_table("products")
    op.drop_index(op.f("ix_message_templates_credential_id"), table_name="message_templates")
    op.drop_table("message_templates")
    op.drop_index("ix_customers_sent_phone", table_name="customers")
    op.drop_index(op.f("ix_customers_credential_id"), table_name="customers")
    op.drop_table("customers")
    op.drop_index(op.f("ix_call_lists_credential_id"), table_name="call_lists")
    op.drop_index("ix_call_list_credential_closed", table_name="call_lists")
    op.drop_table("call_lists")
    op.drop_table("credentials")
    op.drop_index("ix_reviews_reviewed_at", table_name="reviews")
    op.drop_index("ix_reviews_pnk", table_name="reviews")
    op.drop_index("ix_reviews_family_id", table_name="reviews")
    op.drop_table("reviews")
    op.drop_table("dispatch_runs")
    op.drop_table("dead_letter_jobs")
    op.drop_table("chatwoot_accounts")
