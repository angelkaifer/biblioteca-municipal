"""Protección de datos: tutor de los menores, anonimización y plazos de conservación.

Revision ID: 0011
Revises: 0010

- socios: tutor (nombre, documento, relación, email y teléfono), día de la baja, día de la
  anonimización y tramo de edad que se conserva. Documento, fecha de nacimiento y email pueden
  faltar, pero solo en un socio anonimizado (CHECK datos_personales). Los socios que ya estaban
  de baja toman como día de baja el de la migración: el plazo para anonimizarlos empieza hoy.
- ajustes_privacidad: una fila con los plazos (meses para anonimizar tras la baja, meses de
  historial, años con el carnet caducado), el texto informativo y el contacto del DPD.
- Tipo de aviso nuevo: BAJA_INACTIVIDAD.
- Vuelta atrás: solo si no hay ningún socio anonimizado (sus datos ya no existen y la columna
  documento volvería a ser obligatoria). Se pierden los tutores y los ajustes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: Union[str, Sequence[str], None] = "0010"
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
    "ACTIVIDAD_INSCRITO",
    "PLAZA_ACTIVIDAD",
    "ACTIVIDAD_CANCELADA",
    "RECUERDA_ACTIVIDAD",
    "VALORAR_ACTIVIDAD",
)
TIPOS_AHORA = TIPOS_ANTES + ("BAJA_INACTIVIDAD",)
SOCIO_IDENTIFICADO = (
    "(anonimizado_el IS NULL AND tramo IS NULL AND documento IS NOT NULL "
    "AND fecha_nacimiento IS NOT NULL AND email IS NOT NULL)"
)
SOCIO_ANONIMO = (
    "(anonimizado_el IS NOT NULL AND tramo IS NOT NULL AND documento IS NULL "
    "AND fecha_nacimiento IS NULL AND email IS NULL AND telefono IS NULL AND dir_via IS NULL "
    "AND tutor_nombre IS NULL)"
)
CHECKS_SOCIOS = {
    "tramo": "tramo IN ('INFANTIL', 'ADULTO', 'MAYOR')",
    "baja_el": "(estado = 'BAJA') = (baja_el IS NOT NULL)",
    "datos_personales": SOCIO_IDENTIFICADO + " OR " + SOCIO_ANONIMO,
    "tutor_completo": (
        "(tutor_nombre IS NULL AND tutor_documento IS NULL AND tutor_relacion IS NULL "
        "AND tutor_email IS NULL) OR (tutor_nombre IS NOT NULL AND tutor_documento IS NOT NULL "
        "AND tutor_relacion IS NOT NULL)"
    ),
    "tutor_contacto": "tutor_telefono IS NULL OR tutor_email IS NOT NULL",
}
OBLIGATORIAS = (("documento", sa.String(length=9)), ("fecha_nacimiento", sa.Date()), ("email", sa.String(length=254)))


def _en(columna: str, valores: tuple[str, ...]) -> str:
    return f"{columna} IN (" + ", ".join(f"'{v}'" for v in valores) + ")"


def _cambiar_tipos(valores: tuple[str, ...]) -> None:
    for tabla in ("notificaciones", "plantillas_aviso"):
        with op.batch_alter_table(tabla, schema=None) as batch_op:
            batch_op.drop_constraint(batch_op.f(f"ck_{tabla}_tipo"), type_="check")
            batch_op.create_check_constraint(batch_op.f(f"ck_{tabla}_tipo"), _en("tipo", valores))


def upgrade() -> None:
    """Añade tutor y anonimización a socios, la tabla de ajustes y el aviso de baja por inactividad."""
    with op.batch_alter_table("socios", schema=None) as batch_op:
        batch_op.add_column(sa.Column("tutor_nombre", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("tutor_documento", sa.String(length=9), nullable=True))
        batch_op.add_column(sa.Column("tutor_relacion", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("tutor_email", sa.String(length=254), nullable=True))
        batch_op.add_column(sa.Column("tutor_telefono", sa.String(length=9), nullable=True))
        batch_op.add_column(sa.Column("baja_el", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("anonimizado_el", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("tramo", sa.String(length=8), nullable=True))
        for columna, tipo in OBLIGATORIAS:
            batch_op.alter_column(columna, existing_type=tipo, nullable=True)
    op.execute(sa.text("UPDATE socios SET baja_el = CURRENT_DATE WHERE estado = 'BAJA'"))
    with op.batch_alter_table("socios", schema=None) as batch_op:
        for nombre, condicion in CHECKS_SOCIOS.items():
            batch_op.create_check_constraint(batch_op.f(f"ck_socios_{nombre}"), condicion)

    op.create_table(
        "ajustes_privacidad",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("meses_anonimizar_baja", sa.Integer(), nullable=False),
        sa.Column("meses_historial", sa.Integer(), nullable=True),
        sa.Column("anios_carnet_caducado", sa.Integer(), nullable=True),
        sa.Column("texto_informativo", sa.String(length=8000), nullable=True),
        sa.Column("contacto_dpd", sa.String(length=300), nullable=True),
        sa.Column("ultima_ejecucion", sa.Date(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_ajustes_privacidad_una_fila")),
        sa.CheckConstraint(
            "meses_anonimizar_baja BETWEEN 0 AND 72", name=op.f("ck_ajustes_privacidad_meses_anonimizar_baja")
        ),
        sa.CheckConstraint(
            "meses_historial IS NULL OR meses_historial BETWEEN 12 AND 240",
            name=op.f("ck_ajustes_privacidad_meses_historial"),
        ),
        sa.CheckConstraint(
            "anios_carnet_caducado IS NULL OR anios_carnet_caducado BETWEEN 1 AND 20",
            name=op.f("ck_ajustes_privacidad_anios_carnet_caducado"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ajustes_privacidad")),
    )
    _cambiar_tipos(TIPOS_AHORA)


def downgrade() -> None:
    """Vuelve al esquema 0010 si no hay socios anonimizados (ver la cabecera)."""
    anonimizados = op.get_bind().execute(sa.text("SELECT COUNT(*) FROM socios WHERE anonimizado_el IS NOT NULL"))
    if anonimizados.scalar_one():
        raise RuntimeError(
            "Hay socios anonimizados: sus datos ya no existen y el esquema 0010 los exige. "
            "Restaura una copia de seguridad anterior a la migración 0011."
        )
    for tabla in ("notificaciones", "plantillas_aviso"):
        op.execute(sa.text(f"DELETE FROM {tabla} WHERE tipo = 'BAJA_INACTIVIDAD'"))
    _cambiar_tipos(TIPOS_ANTES)
    op.drop_table("ajustes_privacidad")
    with op.batch_alter_table("socios", schema=None) as batch_op:
        for nombre in CHECKS_SOCIOS:
            batch_op.drop_constraint(batch_op.f(f"ck_socios_{nombre}"), type_="check")
    with op.batch_alter_table("socios", schema=None) as batch_op:
        for columna, tipo in OBLIGATORIAS:
            batch_op.alter_column(columna, existing_type=tipo, nullable=False)
        for columna in (
            "tramo",
            "anonimizado_el",
            "baja_el",
            "tutor_telefono",
            "tutor_email",
            "tutor_relacion",
            "tutor_documento",
            "tutor_nombre",
        ):
            batch_op.drop_column(columna)
