"""Add SmartAgent conversations and role-scoped notifications."""
from alembic import op
import sqlalchemy as sa


revision = "0006_app_integrations"
down_revision = "0005_theme_studio"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chatbot_conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("remote_conversation_id", sa.String(80), nullable=False, unique=True),
        sa.Column("remote_tenant_slug", sa.String(80), nullable=False),
        sa.Column("owner_sub", sa.String(255), nullable=False),
        sa.Column("role", sa.String(30), nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=True),
        sa.Column("visitor_token_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_chatbot_conversations_owner_created", "chatbot_conversations", ["owner_sub", "created_at"])
    op.create_index("ix_chatbot_conversations_org_role", "chatbot_conversations", ["organization_id", "role"])

    op.create_table(
        "app_notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("recipient_sub", sa.String(255), nullable=False),
        sa.Column("recipient_role", sa.String(30), nullable=False),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("event", sa.String(80), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.Column("email_status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("external_notification_id", sa.String(80), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_app_notifications_recipient_created", "app_notifications", ["recipient_sub", "created_at"])
    op.create_index("ix_app_notifications_org_role", "app_notifications", ["organization_id", "recipient_role"])


def downgrade() -> None:
    op.drop_index("ix_app_notifications_org_role", table_name="app_notifications")
    op.drop_index("ix_app_notifications_recipient_created", table_name="app_notifications")
    op.drop_table("app_notifications")
    op.drop_index("ix_chatbot_conversations_org_role", table_name="chatbot_conversations")
    op.drop_index("ix_chatbot_conversations_owner_created", table_name="chatbot_conversations")
    op.drop_table("chatbot_conversations")
