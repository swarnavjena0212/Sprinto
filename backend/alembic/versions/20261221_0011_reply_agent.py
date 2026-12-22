"""Reply agent (Outreach to Meeting): prospect conversations, their event log, and the CRM pipeline stage.

* outreach_threads — one conversation per sent cold email: Sequence 1 (send and wait) and Sequence 2 (schedule
  the call), its stage, follow-up deadline, booked meeting and the agent's state object (JSONB).
* thread_events — everything the agent saw and did, in order (append-only; an inbound email is stored once).
* companies.pipeline_stage / pipeline_note / pipeline_updated_at — the CRM stage written by update_crm.

Revision ID: 0011_reply_agent
Revises: 0010_outreach_learnings
Create Date: 2026-12-21 20:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0011_reply_agent'
down_revision: Union[str, None] = '0010_outreach_learnings'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STAGES = "'awaiting_reply', 'times_offered', 'booked', 'not_interested', 'no_reply', 'handed_off', 'superseded'"
KINDS = ("'email_out', 'email_in', 'classified', 'calendar_checked', 'meeting_booked', 'crm_updated', "
         "'handed_off', 'timed_out', 'ended', 'error'")
PIPELINE = "'contacted', 'interested', 'meeting_booked', 'not_interested', 'no_reply', 'needs_follow_up'"


def upgrade() -> None:
    op.add_column('companies', sa.Column('pipeline_stage', sa.String(length=40), nullable=True))
    op.add_column('companies', sa.Column('pipeline_note', sa.Text(), nullable=True))
    op.add_column('companies', sa.Column('pipeline_updated_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f('ck_companies_pipeline_stage_valid'), 'companies',
                               f"pipeline_stage IN ({PIPELINE})")

    op.create_table(
        'outreach_threads',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('draft_id', sa.UUID(), nullable=False),
        sa.Column('send_id', sa.UUID(), nullable=False),
        sa.Column('company_id', sa.UUID(), nullable=False),
        sa.Column('contact_id', sa.UUID(), nullable=True),
        sa.Column('prospect_name', sa.String(length=200), nullable=False),
        sa.Column('prospect_email', sa.String(length=320), nullable=False),
        sa.Column('reply_token', sa.String(length=40), nullable=False),
        sa.Column('reply_to', sa.String(length=320), nullable=True),
        sa.Column('subject', sa.String(length=300), nullable=False),
        sa.Column('last_message_id', sa.String(length=300), nullable=True),
        sa.Column('sequence', sa.Integer(), nullable=False),
        sa.Column('stage', sa.String(length=40), nullable=False),
        sa.Column('state', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column('waiting_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('meeting_id', sa.UUID(), nullable=True),
        sa.Column('outcome_note', sa.Text(), nullable=True),
        sa.Column('is_test', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(f"stage IN ({STAGES})", name=op.f('ck_outreach_threads_stage_valid')),
        sa.CheckConstraint('sequence IN (1, 2)', name=op.f('ck_outreach_threads_sequence_valid')),
        sa.CheckConstraint("stage <> 'booked' OR meeting_id IS NOT NULL",
                           name=op.f('ck_outreach_threads_booked_has_meeting')),
        sa.ForeignKeyConstraint(['draft_id'], ['outreach_drafts.id'],
                                name=op.f('fk_outreach_threads_draft_id_outreach_drafts'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['send_id'], ['outreach_sends.id'],
                                name=op.f('fk_outreach_threads_send_id_outreach_sends'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'],
                                name=op.f('fk_outreach_threads_company_id_companies'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['contact_id'], ['contacts.id'],
                                name=op.f('fk_outreach_threads_contact_id_contacts'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['meeting_id'], ['meetings.id'],
                                name=op.f('fk_outreach_threads_meeting_id_meetings'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_outreach_threads')),
        sa.UniqueConstraint('reply_token', name=op.f('uq_outreach_threads_reply_token')),
    )
    op.create_index('ix_outreach_threads_stage', 'outreach_threads', ['stage'])
    op.create_index('ix_outreach_threads_draft_id', 'outreach_threads', ['draft_id'])
    op.create_index('ix_outreach_threads_prospect_email', 'outreach_threads', ['prospect_email'])

    op.create_table(
        'thread_events',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('thread_id', sa.UUID(), nullable=False),
        sa.Column('seq', sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column('kind', sa.String(length=40), nullable=False),
        sa.Column('summary', sa.Text(), nullable=False),
        sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column('inbound_email_id', sa.String(length=120), nullable=True),
        sa.Column('actor', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(f"kind IN ({KINDS})", name=op.f('ck_thread_events_kind_valid')),
        sa.ForeignKeyConstraint(['thread_id'], ['outreach_threads.id'],
                                name=op.f('fk_thread_events_thread_id_outreach_threads'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_thread_events')),
    )
    op.create_index('uq_thread_events_inbound_email', 'thread_events', ['inbound_email_id'], unique=True,
                    postgresql_where=sa.text('inbound_email_id IS NOT NULL'))
    op.create_index('ix_thread_events_thread_seq', 'thread_events', ['thread_id', 'seq'])
    op.execute("""
    CREATE OR REPLACE FUNCTION forbid_thread_event_change() RETURNS trigger AS $$
    BEGIN
      RAISE EXCEPTION 'thread_events is append-only';
    END $$ LANGUAGE plpgsql;
    CREATE TRIGGER thread_events_append_only BEFORE UPDATE OR DELETE ON thread_events
      FOR EACH ROW EXECUTE FUNCTION forbid_thread_event_change();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS thread_events_append_only ON thread_events")
    op.execute("DROP FUNCTION IF EXISTS forbid_thread_event_change()")
    op.drop_index('ix_thread_events_thread_seq', table_name='thread_events')
    op.drop_index('uq_thread_events_inbound_email', table_name='thread_events')
    op.drop_table('thread_events')
    op.drop_index('ix_outreach_threads_prospect_email', table_name='outreach_threads')
    op.drop_index('ix_outreach_threads_draft_id', table_name='outreach_threads')
    op.drop_index('ix_outreach_threads_stage', table_name='outreach_threads')
    op.drop_table('outreach_threads')
    op.drop_constraint(op.f('ck_companies_pipeline_stage_valid'), 'companies', type_='check')
    op.drop_column('companies', 'pipeline_updated_at')
    op.drop_column('companies', 'pipeline_note')
    op.drop_column('companies', 'pipeline_stage')
