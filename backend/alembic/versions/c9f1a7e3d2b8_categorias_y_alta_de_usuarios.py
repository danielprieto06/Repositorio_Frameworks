"""categoría de los alimentos y fecha de alta de los usuarios

Revision ID: c9f1a7e3d2b8
Revises: b4e8c2d1f6a3
Create Date: 2026-11-21 22:00:00

- foods.category: grupo del alimento ("proteinas", "cereales", "frutas"...). Lo tienen
  los alimentos básicos del catálogo (app/data/alimentos_base.json) y permite filtrar
  en la app. Los importados de Open Food Facts y los creados a mano pueden dejarlo vacío.
- users.created_at: cuándo se creó la cuenta. El panel del administrador lo usa para
  contar las cuentas nuevas de la semana. Las cuentas que ya existían toman la fecha
  de hoy (server_default), porque no se sabe cuándo se crearon.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c9f1a7e3d2b8"
down_revision: Union[str, Sequence[str], None] = "b4e8c2d1f6a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("foods", sa.Column("category", sa.String(), nullable=True))
    op.add_column(
        "users",
        sa.Column("created_at", sa.DateTime(), nullable=True, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_column("users", "created_at")
    op.drop_column("foods", "category")
