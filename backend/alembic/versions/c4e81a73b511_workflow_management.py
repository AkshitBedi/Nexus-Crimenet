"""workflow_management

Revision ID: c4e81a73b511
Revises: b917c42d09a2
Create Date: 2026-11-27 02:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4e81a73b511"
down_revision: str | Sequence[str] | None = "b917c42d09a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("cases", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "lifecycle_status",
                sa.Enum(
                    "DRAFT",
                    "ACTIVE",
                    "UNDER_REVIEW",
                    "CLOSED",
                    name="case_lifecycle_status_enum",
                    native_enum=False,
                ),
                nullable=False,
                server_default="ACTIVE",
            )
        )
        batch_op.add_column(
            sa.Column(
                "workflow_version",
                sa.Integer(),
                nullable=False,
                server_default="1",
            )
        )
        batch_op.add_column(sa.Column("lifecycle_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("lifecycle_updated_by", sa.Uuid(), nullable=True))
        batch_op.add_column(
            sa.Column("lifecycle_updated_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(sa.Column("submitted_for_review_by", sa.Uuid(), nullable=True))
        batch_op.add_column(
            sa.Column("submitted_for_review_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "closure_decision",
                sa.Enum(
                    "APPROVED_FOR_CLOSURE",
                    "RETURNED_FOR_FURTHER_WORK",
                    name="supervisor_review_decision_enum",
                    native_enum=False,
                ),
                nullable=True,
            )
        )
        batch_op.add_column(sa.Column("closed_by", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key(
            "fk_cases_lifecycle_updated_by_users",
            "users",
            ["lifecycle_updated_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_cases_submitted_for_review_by_users",
            "users",
            ["submitted_for_review_by"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_cases_closed_by_users",
            "users",
            ["closed_by"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "case_assignment_history",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("target_user_id", sa.Uuid(), nullable=True),
        sa.Column("target_username", sa.String(length=128), nullable=False),
        sa.Column(
            "action",
            sa.Enum("ASSIGNED", "UPDATED", "REVOKED", name="assignment_history_action_enum", native_enum=False),
            nullable=False,
        ),
        sa.Column(
            "access_level",
            sa.Enum("READ", "ANALYZE", "ADMIN", name="history_access_level_enum", native_enum=False),
            nullable=False,
        ),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_username", sa.String(length=128), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name=op.f("fk_case_assignment_history_actor_user_id_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_case_assignment_history_case_id_cases"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_user_id"], ["users.id"], name=op.f("fk_case_assignment_history_target_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_case_assignment_history")),
    )
    with op.batch_alter_table("case_assignment_history", schema=None) as batch_op:
        batch_op.create_index("ix_case_assignment_history_case_created", ["case_id", "created_at"], unique=False)

    op.create_table(
        "investigation_tasks",
        sa.Column("task_code", sa.String(length=64), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("assigned_to_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("priority", sa.Enum("LOW", "MEDIUM", "HIGH", "CRITICAL", name="task_priority_enum", native_enum=False), nullable=False),
        sa.Column("status", sa.Enum("OPEN", "IN_PROGRESS", "BLOCKED", "COMPLETED", "CANCELLED", name="task_status_enum", native_enum=False), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completion_notes", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["assigned_to_user_id"], ["users.id"], name=op.f("fk_investigation_tasks_assigned_to_user_id_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_investigation_tasks_case_id_cases"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], name=op.f("fk_investigation_tasks_created_by_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigation_tasks")),
    )
    with op.batch_alter_table("investigation_tasks", schema=None) as batch_op:
        batch_op.create_index("ix_investigation_tasks_case_assignee", ["case_id", "assigned_to_user_id"], unique=False)
        batch_op.create_index("ix_investigation_tasks_case_status", ["case_id", "status"], unique=False)
        batch_op.create_index(op.f("ix_investigation_tasks_task_code"), ["task_code"], unique=True)

    op.create_table(
        "evidence_reviews",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=True),
        sa.Column("reviewer_username", sa.String(length=128), nullable=False),
        sa.Column("reviewer_role", sa.String(length=32), nullable=False),
        sa.Column("review_status", sa.Enum("PENDING_REVIEW", "UNDER_REVIEW", "REVIEWED", "REQUIRES_FURTHER_INVESTIGATION", name="evidence_review_status_enum", native_enum=False), nullable=False),
        sa.Column("annotation", sa.Text(), nullable=False),
        sa.Column("decision_summary", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["case_id", "evidence_id"], ["evidence_records.case_id", "evidence_records.id"], name="fk_evidence_reviews_case_evidence", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_evidence_reviews_case_id_cases"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewer_user_id"], ["users.id"], name=op.f("fk_evidence_reviews_reviewer_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_reviews")),
    )
    with op.batch_alter_table("evidence_reviews", schema=None) as batch_op:
        batch_op.create_index("ix_evidence_reviews_case_ev_created", ["case_id", "evidence_id", "created_at"], unique=False)

    op.create_table(
        "case_supervisor_reviews",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=True),
        sa.Column("reviewer_username", sa.String(length=128), nullable=False),
        sa.Column("submitted_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("decision", sa.Enum("APPROVED_FOR_CLOSURE", "RETURNED_FOR_FURTHER_WORK", name="supervisor_decision_enum", native_enum=False), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("readiness_snapshot", sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_case_supervisor_reviews_case_id_cases"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewer_user_id"], ["users.id"], name=op.f("fk_case_supervisor_reviews_reviewer_user_id_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["submitted_by_user_id"], ["users.id"], name=op.f("fk_case_supervisor_reviews_submitted_by_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_case_supervisor_reviews")),
    )
    with op.batch_alter_table("case_supervisor_reviews", schema=None) as batch_op:
        batch_op.create_index("ix_case_supervisor_reviews_case_created", ["case_id", "created_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("case_supervisor_reviews", schema=None) as batch_op:
        batch_op.drop_index("ix_case_supervisor_reviews_case_created")
    op.drop_table("case_supervisor_reviews")

    with op.batch_alter_table("evidence_reviews", schema=None) as batch_op:
        batch_op.drop_index("ix_evidence_reviews_case_ev_created")
    op.drop_table("evidence_reviews")

    with op.batch_alter_table("investigation_tasks", schema=None) as batch_op:
        batch_op.drop_index(op.f("ix_investigation_tasks_task_code"))
        batch_op.drop_index("ix_investigation_tasks_case_status")
        batch_op.drop_index("ix_investigation_tasks_case_assignee")
    op.drop_table("investigation_tasks")

    with op.batch_alter_table("case_assignment_history", schema=None) as batch_op:
        batch_op.drop_index("ix_case_assignment_history_case_created")
    op.drop_table("case_assignment_history")

    with op.batch_alter_table("cases", schema=None) as batch_op:
        batch_op.drop_constraint("fk_cases_closed_by_users", type_="foreignkey")
        batch_op.drop_constraint("fk_cases_submitted_for_review_by_users", type_="foreignkey")
        batch_op.drop_constraint("fk_cases_lifecycle_updated_by_users", type_="foreignkey")
        batch_op.drop_column("closed_at")
        batch_op.drop_column("closed_by")
        batch_op.drop_column("closure_decision")
        batch_op.drop_column("submitted_for_review_at")
        batch_op.drop_column("submitted_for_review_by")
        batch_op.drop_column("lifecycle_updated_at")
        batch_op.drop_column("lifecycle_updated_by")
        batch_op.drop_column("lifecycle_reason")
        batch_op.drop_column("workflow_version")
        batch_op.drop_column("lifecycle_status")
