"""seed reference data

Revision ID: 0002_seed_reference
Revises: 893b14e9eab5
Create Date: 2026-12-21
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_seed_reference"
down_revision = "893b14e9eab5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    now = datetime.now(UTC)
    plans = sa.table(
        "plans",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("price", sa.Numeric),
        sa.column("duration_days", sa.Integer),
        sa.column("active", sa.Boolean),
        sa.column("sort_order", sa.Integer),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        plans,
        [
            {
                "id": uuid.uuid4(),
                "code": "MONTHLY",
                "name": "Monthly",
                "price": 700.00,
                "duration_days": 30,
                "active": True,
                "sort_order": 1,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": uuid.uuid4(),
                "code": "QUARTERLY",
                "name": "Quarterly",
                "price": 2000.00,
                "duration_days": 90,
                "active": True,
                "sort_order": 2,
                "created_at": now,
                "updated_at": now,
            },
        ],
    )

    settings = sa.table(
        "system_settings",
        sa.column("key", sa.String),
        sa.column("value", postgresql.JSONB),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    defaults = {
        "grace_days": 3,
        "qr_ttl_seconds": 60,
        "self_report_cutoff_hour": 20,
        "self_report_enabled": True,
        "crowd_min_weeks": 8,
        "crowd_min_records": 500,
        "merch_reservation_hours": 72,
        "member_idle_days": 30,
        "member_absolute_days": 90,
        "owner_idle_minutes": 120,
        "owner_absolute_hours": 8,
        "reauth_window_minutes": 10,
    }
    op.bulk_insert(
        settings,
        [{"key": k, "value": v, "updated_at": now} for k, v in defaults.items()],
    )

    exercises = sa.table(
        "exercises",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String),
        sa.column("muscle_group", sa.String),
        sa.column("equipment", sa.String),
        sa.column("instructions", sa.String),
        sa.column("active", sa.Boolean),
    )
    catalog = [
        ("Barbell Bench Press", "CHEST", "Barbell", "Flat bench press with controlled tempo."),
        ("Incline Dumbbell Press", "CHEST", "Dumbbells", "Press on a 30-degree incline bench."),
        ("Cable Fly", "CHEST", "Cable", "Controlled chest fly with slight elbow bend."),
        ("Lat Pulldown", "BACK", "Cable", "Pull bar to upper chest, control the return."),
        ("Barbell Row", "BACK", "Barbell", "Hinge forward, row to lower ribs."),
        ("Seated Cable Row", "BACK", "Cable", "Pull handle to abdomen, keep torso tall."),
        ("Overhead Press", "SHOULDERS", "Barbell", "Standing press with braced core."),
        ("Lateral Raise", "SHOULDERS", "Dumbbells", "Raise dumbbells to shoulder height."),
        ("Face Pull", "SHOULDERS", "Cable", "Pull rope toward face, elbows high."),
        ("Barbell Squat", "LEGS", "Barbell", "Squat to at least parallel with neutral spine."),
        ("Romanian Deadlift", "LEGS", "Barbell", "Hip hinge with soft knees."),
        ("Leg Press", "LEGS", "Machine", "Press through mid-foot, do not lock knees."),
        ("Walking Lunge", "LEGS", "Dumbbells", "Step forward and lower back knee."),
        ("Leg Curl", "LEGS", "Machine", "Curl heels toward glutes under control."),
        ("Standing Calf Raise", "LEGS", "Machine", "Rise onto toes, pause, lower slowly."),
        ("Barbell Curl", "ARMS", "Barbell", "Curl without swinging elbows forward."),
        ("Dumbbell Hammer Curl", "ARMS", "Dumbbells", "Neutral-grip curl."),
        ("Triceps Pushdown", "ARMS", "Cable", "Extend elbows fully, keep upper arms fixed."),
        ("Overhead Triceps Extension", "ARMS", "Dumbbell", "Lower weight behind head, extend."),
        ("Plank", "CORE", "Bodyweight", "Hold a straight line from head to heels."),
        ("Dead Bug", "CORE", "Bodyweight", "Alternate opposite arm and leg slowly."),
        ("Hanging Leg Raise", "CORE", "Bodyweight", "Raise legs with controlled tempo."),
        ("Treadmill Walk", "CARDIO", "Treadmill", "Brisk incline walk."),
        ("Rowing Machine", "CARDIO", "Rower", "Drive with legs, then pull."),
        ("Cycle", "CARDIO", "Stationary Bike", "Steady or interval cycling."),
    ]
    op.bulk_insert(
        exercises,
        [
            {
                "id": uuid.uuid4(),
                "name": name,
                "muscle_group": group,
                "equipment": equipment,
                "instructions": instructions,
                "active": True,
            }
            for name, group, equipment, instructions in catalog
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM plans WHERE code IN ('MONTHLY','QUARTERLY')")
    op.execute("DELETE FROM system_settings")
    op.execute("DELETE FROM exercises")
