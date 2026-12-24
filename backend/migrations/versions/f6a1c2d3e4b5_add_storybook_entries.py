"""add_storybook_entries

Revision ID: f6a1c2d3e4b5
Revises: 02b92ddd51ca
Create Date: 2026-12-23 23:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f6a1c2d3e4b5'
down_revision: Union[str, Sequence[str], None] = '02b92ddd51ca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('storybook_entries',
    sa.Column('title', sa.String(length=240), nullable=False),
    sa.Column('premise', sa.Text(), nullable=False),
    sa.Column('category', sa.String(length=60), nullable=False),
    sa.Column('language', sa.String(length=16), nullable=False),
    sa.Column('aspect_ratio', sa.String(length=16), nullable=False),
    sa.Column('duration_s', sa.Integer(), nullable=False),
    sa.Column('engine_style', sa.String(length=40), nullable=False),
    sa.Column('explainer_slug', sa.String(length=80), nullable=False),
    sa.Column('brand_label', sa.String(length=80), nullable=False),
    sa.Column('reference_url', sa.String(length=500), nullable=False),
    sa.Column('channel_id', sa.Integer(), nullable=True),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('project_id', sa.Integer(), nullable=True),
    sa.Column('last_score', sa.Float(), nullable=True),
    sa.Column('notes_json', sa.JSON(), server_default='{}', nullable=False),
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
    sa.ForeignKeyConstraint(['channel_id'], ['channels.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('storybook_entries')
