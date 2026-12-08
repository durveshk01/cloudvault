"""Durable object cleanup and receipts for removed file versions."""

import sqlalchemy as sa
from alembic import op

revision = "004_storage_cleanup"
down_revision = "003_sqlite_defaults"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("upload_sessions", sa.Column("manifest_checksum", sa.String(64)))
    op.add_column("upload_sessions", sa.Column("received_bytes", sa.BigInteger(), nullable=False, server_default="0"))
    op.create_table(
        "upload_parts",
        sa.Column("upload_id", sa.Uuid(), sa.ForeignKey("upload_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("offset", sa.BigInteger(), primary_key=True),
        sa.Column("storage_key", sa.String(512), nullable=False, unique=True),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_files_owner_checksum", "files", ["owner_id", "checksum"])
    op.create_table(
        "storage_cleanup",
        sa.Column("storage_key", sa.String(512), primary_key=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_storage_cleanup_due_at", "storage_cleanup", ["due_at"])
    op.add_column("file_versions", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_index("ix_files_trashed_at", "files", ["trashed_at"])
    op.create_index("ix_folders_trashed_at", "folders", ["trashed_at"])


def downgrade():
    op.drop_index("ix_files_owner_checksum", table_name="files")
    op.drop_table("upload_parts")
    op.drop_column("upload_sessions", "received_bytes")
    op.drop_column("upload_sessions", "manifest_checksum")
    op.drop_index("ix_folders_trashed_at", table_name="folders")
    op.drop_index("ix_files_trashed_at", table_name="files")
    op.drop_column("file_versions", "deleted_at")
    op.drop_table("storage_cleanup")
