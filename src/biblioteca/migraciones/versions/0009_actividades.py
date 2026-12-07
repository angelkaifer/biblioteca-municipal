"""Actividades: ficha, inscripciones con lista de espera, asistencia, valoraciones y sus puntos.

Revision ID: 0009
Revises: 0008

- actividades: la ficha (título, categoría, horario con zona, lugar, público, edad, aforo...) y
  si está cancelada (con motivo e instante).
- inscripciones: una fila por socio y actividad (inscrito, en espera o de baja) y si asistió.
- valoraciones: de 1 a 5 estrellas y un comentario, una por inscripción.
- movimientos_puntos.inscripcion_id: los puntos por asistir y por valorar apuntan a su
  inscripción. Nuevo motivo ANULACION, el único con puntos negativos (se desmarcó una asistencia).
- ajustes_fidelidad.puntos_valoracion: puntos por valorar una actividad (5 de fábrica).
- Tipos de aviso nuevos: ACTIVIDAD_INSCRITO, PLAZA_ACTIVIDAD, ACTIVIDAD_CANCELADA,
  RECUERDA_ACTIVIDAD y VALORAR_ACTIVIDAD.
- Vuelta atrás: borra las tres tablas, los apuntes de actividades (asistencia, valoración y
  anulación) y los avisos y textos de los tipos nuevos.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TIPOS_ANTES = (
    "VENCE_PRONTO",
    "RETRASO",
    "COPIA_APARTADA",
    "RECORDATORIO_TURNO",
    "ULTIMO_DIA_TURNO",
    "RECOGER_MANANA",
    "CARGO",
    "CODIGO_ACCESO",
)
TIPOS_NUEVOS = (
    "ACTIVIDAD_INSCRITO",
    "PLAZA_ACTIVIDAD",
    "ACTIVIDAD_CANCELADA",
    "RECUERDA_ACTIVIDAD",
    "VALORAR_ACTIVIDAD",
)
MOTIVOS_ANTES = ("DEVOLUCION", "RESERVA")
MOTIVOS_NUEVOS = ("ASISTENCIA", "VALORACION", "ANULACION")
PUNTOS_ANTES = "puntos > 0"
PUNTOS_AHORA = "(motivo = 'ANULACION' AND puntos < 0) OR (motivo <> 'ANULACION' AND puntos > 0)"


def _en(columna: str, valores: tuple[str, ...]) -> str:
    return f"{columna} IN (" + ", ".join(f"'{v}'" for v in valores) + ")"


def _cambiar_tipos(valores: tuple[str, ...]) -> None:
    for tabla in ("notificaciones", "plantillas_aviso"):
        with op.batch_alter_table(tabla, schema=None) as batch_op:
            batch_op.drop_constraint(batch_op.f(f"ck_{tabla}_tipo"), type_="check")
            batch_op.create_check_constraint(batch_op.f(f"ck_{tabla}_tipo"), _en("tipo", valores))


def _cambiar_movimientos(motivos: tuple[str, ...], puntos: str) -> None:
    with op.batch_alter_table("movimientos_puntos", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_movimientos_puntos_motivo"), type_="check")
        batch_op.drop_constraint(batch_op.f("ck_movimientos_puntos_puntos"), type_="check")
        batch_op.create_check_constraint(batch_op.f("ck_movimientos_puntos_motivo"), _en("motivo", motivos))
        batch_op.create_check_constraint(batch_op.f("ck_movimientos_puntos_puntos"), puntos)


def upgrade() -> None:
    """Crea actividades, inscripciones y valoraciones y amplía puntos y avisos."""
    op.create_table(
        "actividades",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("titulo", sa.String(length=120), nullable=False),
        sa.Column("categoria", sa.String(length=40), nullable=False),
        sa.Column("inicio", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fin", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lugar", sa.String(length=80), nullable=False),
        sa.Column("descripcion", sa.String(length=2000), nullable=True),
        sa.Column("publico", sa.String(length=60), nullable=False),
        sa.Column("edad_minima", sa.Integer(), nullable=False),
        sa.Column("accesibilidad", sa.String(length=200), nullable=True),
        sa.Column("aforo", sa.Integer(), nullable=True),
        sa.Column("con_inscripcion", sa.Boolean(create_constraint=True, name="con_inscripcion"), nullable=False),
        sa.Column("horas_cierre", sa.Integer(), nullable=False),
        sa.Column("puntos_asistencia", sa.Integer(), nullable=False),
        sa.Column("estado", sa.String(length=10), nullable=False),
        sa.Column("motivo_cancelacion", sa.String(length=300), nullable=True),
        sa.Column("cancelada_el", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(estado = 'CANCELADA' AND motivo_cancelacion IS NOT NULL AND cancelada_el IS NOT NULL) OR "
            "(estado <> 'CANCELADA' AND motivo_cancelacion IS NULL AND cancelada_el IS NULL)",
            name=op.f("ck_actividades_cancelacion"),
        ),
        sa.CheckConstraint("aforo IS NULL OR aforo BETWEEN 1 AND 10000", name=op.f("ck_actividades_aforo")),
        sa.CheckConstraint("edad_minima BETWEEN 0 AND 99", name=op.f("ck_actividades_edad_minima")),
        sa.CheckConstraint("estado IN ('PUBLICADA', 'CANCELADA')", name=op.f("ck_actividades_estado")),
        sa.CheckConstraint("fin > inicio", name=op.f("ck_actividades_horario")),
        sa.CheckConstraint("horas_cierre BETWEEN 0 AND 72", name=op.f("ck_actividades_horas_cierre")),
        sa.CheckConstraint("puntos_asistencia BETWEEN 0 AND 100", name=op.f("ck_actividades_puntos_asistencia")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_actividades")),
    )
    op.create_index(op.f("ix_actividades_inicio"), "actividades", ["inicio"], unique=False)
    op.create_table(
        "inscripciones",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actividad_id", sa.Integer(), nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("creada", sa.DateTime(timezone=True), nullable=False),
        sa.Column("estado", sa.String(length=10), nullable=False),
        sa.Column("plaza_desde", sa.DateTime(timezone=True), nullable=True),
        sa.Column("desde_espera", sa.Boolean(create_constraint=True, name="desde_espera"), nullable=False),
        sa.Column("baja_el", sa.DateTime(timezone=True), nullable=True),
        sa.Column("asistio", sa.Boolean(create_constraint=True, name="asistio"), nullable=True),
        sa.CheckConstraint("(estado = 'INSCRITO') = (plaza_desde IS NOT NULL)", name=op.f("ck_inscripciones_plaza")),
        sa.CheckConstraint(
            "asistio IS NULL OR estado = 'INSCRITO'", name=op.f("ck_inscripciones_asistencia_con_plaza")
        ),
        sa.CheckConstraint("estado IN ('INSCRITO', 'EN_ESPERA', 'BAJA')", name=op.f("ck_inscripciones_estado")),
        sa.ForeignKeyConstraint(
            ["actividad_id"], ["actividades.id"], name=op.f("fk_inscripciones_actividad_id_actividades")
        ),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_inscripciones_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inscripciones")),
        sa.UniqueConstraint("actividad_id", "socio_id", name=op.f("uq_inscripciones_actividad_id_socio_id")),
    )
    op.create_index(op.f("ix_inscripciones_socio_id"), "inscripciones", ["socio_id"], unique=False)
    op.create_table(
        "valoraciones",
        sa.Column("inscripcion_id", sa.Integer(), nullable=False),
        sa.Column("estrellas", sa.Integer(), nullable=False),
        sa.Column("comentario", sa.String(length=1000), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.CheckConstraint("estrellas BETWEEN 1 AND 5", name=op.f("ck_valoraciones_estrellas")),
        sa.ForeignKeyConstraint(
            ["inscripcion_id"], ["inscripciones.id"], name=op.f("fk_valoraciones_inscripcion_id_inscripciones")
        ),
        sa.PrimaryKeyConstraint("inscripcion_id", name=op.f("pk_valoraciones")),
    )
    with op.batch_alter_table("movimientos_puntos", schema=None) as batch_op:
        batch_op.add_column(sa.Column("inscripcion_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            batch_op.f("fk_movimientos_puntos_inscripcion_id_inscripciones"),
            "inscripciones",
            ["inscripcion_id"],
            ["id"],
        )
        batch_op.create_check_constraint(
            batch_op.f("ck_movimientos_puntos_un_origen"), "prestamo_id IS NULL OR inscripcion_id IS NULL"
        )
    _cambiar_movimientos(MOTIVOS_ANTES + MOTIVOS_NUEVOS, PUNTOS_AHORA)
    with op.batch_alter_table("ajustes_fidelidad", schema=None) as batch_op:
        batch_op.add_column(sa.Column("puntos_valoracion", sa.Integer(), nullable=False, server_default="5"))
        batch_op.create_check_constraint(
            batch_op.f("ck_ajustes_fidelidad_puntos_valoracion"), "puntos_valoracion BETWEEN 0 AND 100"
        )
    _cambiar_tipos(TIPOS_ANTES + TIPOS_NUEVOS)


def downgrade() -> None:
    """Vuelve al esquema 0008 (ver la cabecera: se pierden actividades y sus puntos)."""
    for tabla in ("notificaciones", "plantillas_aviso"):
        op.execute(sa.text(f"DELETE FROM {tabla} WHERE " + _en("tipo", TIPOS_NUEVOS)))
    _cambiar_tipos(TIPOS_ANTES)
    with op.batch_alter_table("ajustes_fidelidad", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_ajustes_fidelidad_puntos_valoracion"), type_="check")
        batch_op.drop_column("puntos_valoracion")
    op.execute(sa.text("DELETE FROM movimientos_puntos WHERE " + _en("motivo", MOTIVOS_NUEVOS)))
    _cambiar_movimientos(MOTIVOS_ANTES, PUNTOS_ANTES)
    with op.batch_alter_table("movimientos_puntos", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_movimientos_puntos_un_origen"), type_="check")
        batch_op.drop_constraint(batch_op.f("fk_movimientos_puntos_inscripcion_id_inscripciones"), type_="foreignkey")
        batch_op.drop_column("inscripcion_id")
    op.drop_table("valoraciones")
    op.drop_index(op.f("ix_inscripciones_socio_id"), table_name="inscripciones")
    op.drop_table("inscripciones")
    op.drop_index(op.f("ix_actividades_inicio"), table_name="actividades")
    op.drop_table("actividades")
