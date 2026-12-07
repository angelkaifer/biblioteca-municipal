"""Lista de espera: al llegar el turno se aparta la copia y el socio la acepta; nunca se presta sola.

Revision ID: 0007
Revises: 0006

- avisos.aceptado_el: día en que el socio aceptó la copia apartada (NULL = aún por decidir).
  Al aceptar, fecha_limite pasa a ser el último día para recogerla.
- avisos.motivo se borra: ahora se aparta siempre, no solo cuando el socio tiene un impedimento;
  el impedimento se calcula al momento.
- ajustes_reservas: una única fila (id = 1) con los días para aceptar y para recoger. Si no
  existe, se usan los de fábrica (3 y 3).
- Tipos de aviso: se quita PRESTADA_DE_LISTA (y sus avisos y textos guardados) y se añaden
  RECORDATORIO_TURNO y ULTIMO_DIA_TURNO.
- Los avisos y préstamos existentes no se tocan: conservan su fecha límite y su fecha de salida.
- Vuelta atrás: borra los avisos y textos de los tipos nuevos, la tabla de plazos y aceptado_el,
  y repone motivo con un texto genérico. No vuelve a crear los avisos PRESTADA_DE_LISTA borrados.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ANTES = ("VENCE_PRONTO", "RETRASO", "COPIA_APARTADA", "PRESTADA_DE_LISTA", "RECOGER_MANANA", "CARGO", "CODIGO_ACCESO")
AHORA = (
    "VENCE_PRONTO",
    "RETRASO",
    "COPIA_APARTADA",
    "RECORDATORIO_TURNO",
    "ULTIMO_DIA_TURNO",
    "RECOGER_MANANA",
    "CARGO",
    "CODIGO_ACCESO",
)
MOTIVO_GENERICO = "Copia apartada por su turno en la lista de espera"


def _tipos(valores: tuple[str, ...]) -> str:
    return "tipo IN (" + ", ".join(f"'{v}'" for v in valores) + ")"


def _cambiar_tipos(valores: tuple[str, ...]) -> None:
    for tabla in ("notificaciones", "plantillas_aviso"):
        with op.batch_alter_table(tabla, schema=None) as batch_op:
            batch_op.drop_constraint(batch_op.f(f"ck_{tabla}_tipo"), type_="check")
            batch_op.create_check_constraint(batch_op.f(f"ck_{tabla}_tipo"), _tipos(valores))


def _borrar_tipos(*tipos: str) -> None:
    for tabla in ("notificaciones", "plantillas_aviso"):
        for tipo in tipos:
            op.execute(sa.text(f"DELETE FROM {tabla} WHERE tipo = :tipo").bindparams(tipo=tipo))


def upgrade() -> None:
    """Añade aceptado_el y ajustes_reservas, quita motivo y cambia los tipos de aviso."""
    with op.batch_alter_table("avisos", schema=None) as batch_op:
        batch_op.add_column(sa.Column("aceptado_el", sa.Date(), nullable=True))
        batch_op.drop_column("motivo")
        batch_op.create_check_constraint(
            batch_op.f("ck_avisos_aceptado_el"),
            "aceptado_el IS NULL OR (aceptado_el >= fecha AND aceptado_el <= fecha_limite)",
        )
    op.create_table(
        "ajustes_reservas",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("dias_para_aceptar", sa.Integer(), nullable=False),
        sa.Column("dias_para_recoger", sa.Integer(), nullable=False),
        sa.CheckConstraint("dias_para_aceptar BETWEEN 1 AND 14", name=op.f("ck_ajustes_reservas_dias_para_aceptar")),
        sa.CheckConstraint("dias_para_recoger BETWEEN 1 AND 14", name=op.f("ck_ajustes_reservas_dias_para_recoger")),
        sa.CheckConstraint("id = 1", name=op.f("ck_ajustes_reservas_una_fila")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ajustes_reservas")),
    )
    _borrar_tipos("PRESTADA_DE_LISTA")
    _cambiar_tipos(AHORA)


def downgrade() -> None:
    """Vuelve al esquema 0006 (ver la cabecera: se pierde qué avisos estaban aceptados)."""
    _borrar_tipos("RECORDATORIO_TURNO", "ULTIMO_DIA_TURNO")
    _cambiar_tipos(ANTES)
    op.drop_table("ajustes_reservas")
    with op.batch_alter_table("avisos", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_avisos_aceptado_el"), type_="check")
        batch_op.drop_column("aceptado_el")
        batch_op.add_column(sa.Column("motivo", sa.String(length=300), nullable=False, server_default=MOTIVO_GENERICO))
    with op.batch_alter_table("avisos", schema=None) as batch_op:
        batch_op.alter_column("motivo", server_default=None)
