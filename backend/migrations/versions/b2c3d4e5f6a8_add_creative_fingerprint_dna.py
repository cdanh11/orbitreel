"""add_creative_fingerprint_dna

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-12-30 00:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a8"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add structural video DNA columns to creative_fingerprints."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_cols = {col["name"] for col in inspector.get_columns("creative_fingerprints")}
    existing_idx = {idx["name"] for idx in inspector.get_indexes("creative_fingerprints")}

    cols_to_add: list[sa.Column[object]] = [
        sa.Column("concept_key", sa.String(length=80), server_default="", nullable=False),
        sa.Column("map_variant", sa.String(length=80), server_default="", nullable=False),
        sa.Column("layout_structure", sa.String(length=100), server_default="", nullable=False),
        sa.Column("topic_summary", sa.Text(), server_default="", nullable=False),
        sa.Column("mechanics_json", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("composition_json", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("provider", sa.String(length=60), server_default="", nullable=False),
    ]

    with op.batch_alter_table("creative_fingerprints", schema=None) as batch_op:
        for col in cols_to_add:
            if col.name not in existing_cols:
                batch_op.add_column(col)

    if "ix_creative_fingerprints_concept_key" not in existing_idx:
        op.create_index(
            "ix_creative_fingerprints_concept_key",
            "creative_fingerprints",
            ["concept_key"],
            unique=False,
        )
    if "ix_creative_fingerprints_layout_structure" not in existing_idx:
        op.create_index(
            "ix_creative_fingerprints_layout_structure",
            "creative_fingerprints",
            ["layout_structure"],
            unique=False,
        )


def downgrade() -> None:
    """Remove structural video DNA columns from creative_fingerprints."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_cols = {col["name"] for col in inspector.get_columns("creative_fingerprints")}
    existing_idx = {idx["name"] for idx in inspector.get_indexes("creative_fingerprints")}

    if "ix_creative_fingerprints_layout_structure" in existing_idx:
        op.drop_index(
            "ix_creative_fingerprints_layout_structure",
            table_name="creative_fingerprints",
        )
    if "ix_creative_fingerprints_concept_key" in existing_idx:
        op.drop_index(
            "ix_creative_fingerprints_concept_key",
            table_name="creative_fingerprints",
        )

    drop_names = [
        "provider",
        "composition_json",
        "mechanics_json",
        "topic_summary",
        "layout_structure",
        "map_variant",
        "concept_key",
    ]
    with op.batch_alter_table("creative_fingerprints", schema=None) as batch_op:
        for name in drop_names:
            if name in existing_cols:
                batch_op.drop_column(name)
