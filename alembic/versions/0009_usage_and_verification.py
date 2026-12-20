"""Persistent daily usage counters and one-time email challenges."""
from alembic import op
import sqlalchemy as sa

revision = "0009_usage_and_verification"
down_revision = "0008_private_workspaces"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "daily_usage",
        sa.Column("bucket", sa.String(96), primary_key=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "email_challenges",
        sa.Column("email", sa.String(320), primary_key=True),
        sa.Column("purpose", sa.String(16), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("email_challenges")
    op.drop_table("daily_usage")
    op.drop_column("users", "email_verified")
