"""The automatic run (20 companies → top 3 → drafts) and the draft previews emailed to the Growth Lead.

Revision ID: 0013_pipeline_runs
Revises: 0012_zoho_sync
Create Date: 2026-12-22 19:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0013_pipeline_runs'
down_revision: Union[str, None] = '0012_zoho_sync'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    now = sa.text('now()')
    op.create_table(
        'pipeline_runs',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('status', sa.String(length=40), nullable=False),
        sa.Column('step', sa.String(length=40), nullable=False),
        sa.Column('source', sa.String(length=40), nullable=False, server_default='hunter'),
        sa.Column('company_ids', postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column('shortlist', postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column('notes', postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.CheckConstraint("status IN ('running', 'ready', 'failed')", name=op.f('ck_pipeline_runs_status_valid')),
        sa.CheckConstraint("step IN ('find', 'research', 'fit', 'contacts', 'drafts', 'review')",
                           name=op.f('ck_pipeline_runs_step_valid')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_pipeline_runs')))
    op.create_index('uq_pipeline_runs_one_running', 'pipeline_runs', ['status'], unique=True,
                    postgresql_where=sa.text("status = 'running'"))
    op.create_table(
        'draft_previews',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('draft_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('version_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('round', sa.Integer(), nullable=False),
        sa.Column('reply_token', sa.String(length=40), nullable=False),
        sa.Column('to_email', sa.String(length=320), nullable=False),
        sa.Column('subject', sa.String(length=400), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=40), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('message_id', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.CheckConstraint("status IN ('sent', 'failed')", name=op.f('ck_draft_previews_status_valid')),
        sa.ForeignKeyConstraint(['draft_id'], ['outreach_drafts.id'], ondelete='RESTRICT',
                                name=op.f('fk_draft_previews_draft_id_outreach_drafts')),
        sa.ForeignKeyConstraint(['version_id'], ['outreach_draft_versions.id'], ondelete='RESTRICT',
                                name=op.f('fk_draft_previews_version_id_outreach_draft_versions')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_draft_previews')),
        sa.UniqueConstraint('reply_token', name=op.f('uq_draft_previews_reply_token')))
    op.create_index('ix_draft_previews_draft_id', 'draft_previews', ['draft_id'])
    op.create_index('ix_draft_previews_version_id', 'draft_previews', ['version_id'])
    op.create_table(
        'draft_feedback',
        sa.Column('id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('draft_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('inbound_email_id', sa.String(length=120), nullable=True),
        sa.Column('channel', sa.String(length=40), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('action', sa.String(length=40), nullable=False),
        sa.Column('result', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.CheckConstraint("channel IN ('email', 'website')", name=op.f('ck_draft_feedback_channel_valid')),
        sa.CheckConstraint("action IN ('approve', 'change', 'unclear')",
                           name=op.f('ck_draft_feedback_action_valid')),
        sa.ForeignKeyConstraint(['draft_id'], ['outreach_drafts.id'], ondelete='RESTRICT',
                                name=op.f('fk_draft_feedback_draft_id_outreach_drafts')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_draft_feedback')),
        sa.UniqueConstraint('inbound_email_id', name=op.f('uq_draft_feedback_inbound_email_id')))
    op.create_index('ix_draft_feedback_draft_id', 'draft_feedback', ['draft_id'])


def downgrade() -> None:
    op.drop_table('draft_feedback')
    op.drop_table('draft_previews')
    op.drop_table('pipeline_runs')
