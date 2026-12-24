"""Track source clips without guessing provenance for existing outputs."""

from alembic import op
import sqlalchemy as sa

revision = "c8d3e2f6a901"
down_revision = "b7c2a1d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "outputs", sa.Column("source_clip_ids", sa.JSON(), nullable=False, server_default="[]")
    )


def downgrade() -> None:
    with op.batch_alter_table("outputs") as batch_op:
        batch_op.drop_column("source_clip_ids")
