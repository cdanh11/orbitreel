"""add_phase2_ssot_schema

Revision ID: a1b2c3d4e5f7
Revises: f6a1c2d3e4b5
Create Date: 2026-12-29 14:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e5f7"
down_revision: Union[str, Sequence[str], None] = "f6a1c2d3e4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("lease_owner", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("lease_until", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("next_run_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column("step_state", sa.String(length=40), server_default="planned", nullable=False)
        )
        batch_op.add_column(sa.Column("idempotency_key", sa.String(length=160), nullable=True))
        batch_op.create_unique_constraint("uq_jobs_idempotency_key", ["idempotency_key"])

    op.create_table(
        "job_steps",
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("step_name", sa.String(length=60), nullable=False),
        sa.Column("status", sa.String(length=30), server_default="pending", nullable=False),
        sa.Column("attempt", sa.Integer(), server_default="1", nullable=False),
        sa.Column("payload_json", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_job_steps_job_id", "job_steps", ["job_id"], unique=False)

    with op.batch_alter_table("outputs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("seed", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("content_sha256", sa.String(length=64), nullable=True))
        batch_op.add_column(
            sa.Column(
                "contains_synthetic_media", sa.Boolean(), server_default="0", nullable=False
            )
        )

    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("pillar", sa.String(length=60), server_default="general", nullable=False)
        )
        batch_op.add_column(
            sa.Column("series_slug", sa.String(length=120), server_default="", nullable=False)
        )
        batch_op.add_column(sa.Column("episode_number", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "contains_synthetic_media", sa.Boolean(), server_default="0", nullable=False
            )
        )

    with op.batch_alter_table("publish_records", schema=None) as batch_op:
        batch_op.add_column(sa.Column("content_sha256", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("upload_session_uri", sa.String(length=1000), nullable=True))
        batch_op.add_column(
            sa.Column(
                "contains_synthetic_media", sa.Boolean(), server_default="0", nullable=False
            )
        )

    op.create_index(
        "uq_publish_channel_sha256",
        "publish_records",
        ["channel_id", "content_sha256"],
        unique=True,
        sqlite_where=sa.text("content_sha256 IS NOT NULL AND status NOT IN ('failed', 'simulated')"),
    )

    op.create_table(
        "creative_ideas",
        sa.Column("channel_id", sa.Integer(), nullable=False),
        sa.Column("pillar", sa.String(length=60), server_default="general", nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("hook_question", sa.Text(), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("simulation_spec_json", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("sources_json", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("brand_safety_score", sa.Integer(), server_default="100", nullable=False),
        sa.Column("status", sa.String(length=30), server_default="proposed", nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_creative_ideas_channel_id", "creative_ideas", ["channel_id"], unique=False)

    op.create_table(
        "creative_fingerprints",
        sa.Column("channel_id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=True),
        sa.Column("output_id", sa.Integer(), nullable=True),
        sa.Column("pillar", sa.String(length=60), server_default="general", nullable=False),
        sa.Column("mode", sa.String(length=60), nullable=False),
        sa.Column("arena_shape", sa.String(length=60), nullable=False),
        sa.Column("palette", sa.String(length=60), nullable=False),
        sa.Column("scale", sa.String(length=60), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("hook", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["channel_id"], ["channels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["output_id"], ["outputs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_creative_fingerprints_channel_id",
        "creative_fingerprints",
        ["channel_id"],
        unique=False,
    )
    op.create_index(
        "ix_creative_fingerprints_content_sha256",
        "creative_fingerprints",
        ["content_sha256"],
        unique=False,
    )

    op.create_table(
        "system_alerts",
        sa.Column("severity", sa.String(length=20), server_default="warning", nullable=False),
        sa.Column("category", sa.String(length=60), server_default="system", nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("resolved", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("system_alerts")
    op.drop_index("ix_creative_fingerprints_content_sha256", table_name="creative_fingerprints")
    op.drop_index("ix_creative_fingerprints_channel_id", table_name="creative_fingerprints")
    op.drop_table("creative_fingerprints")
    op.drop_index("ix_creative_ideas_channel_id", table_name="creative_ideas")
    op.drop_table("creative_ideas")
    op.drop_index("uq_publish_channel_sha256", table_name="publish_records")

    with op.batch_alter_table("publish_records", schema=None) as batch_op:
        batch_op.drop_column("contains_synthetic_media")
        batch_op.drop_column("upload_session_uri")
        batch_op.drop_column("content_sha256")

    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.drop_column("contains_synthetic_media")
        batch_op.drop_column("episode_number")
        batch_op.drop_column("series_slug")
        batch_op.drop_column("pillar")

    with op.batch_alter_table("outputs", schema=None) as batch_op:
        batch_op.drop_column("contains_synthetic_media")
        batch_op.drop_column("content_sha256")
        batch_op.drop_column("seed")

    op.drop_index("ix_job_steps_job_id", table_name="job_steps")
    op.drop_table("job_steps")

    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.drop_constraint("uq_jobs_idempotency_key", type_="unique")
        batch_op.drop_column("idempotency_key")
        batch_op.drop_column("step_state")
        batch_op.drop_column("next_run_at")
        batch_op.drop_column("lease_until")
        batch_op.drop_column("lease_owner")
