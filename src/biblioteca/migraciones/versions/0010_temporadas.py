"""Temporadas del plan de fidelidad: rutas de retos, premios por el camino y sellos.

Revision ID: 0010
Revises: 0009

- temporadas: nombre, fechas y puntos por completar la ruta.
- rutas_temporada y retos: una o varias rutas por tramo de edad, cada una con sus retos (tipo
  del catálogo, parámetro y cantidad), en orden.
- premios_ruta: casillas del recorrido (retos cumplidos -> descripción y puntos).
- sellos_temporada: sello de cada temporada completada; no se borra nunca.
- movimientos_puntos.temporada_id y casilla: los puntos de la ruta apuntan a su temporada y a
  la casilla alcanzada (como mucho uno por socio, temporada y casilla). Nuevo motivo RUTA.
- Vuelta atrás: borra las tablas nuevas y los apuntes RUTA.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from alembic.operations import BatchOperations

revision: str = "0010"
down_revision: Union[str, Sequence[str], None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MOTIVOS_ANTES = ("DEVOLUCION", "RESERVA", "ASISTENCIA", "VALORACION", "ANULACION")
TIPOS_RETO = (
    "MATERIA_NUEVA",
    "TIPO_OBRA",
    "SECCION",
    "OBRA_ANTERIOR",
    "ASISTENCIAS",
    "VALORACIONES",
    "DEVOLUCIONES_A_TIEMPO",
)
UN_ORIGEN_ANTES = "prestamo_id IS NULL OR inscripcion_id IS NULL"
UN_ORIGEN_AHORA = (
    "(prestamo_id IS NULL OR inscripcion_id IS NULL) AND "
    "(temporada_id IS NULL OR (prestamo_id IS NULL AND inscripcion_id IS NULL))"
)


def _en(columna: str, valores: tuple[str, ...]) -> str:
    return f"{columna} IN (" + ", ".join(f"'{v}'" for v in valores) + ")"


def _cambiar_checks(batch_op: BatchOperations, motivos: tuple[str, ...], un_origen: str) -> None:
    batch_op.drop_constraint(batch_op.f("ck_movimientos_puntos_motivo"), type_="check")
    batch_op.drop_constraint(batch_op.f("ck_movimientos_puntos_un_origen"), type_="check")
    batch_op.create_check_constraint(batch_op.f("ck_movimientos_puntos_motivo"), _en("motivo", motivos))
    batch_op.create_check_constraint(batch_op.f("ck_movimientos_puntos_un_origen"), un_origen)


def upgrade() -> None:
    """Crea las tablas de temporadas y enlaza los apuntes de la ruta."""
    op.create_table(
        "temporadas",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("nombre", sa.String(length=80), nullable=False),
        sa.Column("inicio", sa.Date(), nullable=False),
        sa.Column("fin", sa.Date(), nullable=False),
        sa.Column("puntos_final", sa.Integer(), nullable=False),
        sa.CheckConstraint("fin >= inicio", name=op.f("ck_temporadas_fechas")),
        sa.CheckConstraint("puntos_final BETWEEN 0 AND 200", name=op.f("ck_temporadas_puntos_final")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_temporadas")),
    )
    op.create_table(
        "rutas_temporada",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("temporada_id", sa.Integer(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=40), nullable=False),
        sa.Column("edad_minima", sa.Integer(), nullable=False),
        sa.Column("edad_maxima", sa.Integer(), nullable=True),
        sa.CheckConstraint("edad_minima BETWEEN 0 AND 120", name=op.f("ck_rutas_temporada_edad_minima")),
        sa.CheckConstraint(
            "edad_maxima IS NULL OR edad_maxima BETWEEN edad_minima AND 120",
            name=op.f("ck_rutas_temporada_edad_maxima"),
        ),
        sa.ForeignKeyConstraint(
            ["temporada_id"], ["temporadas.id"], name=op.f("fk_rutas_temporada_temporada_id_temporadas")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rutas_temporada")),
        sa.UniqueConstraint("temporada_id", "orden", name=op.f("uq_rutas_temporada_temporada_id_orden")),
    )
    op.create_table(
        "retos",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("ruta_id", sa.Integer(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("titulo", sa.String(length=80), nullable=False),
        sa.Column("tipo", sa.String(length=22), nullable=False),
        sa.Column("parametro", sa.String(length=12), nullable=True),
        sa.Column("cantidad", sa.Integer(), nullable=False),
        sa.CheckConstraint(_en("tipo", TIPOS_RETO), name=op.f("ck_retos_tipo")),
        sa.CheckConstraint("cantidad BETWEEN 1 AND 50", name=op.f("ck_retos_cantidad")),
        sa.ForeignKeyConstraint(["ruta_id"], ["rutas_temporada.id"], name=op.f("fk_retos_ruta_id_rutas_temporada")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_retos")),
        sa.UniqueConstraint("ruta_id", "orden", name=op.f("uq_retos_ruta_id_orden")),
    )
    op.create_table(
        "premios_ruta",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("temporada_id", sa.Integer(), nullable=False),
        sa.Column("retos", sa.Integer(), nullable=False),
        sa.Column("descripcion", sa.String(length=120), nullable=False),
        sa.Column("puntos", sa.Integer(), nullable=False),
        sa.CheckConstraint("retos BETWEEN 1 AND 12", name=op.f("ck_premios_ruta_retos")),
        sa.CheckConstraint("puntos BETWEEN 0 AND 100", name=op.f("ck_premios_ruta_puntos")),
        sa.ForeignKeyConstraint(
            ["temporada_id"], ["temporadas.id"], name=op.f("fk_premios_ruta_temporada_id_temporadas")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_premios_ruta")),
        sa.UniqueConstraint("temporada_id", "retos", name=op.f("uq_premios_ruta_temporada_id_retos")),
    )
    op.create_table(
        "sellos_temporada",
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("temporada_id", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_sellos_temporada_socio_id_socios")),
        sa.ForeignKeyConstraint(
            ["temporada_id"], ["temporadas.id"], name=op.f("fk_sellos_temporada_temporada_id_temporadas")
        ),
        sa.PrimaryKeyConstraint("socio_id", "temporada_id", name=op.f("pk_sellos_temporada")),
    )
    with op.batch_alter_table("movimientos_puntos", schema=None) as batch_op:
        batch_op.add_column(sa.Column("temporada_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("casilla", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            batch_op.f("fk_movimientos_puntos_temporada_id_temporadas"), "temporadas", ["temporada_id"], ["id"]
        )
        _cambiar_checks(batch_op, MOTIVOS_ANTES + ("RUTA",), UN_ORIGEN_AHORA)
        batch_op.create_check_constraint(
            batch_op.f("ck_movimientos_puntos_ruta"),
            "(motivo = 'RUTA') = (temporada_id IS NOT NULL AND casilla IS NOT NULL)",
        )
        batch_op.create_unique_constraint(
            batch_op.f("uq_movimientos_puntos_socio_id_temporada_id_casilla"), ["socio_id", "temporada_id", "casilla"]
        )


def downgrade() -> None:
    """Vuelve al esquema 0009 (ver la cabecera: se pierden temporadas, sellos y puntos de la ruta)."""
    op.execute(sa.text("DELETE FROM movimientos_puntos WHERE motivo = 'RUTA'"))
    with op.batch_alter_table("movimientos_puntos", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("uq_movimientos_puntos_socio_id_temporada_id_casilla"), type_="unique")
        batch_op.drop_constraint(batch_op.f("ck_movimientos_puntos_ruta"), type_="check")
        _cambiar_checks(batch_op, MOTIVOS_ANTES, UN_ORIGEN_ANTES)
        batch_op.drop_constraint(batch_op.f("fk_movimientos_puntos_temporada_id_temporadas"), type_="foreignkey")
        batch_op.drop_column("casilla")
        batch_op.drop_column("temporada_id")
    op.drop_table("sellos_temporada")
    op.drop_table("premios_ruta")
    op.drop_table("retos")
    op.drop_table("rutas_temporada")
    op.drop_table("temporadas")
