"""closure_readiness_audit_fields

Revision ID: d7f391e4a208
Revises: c4e81a73b511
Create Date: 2026-11-27 02:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d7f391e4a208"
down_revision: str | Sequence[str] | None = "c4e81a73b511"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    with op.batch_alter_table("case_supervisor_reviews", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "exception_approved",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column("exception_justification", sa.Text(), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "overridden_blockers",
                json_type,
                nullable=False,
                server_default="[]",
            )
        )
        batch_op.add_column(
            sa.Column("readiness_digest", sa.String(length=64), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("case_supervisor_reviews", schema=None) as batch_op:
        batch_op.drop_column("readiness_digest")
        batch_op.drop_column("overridden_blockers")
        batch_op.drop_column("exception_justification")
        batch_op.drop_column("exception_approved")
