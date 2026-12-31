"""add location coordinates to healthcare organizations

Revision ID: b6d2f91a0c47
Revises: e8d1a4c7b2f5
Create Date: 2026-12-02 00:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b6d2f91a0c47"
down_revision: Union[str, None] = "e8d1a4c7b2f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "healthcare_organizations",
        sa.Column("latitude", sa.Float(), nullable=True),
    )
    op.add_column(
        "healthcare_organizations",
        sa.Column("longitude", sa.Float(), nullable=True),
    )
    op.create_index(
        "ix_healthcare_organization_location",
        "healthcare_organizations",
        ["latitude", "longitude"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_healthcare_organization_location",
        table_name="healthcare_organizations",
    )
    op.drop_column("healthcare_organizations", "longitude")
    op.drop_column("healthcare_organizations", "latitude")
