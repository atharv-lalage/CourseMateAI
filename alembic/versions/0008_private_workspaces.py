"""Keep legacy rows unclaimed and allow identical uploads by different users."""
from alembic import op
import sqlalchemy as sa

revision = "0008_private_workspaces"
down_revision = "0007_lexical_search_indexes"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("password_hash", sa.String(256)))
    op.add_column("users", sa.Column("session_digest", sa.String(64)))
    op.add_column("users", sa.Column("session_expires", sa.DateTime(timezone=True)))
    op.create_unique_constraint("users_session_key", "users", ["session_digest"])
    op.create_index("documents_owner_name", "documents", ["user_id", "name"], unique=True)
    op.create_index("conversations_owner", "conversations", ["user_id"])
    op.drop_constraint("document_versions_content_hash_key", "document_versions", type_="unique")
    op.create_index("versions_hash", "document_versions", ["content_hash"])


def downgrade():
    # Fail safely on duplicates rather than discarding users' uploads.
    op.create_unique_constraint("document_versions_content_hash_key", "document_versions", ["content_hash"])
    op.drop_index("versions_hash", table_name="document_versions")
    op.drop_index("conversations_owner", table_name="conversations")
    op.drop_index("documents_owner_name", table_name="documents")
    op.drop_constraint("users_session_key", "users", type_="unique")
    for name in ("session_expires", "session_digest", "password_hash"):
        op.drop_column("users", name)
