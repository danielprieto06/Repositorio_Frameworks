"""cifrar datos sensibles y añadir fecha de nacimiento

Revision ID: 5c1f0e2a9b7d
Revises: 443ca17f7983
Create Date: 2026-11-19 16:00:00

- progress.weight y progress.height pasan de número a texto cifrado.
  Las mediciones que ya existían se cifran aquí mismo.
- users.birth_date: nueva columna, también cifrada.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.crypto import decrypt, encrypt

revision: str = "5c1f0e2a9b7d"
down_revision: Union[str, Sequence[str], None] = "443ca17f7983"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("birth_date", sa.Text(), nullable=True))

    # 1. Número → texto (72.5 pasa a '72.5')
    for columna in ("weight", "height"):
        op.alter_column(
            "progress", columna,
            type_=sa.Text(),
            postgresql_using=f"{columna}::text",
        )

    # 2. Cifrar las mediciones existentes
    conexion = op.get_bind()
    filas = conexion.execute(sa.text("SELECT id, weight, height FROM progress")).fetchall()
    for fila in filas:
        conexion.execute(
            sa.text("UPDATE progress SET weight = :peso, height = :altura WHERE id = :id"),
            {
                "id": fila.id,
                "peso": None if fila.weight is None else encrypt(repr(float(fila.weight))),
                "altura": None if fila.height is None else encrypt(repr(float(fila.height))),
            },
        )


def downgrade() -> None:
    # Descifrar y volver a columnas numéricas
    conexion = op.get_bind()
    filas = conexion.execute(sa.text("SELECT id, weight, height FROM progress")).fetchall()
    for fila in filas:
        conexion.execute(
            sa.text("UPDATE progress SET weight = :peso, height = :altura WHERE id = :id"),
            {
                "id": fila.id,
                "peso": None if fila.weight is None else decrypt(fila.weight),
                "altura": None if fila.height is None else decrypt(fila.height),
            },
        )
    for columna in ("weight", "height"):
        op.alter_column(
            "progress", columna,
            type_=sa.Float(),
            postgresql_using=f"{columna}::double precision",
        )

    op.drop_column("users", "birth_date")
