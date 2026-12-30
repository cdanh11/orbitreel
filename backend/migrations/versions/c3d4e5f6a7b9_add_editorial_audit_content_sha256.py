"""Add content_sha256 column to editorial_audits for FIX-1 human approval binding."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c3d4e5f6a7b9"
down_revision = "b2c3d4e5f6a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "editorial_audits",
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_editorial_audits_content_sha256",
        "editorial_audits",
        ["content_sha256"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_editorial_audits_content_sha256", table_name="editorial_audits")
    op.drop_column("editorial_audits", "content_sha256")
