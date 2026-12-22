"""Feedback loop: captured before/after pairs that the next draft learns from.

* outreach_learnings — one row per decision on a draft (each sent review round, or a rejection): the delta score,
  an ICP snapshot of the company and recipient, Gemini's text, the sent text, and the captured changes to the
  hook, angle, CTA, subject and length. Append-only (trigger).

Revision ID: 0010_outreach_learnings
Revises: 0009_meetings
Create Date: 2026-12-21 18:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0010_outreach_learnings'
down_revision: Union[str, None] = '0009_meetings'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'outreach_learnings',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('draft_id', sa.UUID(), nullable=False),
        sa.Column('send_id', sa.UUID(), nullable=True),
        sa.Column('company_id', sa.UUID(), nullable=False),
        sa.Column('decision', sa.String(length=40), nullable=False),
        sa.Column('delta_score', sa.Integer(), nullable=False),
        sa.Column('icp', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column('before', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('after', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('changes', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"),
                  nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('is_test', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('method_version', sa.String(length=40), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("decision IN ('sent_as_written', 'edited', 'rejected')",
                           name=op.f('ck_outreach_learnings_decision_valid')),
        sa.CheckConstraint('delta_score BETWEEN 0 AND 100', name=op.f('ck_outreach_learnings_delta_range')),
        sa.CheckConstraint("(decision = 'rejected') = (after IS NULL)",
                           name=op.f('ck_outreach_learnings_after_iff_sent')),
        sa.CheckConstraint("(decision = 'rejected') = (send_id IS NULL)",
                           name=op.f('ck_outreach_learnings_send_iff_sent')),
        sa.ForeignKeyConstraint(['draft_id'], ['outreach_drafts.id'],
                                name=op.f('fk_outreach_learnings_draft_id_outreach_drafts'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['send_id'], ['outreach_sends.id'],
                                name=op.f('fk_outreach_learnings_send_id_outreach_sends'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'],
                                name=op.f('fk_outreach_learnings_company_id_companies'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_outreach_learnings')),
    )
    op.create_index('uq_outreach_learnings_send', 'outreach_learnings', ['send_id'], unique=True,
                    postgresql_where=sa.text('send_id IS NOT NULL'))
    op.create_index('ix_outreach_learnings_draft_id', 'outreach_learnings', ['draft_id'])
    op.create_index('ix_outreach_learnings_created_at', 'outreach_learnings', ['created_at'])
    op.execute("""
    CREATE OR REPLACE FUNCTION forbid_learning_change() RETURNS trigger AS $$
    BEGIN
      RAISE EXCEPTION 'outreach_learnings is append-only';
    END $$ LANGUAGE plpgsql;
    CREATE TRIGGER outreach_learnings_append_only BEFORE UPDATE OR DELETE ON outreach_learnings
      FOR EACH ROW EXECUTE FUNCTION forbid_learning_change();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS outreach_learnings_append_only ON outreach_learnings")
    op.execute("DROP FUNCTION IF EXISTS forbid_learning_change()")
    op.drop_index('ix_outreach_learnings_created_at', table_name='outreach_learnings')
    op.drop_index('ix_outreach_learnings_draft_id', table_name='outreach_learnings')
    op.drop_index('uq_outreach_learnings_send', table_name='outreach_learnings')
    op.drop_table('outreach_learnings')
