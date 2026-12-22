"""Outreach compose dashboard: test sends, reviewer instructions, email quality scores.

* outreach_sends.is_test — delivered to one of the team's own test addresses, not the prospect.
* outreach_drafts.instructions — what the Growth Lead asked Gemini to do differently (immutable, like the original).
* email_quality_scores — rubric score of a sent email (append-only). A failed grading is stored as failed.

Revision ID: 0007_outreach_compose
Revises: 0006_outreach_review
Create Date: 2026-12-21 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0007_outreach_compose'
down_revision: Union[str, None] = '0006_outreach_review'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ORIGINAL_FN = """
    CREATE OR REPLACE FUNCTION forbid_outreach_original_changes() RETURNS trigger AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'outreach_drafts rows cannot be deleted' USING ERRCODE = 'restrict_violation';
      END IF;
      IF NEW.original_subject IS DISTINCT FROM OLD.original_subject
         OR NEW.original_body IS DISTINCT FROM OLD.original_body
         OR NEW.generated_at IS DISTINCT FROM OLD.generated_at
         OR NEW.model_name IS DISTINCT FROM OLD.model_name
         OR NEW.prompt_version IS DISTINCT FROM OLD.prompt_version
         OR NEW.company_id IS DISTINCT FROM OLD.company_id
         OR NEW.contact_id IS DISTINCT FROM OLD.contact_id
         OR NEW.recipient_email IS DISTINCT FROM OLD.recipient_email{extra} THEN
        RAISE EXCEPTION 'the original AI draft is immutable' USING ERRCODE = 'restrict_violation';
      END IF;
      RETURN NEW;
    END;
    $$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.add_column('outreach_drafts', sa.Column('instructions', sa.Text(), nullable=True))
    op.add_column('outreach_sends', sa.Column('is_test', sa.Boolean(), server_default=sa.text('false'),
                                              nullable=False))
    op.create_table(
        'email_quality_scores',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('draft_id', sa.UUID(), nullable=False),
        sa.Column('send_id', sa.UUID(), nullable=False),
        sa.Column('rubric_version', sa.String(length=40), nullable=False),
        sa.Column('status', sa.String(length=40), nullable=False),
        sa.Column('score', sa.Integer(), nullable=True),
        sa.Column('criteria', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"),
                  nullable=False),
        sa.Column('provider', sa.String(length=40), nullable=True),
        sa.Column('model_name', sa.String(length=120), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status IN ('scored', 'failed')", name=op.f('ck_email_quality_scores_status_valid')),
        sa.CheckConstraint('score IS NULL OR score BETWEEN 0 AND 100',
                           name=op.f('ck_email_quality_scores_score_range')),
        sa.CheckConstraint("(status = 'scored') = (score IS NOT NULL)",
                           name=op.f('ck_email_quality_scores_score_iff_scored')),
        sa.ForeignKeyConstraint(['draft_id'], ['outreach_drafts.id'],
                                name=op.f('fk_email_quality_scores_draft_id_outreach_drafts'), ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['send_id'], ['outreach_sends.id'],
                                name=op.f('fk_email_quality_scores_send_id_outreach_sends'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_email_quality_scores')),
        sa.UniqueConstraint('send_id', 'rubric_version', name='uq_email_quality_scores_send_rubric'),
    )
    op.create_index('ix_email_quality_scores_draft_id', 'email_quality_scores', ['draft_id'], unique=False)
    op.execute("""
        CREATE TRIGGER email_quality_scores_append_only
        BEFORE UPDATE OR DELETE ON email_quality_scores
        FOR EACH ROW EXECUTE FUNCTION forbid_outreach_history_changes();
    """)
    op.execute(_ORIGINAL_FN.format(extra="\n         OR NEW.instructions IS DISTINCT FROM OLD.instructions"))


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM email_quality_scores) OR EXISTS "
                                     "(SELECT 1 FROM outreach_sends WHERE is_test)")).scalar():
        raise RuntimeError("Test sends or quality scores exist; refusing to downgrade and lose them.")
    op.execute(_ORIGINAL_FN.format(extra=""))
    op.execute("DROP TRIGGER IF EXISTS email_quality_scores_append_only ON email_quality_scores")
    op.drop_index('ix_email_quality_scores_draft_id', table_name='email_quality_scores')
    op.drop_table('email_quality_scores')
    op.drop_column('outreach_sends', 'is_test')
    op.drop_column('outreach_drafts', 'instructions')
