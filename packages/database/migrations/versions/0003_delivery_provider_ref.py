"""Add provider_ref to emergency alert deliveries for delivery-status webhooks.

Revision ID: 0003_delivery_provider_ref
Revises: 0002_seed_reference
Create Date: 2026-12-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_delivery_provider_ref"
down_revision = "0002_seed_reference"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("emergency_alert_deliveries", sa.Column("provider_ref", sa.String(length=200), nullable=True))
    op.create_index("ix_emergency_alert_deliveries_provider_ref", "emergency_alert_deliveries", ["provider_ref"])


def downgrade() -> None:
    op.drop_index("ix_emergency_alert_deliveries_provider_ref", table_name="emergency_alert_deliveries")
    op.drop_column("emergency_alert_deliveries", "provider_ref")
