"""series reales de los entrenos: modo Entrenar

Revision ID: d2a6f4b8e1c3
Revises: c9f1a7e3d2b8
Create Date: 2026-11-22 18:00:00

- workouts.duration_minutes: cuánto duró el entreno.
- workouts.routine_id: de qué rutina salió (si se borra la rutina, queda en NULL y el
  entreno sigue en el historial).
- workout_sets: cada serie hecha, con sus repeticiones y su peso (que puede cambiar de
  una serie a otra). Guarda también el nombre del ejercicio para que el historial se lea
  aunque el ejercicio se borre del catálogo.
Todo es opcional: los entrenos que ya había siguen valiendo.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "d2a6f4b8e1c3"
down_revision: Union[str, Sequence[str], None] = "c9f1a7e3d2b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workouts", sa.Column("duration_minutes", sa.Integer(), nullable=True))
    op.add_column("workouts", sa.Column("routine_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_workouts_routine_id", "workouts", "routines", ["routine_id"], ["id"], ondelete="SET NULL"
    )
    op.create_table(
        "workout_sets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workout_id", sa.Integer(), sa.ForeignKey("workouts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("exercise_id", sa.Integer(), sa.ForeignKey("exercises.id", ondelete="SET NULL"), nullable=True),
        sa.Column("exercise_name", sa.String(), nullable=False),
        sa.Column("set_number", sa.Integer(), nullable=False),
        sa.Column("reps", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Float(), nullable=True),
    )
    op.create_index("ix_workout_sets_id", "workout_sets", ["id"])
    op.create_index("ix_workout_sets_workout_id", "workout_sets", ["workout_id"])


def downgrade() -> None:
    op.drop_index("ix_workout_sets_workout_id", table_name="workout_sets")
    op.drop_index("ix_workout_sets_id", table_name="workout_sets")
    op.drop_table("workout_sets")
    op.drop_constraint("fk_workouts_routine_id", "workouts", type_="foreignkey")
    op.drop_column("workouts", "routine_id")
    op.drop_column("workouts", "duration_minutes")
