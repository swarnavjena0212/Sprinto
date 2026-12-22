"""Store what was compared with every email quality score.

* outreach_sends: the "delivered at most once" index now covers prospect sends only. A draft can be test-sent to
  the team's own address up to OUTREACH_MAX_REVIEW_ROUNDS times (one scored review round each); the limit is
  enforced by the service, the single delivery to the prospect still by the database.
* email_quality_scores.comparison — the text before (the original draft), the text sent (the new draft) and the
  word-level changes between them, frozen when the score is written. Rows are append-only, so the snapshot
  can never drift from the score it explains. Scores written before this revision keep an empty object.

Revision ID: 0008_quality_comparison
Revises: 0007_outreach_compose
Create Date: 2026-12-21 13:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0008_quality_comparison'
down_revision: Union[str, None] = '0007_outreach_compose'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('email_quality_scores', sa.Column(
        'comparison', postgresql.JSONB(astext_type=sa.Text()), nullable=False,
        server_default=sa.text("'{}'::jsonb")))
    op.drop_index('uq_outreach_sends_one_sent_per_draft', table_name='outreach_sends')
    op.create_index('uq_outreach_sends_one_sent_per_draft', 'outreach_sends', ['draft_id'], unique=True,
                    postgresql_where=sa.text("status = 'sent' AND NOT is_test"))


def downgrade() -> None:
    bind = op.get_bind()
    repeated = bind.execute(sa.text(
        "SELECT count(*) FROM (SELECT draft_id FROM outreach_sends WHERE status = 'sent' "
        "GROUP BY draft_id HAVING count(*) > 1) t")).scalar()
    if repeated:
        raise RuntimeError("Cannot downgrade: some drafts have several review-round sends, which the older "
                           "'sent once' index does not allow. History is append-only and is not deleted.")
    op.drop_index('uq_outreach_sends_one_sent_per_draft', table_name='outreach_sends')
    op.create_index('uq_outreach_sends_one_sent_per_draft', 'outreach_sends', ['draft_id'], unique=True,
                    postgresql_where=sa.text("status = 'sent'"))
    op.drop_column('email_quality_scores', 'comparison')
