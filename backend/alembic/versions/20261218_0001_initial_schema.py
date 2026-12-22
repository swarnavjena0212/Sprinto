"""Initial schema: companies, discovery, evidence, assessments, signals, contacts,
workflow executions and the append-only human decision audit trail.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
NOW = sa.text("now()")


def _check(table: str, column: str, values: list[str]) -> sa.CheckConstraint:
    """Matches the models' naming convention: ck_<table>_<column>_valid."""
    allowed = ", ".join(f"'{v}'" for v in values)
    return sa.CheckConstraint(f"{column} IN ({allowed})", name=op.f(f"ck_{table}_{column}_valid"))


FUNDING = ["seed", "series_a", "series_b", "series_c", "series_d_plus", "unknown"]
WORKFLOW = [
    "new", "queued", "researching", "assessed", "needs_review",
    "approved_for_outreach", "rejected", "archived",
]
SOURCE = ["rss_feed", "manual_submission", "csv_upload", "api"]
EVIDENCE_CATEGORY = [
    "company_profile", "funding", "compliance", "security", "enterprise", "hiring", "pricing", "other",
]
EVIDENCE_KIND = ["observed_fact", "ai_inference"]
QUALIFICATION = ["qualified", "not_qualified", "needs_review", "insufficient_evidence"]
ASSESSED_BY = ["ai_agent", "human", "rule"]
SIGNAL_CATEGORY = [
    "compliance_readiness", "security_hiring", "enterprise_pressure", "trust_page", "funding", "other",
]
SIGNAL_STRENGTH = ["strong", "moderate", "weak"]
EMAIL_VERIFICATION = ["unverified", "valid", "invalid", "risky", "unknown"]
EXECUTION = ["pending", "running", "succeeded", "failed", "cancelled"]
DECISION = [
    "status_change", "qualification_override", "approve_outreach", "reject_company", "request_research",
]


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", UUID, nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("website_url", sa.String(2048), nullable=False),
        sa.Column("domain", sa.String(253), nullable=False),
        sa.Column("industry", sa.String(120)),
        sa.Column("business_model", sa.String(300)),
        sa.Column("funding_stage", sa.String(40)),
        sa.Column("description", sa.Text()),
        sa.Column("discovered_at", TS, server_default=NOW, nullable=False),
        sa.Column("workflow_status", sa.String(40), nullable=False),
        sa.Column("created_at", TS, server_default=NOW, nullable=False),
        sa.Column("updated_at", TS, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_companies"),
        sa.UniqueConstraint("domain", name="uq_companies_domain"),
        _check("companies", "funding_stage", FUNDING),
        _check("companies", "workflow_status", WORKFLOW),
        sa.CheckConstraint("domain = lower(domain)", name=op.f("ck_companies_domain_lowercase")),
    )
    op.create_index("ix_companies_workflow_status", "companies", ["workflow_status"])
    op.create_index("ix_companies_discovered_at", "companies", ["discovered_at"])

    op.create_table(
        "discovery_sources",
        sa.Column("id", UUID, nullable=False),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("source_url", sa.String(2048)),
        sa.Column("discovery_method", sa.String(100), nullable=False),
        sa.Column("discovered_at", TS, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_discovery_sources"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="CASCADE",
            name="fk_discovery_sources_company_id_companies",
        ),
        _check("discovery_sources", "source_type", SOURCE),
    )
    op.create_index("ix_discovery_sources_company_id", "discovery_sources", ["company_id"])

    op.create_table(
        "evidence",
        sa.Column("id", UUID, nullable=False),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("source_url", sa.String(2048), nullable=False),
        sa.Column("page_title", sa.String(500)),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("collected_at", TS, server_default=NOW, nullable=False),
        sa.Column("source_available", sa.Boolean(), nullable=False),
        sa.Column("reliability_notes", sa.Text()),
        sa.Column("created_at", TS, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_evidence"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="CASCADE", name="fk_evidence_company_id_companies"
        ),
        _check("evidence", "category", EVIDENCE_CATEGORY),
        _check("evidence", "kind", EVIDENCE_KIND),
    )
    op.create_index("ix_evidence_company_collected", "evidence", ["company_id", "collected_at"])

    op.create_table(
        "icp_assessments",
        sa.Column("id", UUID, nullable=False),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("icp_score", sa.SmallInteger()),
        sa.Column("qualification_status", sa.String(40), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column(
            "missing_information", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
        sa.Column("assessed_by", sa.String(40), nullable=False),
        sa.Column("rubric_version", sa.String(40)),
        sa.Column("assessed_at", TS, server_default=NOW, nullable=False),
        sa.Column("created_at", TS, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_icp_assessments"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="CASCADE",
            name="fk_icp_assessments_company_id_companies",
        ),
        _check("icp_assessments", "qualification_status", QUALIFICATION),
        _check("icp_assessments", "assessed_by", ASSESSED_BY),
        sa.CheckConstraint("icp_score IS NULL OR (icp_score BETWEEN 0 AND 100)", name=op.f("ck_icp_assessments_icp_score_range")),
    )
    op.create_index("ix_icp_assessments_company_assessed", "icp_assessments", ["company_id", "assessed_at"])

    op.create_table(
        "assessment_evidence",
        sa.Column("assessment_id", UUID, nullable=False),
        sa.Column("evidence_id", UUID, nullable=False),
        sa.PrimaryKeyConstraint("assessment_id", "evidence_id", name="pk_assessment_evidence"),
        sa.ForeignKeyConstraint(
            ["assessment_id"], ["icp_assessments.id"], ondelete="CASCADE",
            name="fk_assessment_evidence_assessment_id_icp_assessments",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"], ["evidence.id"], ondelete="RESTRICT",
            name="fk_assessment_evidence_evidence_id_evidence",
        ),
    )

    op.create_table(
        "buying_signals",
        sa.Column("id", UUID, nullable=False),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("strength", sa.String(40), nullable=False),
        sa.Column("evidence_id", UUID),
        sa.Column("detected_at", TS, server_default=NOW, nullable=False),
        sa.Column("created_at", TS, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_buying_signals"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="CASCADE",
            name="fk_buying_signals_company_id_companies",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"], ["evidence.id"], ondelete="SET NULL",
            name="fk_buying_signals_evidence_id_evidence",
        ),
        _check("buying_signals", "category", SIGNAL_CATEGORY),
        _check("buying_signals", "strength", SIGNAL_STRENGTH),
    )
    op.create_index("ix_buying_signals_company_detected", "buying_signals", ["company_id", "detected_at"])
    op.create_index("ix_buying_signals_evidence_id", "buying_signals", ["evidence_id"])

    op.create_table(
        "contacts",
        sa.Column("id", UUID, nullable=False),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("job_title", sa.String(200)),
        sa.Column("department", sa.String(120)),
        sa.Column("profile_url", sa.String(2048)),
        sa.Column("email", sa.String(320)),
        sa.Column("email_verification_status", sa.String(40), nullable=False),
        sa.Column("identity_confidence", sa.Numeric(3, 2)),
        sa.Column("discovered_at", TS, server_default=NOW, nullable=False),
        sa.Column("created_at", TS, server_default=NOW, nullable=False),
        sa.Column("updated_at", TS, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_contacts"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="CASCADE", name="fk_contacts_company_id_companies"
        ),
        _check("contacts", "email_verification_status", EMAIL_VERIFICATION),
        sa.CheckConstraint(
            "identity_confidence IS NULL OR (identity_confidence BETWEEN 0 AND 1)",
            name=op.f("ck_contacts_identity_confidence_range"),
        ),
    )
    op.create_index("ix_contacts_company_id", "contacts", ["company_id"])
    op.create_index(
        "uq_contacts_company_email",
        "contacts",
        ["company_id", sa.text("lower(email)")],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL"),
    )

    op.create_table(
        "workflow_executions",
        sa.Column("id", UUID, nullable=False),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("workflow_name", sa.String(100), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("started_at", TS),
        sa.Column("completed_at", TS),
        sa.Column("error_details", sa.Text()),
        sa.Column("created_at", TS, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_workflow_executions"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="CASCADE",
            name="fk_workflow_executions_company_id_companies",
        ),
        _check("workflow_executions", "status", EXECUTION),
        sa.CheckConstraint(
            "completed_at IS NULL OR started_at IS NULL OR completed_at >= started_at",
            name=op.f("ck_workflow_executions_completed_after_started"),
        ),
    )
    op.create_index(
        "ix_workflow_executions_company_created", "workflow_executions", ["company_id", "created_at"]
    )
    op.create_index("ix_workflow_executions_status", "workflow_executions", ["status"])

    op.create_table(
        "human_decisions",
        sa.Column("id", UUID, nullable=False),
        sa.Column("company_id", UUID, nullable=False),
        sa.Column("decision_type", sa.String(40), nullable=False),
        sa.Column("previous_status", sa.String(40)),
        sa.Column("new_status", sa.String(40)),
        sa.Column("reviewer", sa.String(120), nullable=False),
        sa.Column("comments", sa.Text()),
        sa.Column("decided_at", TS, server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_human_decisions"),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], ondelete="RESTRICT",
            name="fk_human_decisions_company_id_companies",
        ),
        _check("human_decisions", "decision_type", DECISION),
        _check("human_decisions", "previous_status", WORKFLOW),
        _check("human_decisions", "new_status", WORKFLOW),
    )
    op.create_index("ix_human_decisions_company_decided", "human_decisions", ["company_id", "decided_at"])

    # Audit trail is append-only at the database level, not just in application code.
    op.execute(
        """
        CREATE FUNCTION forbid_human_decision_changes() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'human_decisions is append-only (% not allowed)', TG_OP
            USING ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER human_decisions_append_only
        BEFORE UPDATE OR DELETE ON human_decisions
        FOR EACH ROW EXECUTE FUNCTION forbid_human_decision_changes();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS human_decisions_append_only ON human_decisions")
    op.execute("DROP FUNCTION IF EXISTS forbid_human_decision_changes()")
    for table in (
        "human_decisions",
        "workflow_executions",
        "contacts",
        "buying_signals",
        "assessment_evidence",
        "icp_assessments",
        "evidence",
        "discovery_sources",
        "companies",
    ):
        op.drop_table(table)
