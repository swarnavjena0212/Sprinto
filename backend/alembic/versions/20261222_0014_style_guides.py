"""The writing style learned from the Growth Lead's changes: a few rules every new draft follows.

Revision ID: 0014_style_guides
Revises: 0013_pipeline_runs
Create Date: 2026-12-22 23:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0014_style_guides'
down_revision: Union[str, None] = '0013_pipeline_runs'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'style_guides',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('rules', postgresql.JSONB(), nullable=False),
        sa.Column('learned_from', sa.Integer(), nullable=False),
        sa.Column('learning_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('model_name', sa.String(length=120), nullable=False),
        sa.Column('prompt_version', sa.String(length=40), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['learning_id'], ['outreach_learnings.id'], ondelete='RESTRICT',
                                name=op.f('fk_style_guides_learning_id_outreach_learnings')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_style_guides')))
    op.create_index('ix_style_guides_learning_id', 'style_guides', ['learning_id'])
    op.execute('ALTER TABLE style_guides ENABLE ROW LEVEL SECURITY')  # Supabase: no access through its public API


def downgrade() -> None:
    op.drop_table('style_guides')
