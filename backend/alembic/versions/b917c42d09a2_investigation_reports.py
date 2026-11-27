"""investigation_reports

Revision ID: b917c42d09a2
Revises: a8566f98a1e3
Create Date: 2026-11-27 01:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b917c42d09a2"
down_revision: str | Sequence[str] | None = "a8566f98a1e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "investigation_reports",
        sa.Column("report_code", sa.String(length=64), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("case_code", sa.String(length=64), nullable=False),
        sa.Column("report_schema_version", sa.String(length=16), nullable=False),
        sa.Column("report_version", sa.Integer(), nullable=False),
        sa.Column("generated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("generated_by_username", sa.String(length=128), nullable=False),
        sa.Column("generated_by_role", sa.String(length=32), nullable=False),
        sa.Column("provenance_status", sa.String(length=32), nullable=False),
        sa.Column("snapshot_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "snapshot_payload",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["case_id"],
            ["cases.id"],
            name=op.f("fk_investigation_reports_case_id_cases"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["generated_by_user_id"],
            ["users.id"],
            name=op.f("fk_investigation_reports_generated_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigation_reports")),
        sa.UniqueConstraint("case_id", "report_version", name="uq_investigation_reports_case_version"),
    )
    with op.batch_alter_table("investigation_reports", schema=None) as batch_op:
        batch_op.create_index(
            "ix_investigation_reports_case_generated",
            ["case_id", "generated_at"],
            unique=False,
        )
        batch_op.create_index(
            op.f("ix_investigation_reports_report_code"),
            ["report_code"],
            unique=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("investigation_reports", schema=None) as batch_op:
        batch_op.drop_index(op.f("ix_investigation_reports_report_code"))
        batch_op.drop_index("ix_investigation_reports_case_generated")

    op.drop_table("investigation_reports")
