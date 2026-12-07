"""Aviso al socio cuando la copia que esperaba se le presta sola desde la lista de espera.

Revision ID: 0006
Revises: 0005

- prestamos.desde_lista: marca los préstamos hechos solos al primero de la lista de espera.
  Los existentes quedan en false (no se sabe cuáles fueron; y son anteriores a los avisos).
- Nuevo tipo de aviso PRESTADA_DE_LISTA: se amplía el CHECK de tipo en notificaciones y
  plantillas_aviso.
- Vuelta atrás: borra los avisos y textos de ese tipo, restaura los CHECK y quita la columna.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ANTES = ("VENCE_PRONTO", "RETRASO", "COPIA_APARTADA", "RECOGER_MANANA", "CARGO", "CODIGO_ACCESO")
AHORA = ("VENCE_PRONTO", "RETRASO", "COPIA_APARTADA", "PRESTADA_DE_LISTA", "RECOGER_MANANA", "CARGO", "CODIGO_ACCESO")


def _tipos(valores: tuple[str, ...]) -> str:
    return "tipo IN (" + ", ".join(f"'{v}'" for v in valores) + ")"


def _cambiar_tipos(valores: tuple[str, ...]) -> None:
    for tabla in ("notificaciones", "plantillas_aviso"):
        with op.batch_alter_table(tabla, schema=None) as batch_op:
            batch_op.drop_constraint(batch_op.f(f"ck_{tabla}_tipo"), type_="check")
            batch_op.create_check_constraint(batch_op.f(f"ck_{tabla}_tipo"), _tipos(valores))


def upgrade() -> None:
    """Añade prestamos.desde_lista y el tipo PRESTADA_DE_LISTA."""
    with op.batch_alter_table("prestamos", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "desde_lista",
                sa.Boolean(create_constraint=True, name="desde_lista"),
                server_default=sa.false(),
                nullable=False,
            )
        )
    _cambiar_tipos(AHORA)


def downgrade() -> None:
    """Quita el tipo PRESTADA_DE_LISTA (y sus avisos y textos) y la columna desde_lista."""
    op.execute("DELETE FROM notificaciones WHERE tipo = 'PRESTADA_DE_LISTA'")
    op.execute("DELETE FROM plantillas_aviso WHERE tipo = 'PRESTADA_DE_LISTA'")
    _cambiar_tipos(ANTES)
    with op.batch_alter_table("prestamos", schema=None) as batch_op:
        if op.get_bind().dialect.name == "sqlite":
            # Postgres tiene booleanos de verdad y no crea este CHECK; SQLite sí.
            batch_op.drop_constraint(batch_op.f("ck_prestamos_desde_lista"), type_="check")
        batch_op.drop_column("desde_lista")
