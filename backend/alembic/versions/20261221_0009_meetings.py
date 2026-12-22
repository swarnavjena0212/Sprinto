"""Meetings booked by the Growth Lead, and client emails asking to move them.

* meetings — person, title, original_start (the time first booked; immutable, enforced by a trigger) and
  current_start (the time in force after any accepted change).
* meeting_reschedules — each client email read from Gmail for a meeting, with the delay Gemini found and the
  proposed new time. Applied only when the Growth Lead accepts. Rows are kept; only the decision fields change.

Revision ID: 0009_meetings
Revises: 0008_quality_comparison
Create Date: 2026-12-21 15:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0009_meetings'
down_revision: Union[str, None] = '0008_quality_comparison'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'meetings',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('company_id', sa.UUID(), nullable=True),
        sa.Column('contact_id', sa.UUID(), nullable=True),
        sa.Column('person_name', sa.String(length=200), nullable=False),
        sa.Column('person_email', sa.String(length=320), nullable=False),
        sa.Column('person_title', sa.String(length=300), nullable=True),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('original_start', sa.DateTime(timezone=True), nullable=False),
        sa.Column('current_start', sa.DateTime(timezone=True), nullable=False),
        sa.Column('duration_minutes', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=40), nullable=False),
        sa.Column('booked_by', sa.String(length=120), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('replies_checked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status IN ('scheduled', 'cancelled')", name=op.f('ck_meetings_status_valid')),
        sa.CheckConstraint('duration_minutes BETWEEN 5 AND 600', name=op.f('ck_meetings_duration_range')),
        sa.CheckConstraint("length(btrim(person_name)) > 0 AND position('@' in person_email) > 1",
                           name=op.f('ck_meetings_person_present')),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_meetings_company_id_companies'),
                                ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['contact_id'], ['contacts.id'], name=op.f('fk_meetings_contact_id_contacts'),
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meetings')),
    )
    op.create_index('ix_meetings_current_start', 'meetings', ['current_start'])
    op.create_index('ix_meetings_company_id', 'meetings', ['company_id'])
    op.create_index('ix_meetings_contact_id', 'meetings', ['contact_id'])
    op.create_table(
        'meeting_reschedules',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('meeting_id', sa.UUID(), nullable=False),
        sa.Column('gmail_message_id', sa.String(length=120), nullable=False),
        sa.Column('email_from', sa.String(length=320), nullable=False),
        sa.Column('email_subject', sa.String(length=500), nullable=True),
        sa.Column('email_received_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('email_excerpt', sa.Text(), nullable=True),
        sa.Column('requested_delay_minutes', sa.Integer(), nullable=True),
        sa.Column('time_before', sa.DateTime(timezone=True), nullable=False),
        sa.Column('proposed_start', sa.DateTime(timezone=True), nullable=True),
        sa.Column('status', sa.String(length=40), nullable=False),
        sa.Column('explanation', sa.Text(), nullable=True),
        sa.Column('provider', sa.String(length=40), nullable=False),
        sa.Column('model_name', sa.String(length=120), nullable=False),
        sa.Column('decided_by', sa.String(length=120), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'ignored', 'no_request')",
                           name=op.f('ck_meeting_reschedules_status_valid')),
        sa.CheckConstraint("(status = 'no_request') = (proposed_start IS NULL)",
                           name=op.f('ck_meeting_reschedules_proposal_iff_request')),
        sa.CheckConstraint("requested_delay_minutes IS NULL OR requested_delay_minutes BETWEEN -1440 AND 1440 "
                           "AND requested_delay_minutes <> 0", name=op.f('ck_meeting_reschedules_delay_range')),
        sa.ForeignKeyConstraint(['meeting_id'], ['meetings.id'],
                                name=op.f('fk_meeting_reschedules_meeting_id_meetings'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meeting_reschedules')),
        sa.UniqueConstraint('meeting_id', 'gmail_message_id', name='uq_meeting_reschedules_message'),
    )
    op.create_index('ix_meeting_reschedules_meeting_id', 'meeting_reschedules', ['meeting_id'])
    op.execute("""
    CREATE OR REPLACE FUNCTION forbid_meeting_original_change() RETURNS trigger AS $$
    BEGIN
      IF NEW.original_start IS DISTINCT FROM OLD.original_start THEN
        RAISE EXCEPTION 'meetings.original_start is the time first booked and cannot change';
      END IF;
      RETURN NEW;
    END $$ LANGUAGE plpgsql;
    CREATE TRIGGER meetings_original_immutable BEFORE UPDATE ON meetings
      FOR EACH ROW EXECUTE FUNCTION forbid_meeting_original_change();
    CREATE OR REPLACE FUNCTION forbid_reschedule_rewrite() RETURNS trigger AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'meeting_reschedules rows are kept';
      END IF;
      IF (NEW.meeting_id, NEW.gmail_message_id, NEW.email_from, NEW.email_subject, NEW.email_received_at,
          NEW.email_excerpt, NEW.requested_delay_minutes, NEW.time_before, NEW.proposed_start, NEW.explanation,
          NEW.provider, NEW.model_name, NEW.created_at)
         IS DISTINCT FROM
         (OLD.meeting_id, OLD.gmail_message_id, OLD.email_from, OLD.email_subject, OLD.email_received_at,
          OLD.email_excerpt, OLD.requested_delay_minutes, OLD.time_before, OLD.proposed_start, OLD.explanation,
          OLD.provider, OLD.model_name, OLD.created_at) THEN
        RAISE EXCEPTION 'only the decision on a meeting_reschedules row can change';
      END IF;
      RETURN NEW;
    END $$ LANGUAGE plpgsql;
    CREATE TRIGGER meeting_reschedules_keep BEFORE UPDATE OR DELETE ON meeting_reschedules
      FOR EACH ROW EXECUTE FUNCTION forbid_reschedule_rewrite();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS meeting_reschedules_keep ON meeting_reschedules")
    op.execute("DROP FUNCTION IF EXISTS forbid_reschedule_rewrite()")
    op.execute("DROP TRIGGER IF EXISTS meetings_original_immutable ON meetings")
    op.execute("DROP FUNCTION IF EXISTS forbid_meeting_original_change()")
    op.drop_index('ix_meeting_reschedules_meeting_id', table_name='meeting_reschedules')
    op.drop_table('meeting_reschedules')
    op.drop_index('ix_meetings_contact_id', table_name='meetings')
    op.drop_index('ix_meetings_company_id', table_name='meetings')
    op.drop_index('ix_meetings_current_start', table_name='meetings')
    op.drop_table('meetings')
