"""datos de APIs externas: GIF y pasos de los ejercicios, nutrientes de los alimentos

Revision ID: b4e8c2d1f6a3
Revises: 7a3d9e1c4b2f
Create Date: 2026-11-21 21:00:00

Añade columnas (todas opcionales, así los datos que ya había siguen valiendo):
- exercises: instrucciones, material, nivel, GIF y el id del ejercicio en
  Free Exercise DB (único, para no importar dos veces el mismo).
- foods: azúcares, fibra, grasas saturadas, sal, marca, código de barras (único)
  e imagen, que vienen de Open Food Facts.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "b4e8c2d1f6a3"
down_revision: Union[str, Sequence[str], None] = "7a3d9e1c4b2f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("exercises", sa.Column("instructions", sa.Text(), nullable=True))
    op.add_column("exercises", sa.Column("equipment", sa.String(), nullable=True))
    op.add_column("exercises", sa.Column("level", sa.String(), nullable=True))
    op.add_column("exercises", sa.Column("gif_url", sa.String(), nullable=True))
    op.add_column("exercises", sa.Column("source_id", sa.String(), nullable=True))
    op.create_unique_constraint("uq_exercises_source_id", "exercises", ["source_id"])

    for columna in ("sugars", "fiber", "saturated_fat", "salt"):
        op.add_column("foods", sa.Column(columna, sa.Float(), nullable=True))
    op.add_column("foods", sa.Column("brand", sa.String(), nullable=True))
    op.add_column("foods", sa.Column("barcode", sa.String(), nullable=True))
    op.add_column("foods", sa.Column("image_url", sa.String(), nullable=True))
    op.create_unique_constraint("uq_foods_barcode", "foods", ["barcode"])


def downgrade() -> None:
    op.drop_constraint("uq_foods_barcode", "foods", type_="unique")
    for columna in ("image_url", "barcode", "brand", "salt", "saturated_fat", "fiber", "sugars"):
        op.drop_column("foods", columna)

    op.drop_constraint("uq_exercises_source_id", "exercises", type_="unique")
    for columna in ("source_id", "gif_url", "level", "equipment", "instructions"):
        op.drop_column("exercises", columna)
