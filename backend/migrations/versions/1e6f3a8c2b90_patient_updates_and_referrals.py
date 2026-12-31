"""add patient notifications and provider referrals

Revision ID: 1e6f3a8c2b90
Revises: c9a47f2d1e60
Create Date: 2026-12-31 12:30:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "1e6f3a8c2b90"
down_revision: Union[str, None] = "c9a47f2d1e60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "patient_notifications",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("event_key", sa.String(length=255), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("message", sa.String(length=1000), nullable=False),
        sa.Column("target_section", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "event_key", name="uq_patient_notification_event"),
    )
    op.create_index("ix_patient_notifications_user_id", "patient_notifications", ["user_id"])
    op.create_index("ix_patient_notifications_created_at", "patient_notifications", ["created_at"])
    op.create_index("ix_patient_notification_user_created", "patient_notifications", ["user_id", "created_at"])

    op.create_table(
        "referral_requests",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("patient_id", sa.String(), nullable=False),
        sa.Column("source_provider_id", sa.String(), nullable=False),
        sa.Column("source_organization_id", sa.String(), nullable=False),
        sa.Column("target_provider_id", sa.String(), nullable=False),
        sa.Column("target_organization_id", sa.String(), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("resource_types", sa.JSON(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("consent_id", sa.String(), nullable=True),
        sa.Column("response_reason", sa.String(length=1000), nullable=True),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("responded_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('REQUESTED', 'APPROVED', 'REJECTED', 'CANCELLED')",
            name="ck_referral_request_status",
        ),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["source_provider_id"], ["healthcare_providers.id"]),
        sa.ForeignKeyConstraint(["source_organization_id"], ["healthcare_organizations.id"]),
        sa.ForeignKeyConstraint(["target_provider_id"], ["healthcare_providers.id"]),
        sa.ForeignKeyConstraint(["target_organization_id"], ["healthcare_organizations.id"]),
        sa.ForeignKeyConstraint(["consent_id"], ["consents.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in (
        "patient_id", "source_provider_id", "source_organization_id",
        "target_provider_id", "target_organization_id", "status",
        "consent_id", "requested_at",
    ):
        op.create_index(f"ix_referral_requests_{column}", "referral_requests", [column])
    op.create_index("ix_referral_patient_status", "referral_requests", ["patient_id", "status"])
    op.create_index("ix_referral_source_status", "referral_requests", ["source_provider_id", "status"])
    op.create_index("ix_referral_target_status", "referral_requests", ["target_provider_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_referral_target_status", table_name="referral_requests")
    op.drop_index("ix_referral_source_status", table_name="referral_requests")
    op.drop_index("ix_referral_patient_status", table_name="referral_requests")
    for column in (
        "requested_at", "consent_id", "status", "target_organization_id",
        "target_provider_id", "source_organization_id", "source_provider_id",
        "patient_id",
    ):
        op.drop_index(f"ix_referral_requests_{column}", table_name="referral_requests")
    op.drop_table("referral_requests")
    op.drop_index("ix_patient_notification_user_created", table_name="patient_notifications")
    op.drop_index("ix_patient_notifications_created_at", table_name="patient_notifications")
    op.drop_index("ix_patient_notifications_user_id", table_name="patient_notifications")
    op.drop_table("patient_notifications")
