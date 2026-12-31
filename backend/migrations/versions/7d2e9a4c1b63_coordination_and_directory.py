"""add appointment, reconciliation, correction, and directory data

Revision ID: 7d2e9a4c1b63
Revises: 1e6f3a8c2b90
Create Date: 2026-12-31 18:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7d2e9a4c1b63"
down_revision: Union[str, None] = "1e6f3a8c2b90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_json_list(table: str, column: str) -> None:
    op.add_column(table, sa.Column(column, sa.JSON(), nullable=True))
    op.execute(sa.text(f"UPDATE {table} SET {column} = '[]' WHERE {column} IS NULL"))
    op.alter_column(table, column, existing_type=sa.JSON(), nullable=False)


def upgrade() -> None:
    op.add_column("healthcare_organizations", sa.Column("description", sa.String(length=1200), nullable=True))
    op.add_column("healthcare_organizations", sa.Column("website", sa.String(length=300), nullable=True))
    _add_json_list("healthcare_organizations", "services")
    _add_json_list("healthcare_providers", "languages_spoken")
    _add_json_list("healthcare_providers", "services")
    _add_json_list("healthcare_providers", "availability")

    op.create_table(
        "appointments",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("patient_id", sa.String(), nullable=False),
        sa.Column("provider_id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(), nullable=True),
        sa.Column("proposed_by_id", sa.String(), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("response_reason", sa.String(length=1000), nullable=True),
        sa.Column("cancelled_by_id", sa.String(), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=1000), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("responded_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('REQUESTED', 'ACCEPTED', 'RESCHEDULE_REQUESTED', 'DECLINED', 'CANCELLED')",
            name="ck_appointment_status",
        ),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["provider_id"], ["healthcare_providers.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["healthcare_organizations.id"]),
        sa.ForeignKeyConstraint(["proposed_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["cancelled_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("patient_id", "provider_id", "organization_id", "status", "requested_at"):
        op.create_index(f"ix_appointments_{column}", "appointments", [column])
    op.create_index(
        "ix_appointment_provider_status_time",
        "appointments",
        ["provider_id", "status", "scheduled_at"],
    )
    op.create_index(
        "ix_appointment_patient_status_time",
        "appointments",
        ["patient_id", "status", "scheduled_at"],
    )

    op.create_table(
        "medication_review_flags",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("prescription_id", sa.String(), nullable=False),
        sa.Column("patient_id", sa.String(), nullable=False),
        sa.Column("provider_id", sa.String(), nullable=False),
        sa.Column("flag_type", sa.String(length=32), nullable=False),
        sa.Column("patient_note", sa.String(length=1000), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("provider_response", sa.String(length=1000), nullable=True),
        sa.Column("reviewed_by_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "flag_type IN ('POSSIBLE_DUPLICATE', 'OUTDATED', 'OTHER')",
            name="ck_medication_review_flag_type",
        ),
        sa.CheckConstraint("status IN ('OPEN', 'REVIEWED')", name="ck_medication_review_flag_status"),
        sa.ForeignKeyConstraint(["prescription_id"], ["prescriptions.id"]),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["provider_id"], ["healthcare_providers.id"]),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("prescription_id", "patient_id", "provider_id", "status", "created_at"):
        op.create_index(f"ix_medication_review_flags_{column}", "medication_review_flags", [column])
    op.create_index(
        "ix_medication_review_provider_status",
        "medication_review_flags",
        ["provider_id", "status"],
    )
    op.create_index(
        "ix_medication_review_patient_created",
        "medication_review_flags",
        ["patient_id", "created_at"],
    )

    op.create_table(
        "record_correction_requests",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("patient_id", sa.String(), nullable=False),
        sa.Column("provider_id", sa.String(), nullable=False),
        sa.Column("record_type", sa.String(length=32), nullable=False),
        sa.Column("record_id", sa.String(), nullable=False),
        sa.Column("requested_correction", sa.String(length=2000), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("provider_response", sa.String(length=2000), nullable=True),
        sa.Column("reviewed_by_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("responded_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "record_type IN ('PRESCRIPTION', 'DIAGNOSTIC_REPORT')",
            name="ck_record_correction_type",
        ),
        sa.CheckConstraint(
            "status IN ('REQUESTED', 'ACCEPTED', 'DECLINED')",
            name="ck_record_correction_status",
        ),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["provider_id"], ["healthcare_providers.id"]),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("patient_id", "provider_id", "record_id", "status", "created_at"):
        op.create_index(f"ix_record_correction_requests_{column}", "record_correction_requests", [column])
    op.create_index(
        "ix_correction_provider_status",
        "record_correction_requests",
        ["provider_id", "status"],
    )
    op.create_index(
        "ix_correction_patient_created",
        "record_correction_requests",
        ["patient_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_correction_patient_created", table_name="record_correction_requests")
    op.drop_index("ix_correction_provider_status", table_name="record_correction_requests")
    for column in ("created_at", "status", "record_id", "provider_id", "patient_id"):
        op.drop_index(f"ix_record_correction_requests_{column}", table_name="record_correction_requests")
    op.drop_table("record_correction_requests")

    op.drop_index("ix_medication_review_patient_created", table_name="medication_review_flags")
    op.drop_index("ix_medication_review_provider_status", table_name="medication_review_flags")
    for column in ("created_at", "status", "provider_id", "patient_id", "prescription_id"):
        op.drop_index(f"ix_medication_review_flags_{column}", table_name="medication_review_flags")
    op.drop_table("medication_review_flags")

    op.drop_index("ix_appointment_patient_status_time", table_name="appointments")
    op.drop_index("ix_appointment_provider_status_time", table_name="appointments")
    for column in ("requested_at", "status", "organization_id", "provider_id", "patient_id"):
        op.drop_index(f"ix_appointments_{column}", table_name="appointments")
    op.drop_table("appointments")

    op.drop_column("healthcare_providers", "availability")
    op.drop_column("healthcare_providers", "services")
    op.drop_column("healthcare_providers", "languages_spoken")
    op.drop_column("healthcare_organizations", "services")
    op.drop_column("healthcare_organizations", "website")
    op.drop_column("healthcare_organizations", "description")
