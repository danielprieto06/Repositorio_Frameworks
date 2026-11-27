"""rutinas: planes de entrenamiento con ejercicios, series y días de la semana

Revision ID: 7a3d9e1c4b2f
Revises: 5c1f0e2a9b7d
Create Date: 2026-11-20 12:30:00

Crea dos tablas:
- routines: la rutina de un usuario (nombre, días que toca y objetivo)
- routine_exercises: cada ejercicio de la rutina con su orden, series,
  repeticiones, peso y descanso. Se borran con la rutina (ON DELETE CASCADE).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "7a3d9e1c4b2f"
down_revision: Union[str, Sequence[str], None] = "5c1f0e2a9b7d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "routines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("weekdays", sa.String(), nullable=False, server_default=""),
        sa.Column("goal", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_routines_id", "routines", ["id"])

    op.create_table(
        "routine_exercises",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "routine_id",
            sa.Integer(),
            sa.ForeignKey("routines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("exercise_id", sa.Integer(), sa.ForeignKey("exercises.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sets", sa.Integer(), nullable=False),
        sa.Column("reps", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=True),
        sa.Column("rest_seconds", sa.Integer(), nullable=True),
    )
    op.create_index("ix_routine_exercises_id", "routine_exercises", ["id"])


def downgrade() -> None:
    op.drop_index("ix_routine_exercises_id", table_name="routine_exercises")
    op.drop_table("routine_exercises")
    op.drop_index("ix_routines_id", table_name="routines")
    op.drop_table("routines")
