"""Avisos al socio: bandeja de salida, plantillas, ajustes y suscripciones push.

Revision ID: 0005
Revises: 0004

- notificaciones: un registro por aviso y canal (clave única = idempotencia), con estado,
  intentos y próximo intento.
- plantillas_aviso: solo las plantillas que la biblioteca ha personalizado; las demás
  usan el texto por defecto del programa.
- ajustes_avisos: una única fila (id = 1) con el interruptor general y los plazos.
- suscripciones_push: navegadores del socio donde ha activado los avisos.
- socios.recordatorios: los socios existentes empiezan con los recordatorios activados.
- Vuelta atrás: borra las cuatro tablas y la columna (se pierde el registro de envíos).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea las tablas de avisos y añade socios.recordatorios."""
    op.create_table(
        "ajustes_avisos",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("activo", sa.Boolean(create_constraint=True, name="activo"), nullable=False),
        sa.Column("activo_desde", sa.Date(), nullable=True),
        sa.Column("ultima_diaria", sa.Date(), nullable=True),
        sa.Column("hora_envio", sa.Integer(), nullable=False),
        sa.Column("dias_antes_vencimiento", sa.Integer(), nullable=False),
        sa.Column("dias_entre_retrasos", sa.Integer(), nullable=False),
        sa.Column("max_avisos_retraso", sa.Integer(), nullable=False),
        sa.Column("avisar_recoger", sa.Boolean(create_constraint=True, name="avisar_recoger"), nullable=False),
        sa.Column("pie", sa.String(length=500), nullable=False),
        sa.Column("meses_conservar", sa.Integer(), nullable=False),
        sa.CheckConstraint("NOT activo OR activo_desde IS NOT NULL", name=op.f("ck_ajustes_avisos_activo_con_fecha")),
        sa.CheckConstraint("dias_antes_vencimiento BETWEEN 1 AND 30", name=op.f("ck_ajustes_avisos_dias_antes")),
        sa.CheckConstraint("dias_entre_retrasos BETWEEN 1 AND 30", name=op.f("ck_ajustes_avisos_dias_entre_retrasos")),
        sa.CheckConstraint("hora_envio BETWEEN 0 AND 23", name=op.f("ck_ajustes_avisos_hora")),
        sa.CheckConstraint("id = 1", name=op.f("ck_ajustes_avisos_una_fila")),
        sa.CheckConstraint("max_avisos_retraso BETWEEN 0 AND 10", name=op.f("ck_ajustes_avisos_max_retrasos")),
        sa.CheckConstraint("meses_conservar BETWEEN 1 AND 60", name=op.f("ck_ajustes_avisos_meses")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ajustes_avisos")),
    )
    op.create_table(
        "plantillas_aviso",
        sa.Column("tipo", sa.String(length=20), nullable=False),
        sa.Column("asunto", sa.String(length=150), nullable=False),
        sa.Column("cuerpo", sa.String(length=4000), nullable=False),
        sa.Column("texto_push", sa.String(length=120), nullable=False),
        sa.Column("activa", sa.Boolean(create_constraint=True, name="activa"), nullable=False),
        sa.CheckConstraint(
            "tipo IN ('VENCE_PRONTO', 'RETRASO', 'COPIA_APARTADA', 'RECOGER_MANANA', 'CARGO', 'CODIGO_ACCESO')",
            name=op.f("ck_plantillas_aviso_tipo"),
        ),
        sa.PrimaryKeyConstraint("tipo", name=op.f("pk_plantillas_aviso")),
    )
    op.create_table(
        "notificaciones",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("tipo", sa.String(length=20), nullable=False),
        sa.Column("canal", sa.String(length=10), nullable=False),
        sa.Column("clave", sa.String(length=200), nullable=False),
        sa.Column("datos", sa.JSON(), nullable=False),
        sa.Column("destino", sa.String(length=254), nullable=False),
        sa.Column("creada", sa.DateTime(timezone=True), nullable=False),
        sa.Column("estado", sa.String(length=12), nullable=False),
        sa.Column("intentos", sa.Integer(), nullable=False),
        sa.Column("proximo_intento", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ultimo_error", sa.String(length=500), nullable=True),
        sa.Column("enviada", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("canal IN ('EMAIL', 'PUSH')", name=op.f("ck_notificaciones_canal")),
        sa.CheckConstraint(
            "estado <> 'ENVIADA' OR enviada IS NOT NULL", name=op.f("ck_notificaciones_enviada_con_hora")
        ),
        sa.CheckConstraint(
            "estado <> 'PENDIENTE' OR proximo_intento IS NOT NULL", name=op.f("ck_notificaciones_pendiente_con_hora")
        ),
        sa.CheckConstraint(
            "estado IN ('PENDIENTE', 'ENVIADA', 'FALLIDA', 'DESCARTADA')", name=op.f("ck_notificaciones_estado")
        ),
        sa.CheckConstraint(
            "tipo IN ('VENCE_PRONTO', 'RETRASO', 'COPIA_APARTADA', 'RECOGER_MANANA', 'CARGO', 'CODIGO_ACCESO')",
            name=op.f("ck_notificaciones_tipo"),
        ),
        sa.CheckConstraint("intentos BETWEEN 0 AND 5", name=op.f("ck_notificaciones_intentos")),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_notificaciones_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notificaciones")),
        sa.UniqueConstraint("clave", name=op.f("uq_notificaciones_clave")),
    )
    with op.batch_alter_table("notificaciones", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_notificaciones_estado_proximo_intento"), ["estado", "proximo_intento"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_notificaciones_socio_id"), ["socio_id"], unique=False)

    op.create_table(
        "suscripciones_push",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("endpoint", sa.String(length=1000), nullable=False),
        sa.Column("p256dh", sa.String(length=200), nullable=False),
        sa.Column("auth", sa.String(length=200), nullable=False),
        sa.Column("dispositivo", sa.String(length=100), nullable=False),
        sa.Column("creada", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_suscripciones_push_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suscripciones_push")),
        sa.UniqueConstraint("endpoint", name=op.f("uq_suscripciones_push_endpoint")),
    )
    with op.batch_alter_table("suscripciones_push", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_suscripciones_push_socio_id"), ["socio_id"], unique=False)

    with op.batch_alter_table("socios", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "recordatorios",
                sa.Boolean(create_constraint=True, name="recordatorios"),
                server_default=sa.true(),
                nullable=False,
            )
        )


def downgrade() -> None:
    """Borra las tablas de avisos y la columna socios.recordatorios."""
    with op.batch_alter_table("socios", schema=None) as batch_op:
        if op.get_bind().dialect.name == "sqlite":
            # Postgres tiene booleanos de verdad y no crea este CHECK; SQLite sí, y al recrear la
            # tabla sin la columna el CHECK que la nombra fallaría.
            batch_op.drop_constraint(batch_op.f("ck_socios_recordatorios"), type_="check")
        batch_op.drop_column("recordatorios")

    with op.batch_alter_table("suscripciones_push", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_suscripciones_push_socio_id"))

    op.drop_table("suscripciones_push")
    with op.batch_alter_table("notificaciones", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_notificaciones_socio_id"))
        batch_op.drop_index(batch_op.f("ix_notificaciones_estado_proximo_intento"))

    op.drop_table("notificaciones")
    op.drop_table("plantillas_aviso")
    op.drop_table("ajustes_avisos")
