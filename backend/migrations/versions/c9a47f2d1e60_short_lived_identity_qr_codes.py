"""add short-lived identity QR codes

Revision ID: c9a47f2d1e60
Revises: b6d2f91a0c47
Create Date: 2026-12-02 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c9a47f2d1e60"
down_revision: Union[str, None] = "b6d2f91a0c47"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "identity_qr_codes",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        op.f("ix_identity_qr_codes_user_id"),
        "identity_qr_codes",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_identity_qr_codes_expires_at"),
        "identity_qr_codes",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_identity_qr_codes_expires_at"),
        table_name="identity_qr_codes",
    )
    op.drop_index(
        op.f("ix_identity_qr_codes_user_id"),
        table_name="identity_qr_codes",
    )
    op.drop_table("identity_qr_codes")
