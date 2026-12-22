"""Zoho CRM copy: the conversation's CRM stage, and what Zoho already has of it.

Existing conversations keep crm_changed_at NULL, so only changes made from now on are copied.

Revision ID: 0012_zoho_sync
Revises: 0011_reply_agent
Create Date: 2026-12-22 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0012_zoho_sync'
down_revision: Union[str, None] = '0011_reply_agent'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PIPELINE = "'contacted', 'interested', 'meeting_booked', 'not_interested', 'no_reply', 'needs_follow_up'"
COLUMNS = ('crm_stage', 'crm_note', 'crm_changed_at', 'zoho_lead_id', 'zoho_synced_at', 'zoho_error', 'zoho_attempts')


def upgrade() -> None:
    t = 'outreach_threads'
    op.add_column(t, sa.Column('crm_stage', sa.String(length=40), nullable=True))
    op.add_column(t, sa.Column('crm_note', sa.Text(), nullable=True))
    op.add_column(t, sa.Column('crm_changed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column(t, sa.Column('zoho_lead_id', sa.String(length=40), nullable=True))
    op.add_column(t, sa.Column('zoho_synced_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column(t, sa.Column('zoho_error', sa.Text(), nullable=True))
    op.add_column(t, sa.Column('zoho_attempts', sa.Integer(), server_default=sa.text('0'), nullable=False))
    op.create_check_constraint(op.f('ck_outreach_threads_crm_stage_valid'), t, f"crm_stage IN ({PIPELINE})")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_outreach_threads_crm_stage_valid'), 'outreach_threads', type_='check')
    for c in reversed(COLUMNS):
        op.drop_column('outreach_threads', c)
