"""Plan de fidelidad (nivel): reglas, niveles, apuntes de puntos y contador de renovaciones.

Revision ID: 0008
Revises: 0007

- prestamos.renovado (sí/no) pasa a prestamos.renovaciones (0 a 5): un nivel puede dar más
  de una renovación. Los préstamos renovados quedan con 1.
- ajustes_fidelidad: una única fila (id = 1) con puntos y topes. Si no existe, se usan los de
  fábrica (25 por año hasta 20 años, 10 por devolución, 5 por reserva, 100 por semana,
  12 meses de uso, un sello cada 5 años).
- niveles_fidelidad: los niveles y sus beneficios. Vacía hasta que se guarden las reglas
  (mientras tanto, los cuatro de fábrica).
- movimientos_puntos: apuntes inmutables de puntos de uso. Se rellenan con el histórico, para
  que todos los socios empiecen con lo que ya han hecho: 10 puntos por cada préstamo devuelto
  a tiempo y sin cargo (en el día de la devolución) y 5 por cada copia recogida de la lista de
  espera (en el día del préstamo). Son los valores de fábrica.
- Vuelta atrás: borra las tres tablas (con los apuntes) y deja renovado = sí en los préstamos
  con alguna renovación.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PUNTOS_DEVOLUCION = 10
PUNTOS_RESERVA = 5


def upgrade() -> None:
    """Crea las tablas del plan, cambia renovado por renovaciones y apunta los puntos del histórico."""
    with op.batch_alter_table("prestamos", schema=None) as batch_op:
        batch_op.add_column(sa.Column("renovaciones", sa.Integer(), nullable=False, server_default="0"))
    op.execute(sa.text("UPDATE prestamos SET renovaciones = 1 WHERE renovado"))
    with op.batch_alter_table("prestamos", schema=None) as batch_op:
        if op.get_bind().dialect.name == "sqlite":  # Postgres tiene booleanos de verdad: no hay CHECK que quitar.
            batch_op.drop_constraint(batch_op.f("ck_prestamos_renovado"), type_="check")
        batch_op.drop_column("renovado")
        batch_op.create_check_constraint(batch_op.f("ck_prestamos_renovaciones"), "renovaciones BETWEEN 0 AND 5")

    op.create_table(
        "ajustes_fidelidad",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("puntos_por_anio", sa.Integer(), nullable=False),
        sa.Column("tope_anios", sa.Integer(), nullable=False),
        sa.Column("puntos_devolucion", sa.Integer(), nullable=False),
        sa.Column("puntos_reserva", sa.Integer(), nullable=False),
        sa.Column("tope_semanal", sa.Integer(), nullable=False),
        sa.Column("meses_uso", sa.Integer(), nullable=False),
        sa.Column("anios_por_sello", sa.Integer(), nullable=False),
        sa.CheckConstraint("anios_por_sello BETWEEN 1 AND 25", name=op.f("ck_ajustes_fidelidad_anios_por_sello")),
        sa.CheckConstraint("id = 1", name=op.f("ck_ajustes_fidelidad_una_fila")),
        sa.CheckConstraint("meses_uso BETWEEN 1 AND 36", name=op.f("ck_ajustes_fidelidad_meses_uso")),
        sa.CheckConstraint("puntos_devolucion BETWEEN 0 AND 100", name=op.f("ck_ajustes_fidelidad_puntos_devolucion")),
        sa.CheckConstraint("puntos_por_anio BETWEEN 0 AND 100", name=op.f("ck_ajustes_fidelidad_puntos_por_anio")),
        sa.CheckConstraint("puntos_reserva BETWEEN 0 AND 100", name=op.f("ck_ajustes_fidelidad_puntos_reserva")),
        sa.CheckConstraint("tope_anios BETWEEN 0 AND 50", name=op.f("ck_ajustes_fidelidad_tope_anios")),
        sa.CheckConstraint("tope_semanal BETWEEN 1 AND 1000", name=op.f("ck_ajustes_fidelidad_tope_semanal")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ajustes_fidelidad")),
    )
    op.create_table(
        "niveles_fidelidad",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("nombre", sa.String(length=40), nullable=False),
        sa.Column("desde", sa.Integer(), nullable=False),
        sa.Column("prestamos_extra", sa.Integer(), nullable=False),
        sa.Column("renovaciones_extra", sa.Integer(), nullable=False),
        sa.Column("dias_extra_recoger", sa.Integer(), nullable=False),
        sa.CheckConstraint("desde >= 0", name=op.f("ck_niveles_fidelidad_desde")),
        sa.CheckConstraint("dias_extra_recoger BETWEEN 0 AND 7", name=op.f("ck_niveles_fidelidad_dias_extra_recoger")),
        sa.CheckConstraint("prestamos_extra BETWEEN 0 AND 5", name=op.f("ck_niveles_fidelidad_prestamos_extra")),
        sa.CheckConstraint("renovaciones_extra BETWEEN 0 AND 4", name=op.f("ck_niveles_fidelidad_renovaciones_extra")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_niveles_fidelidad")),
        sa.UniqueConstraint("desde", name=op.f("uq_niveles_fidelidad_desde")),
        sa.UniqueConstraint("nombre", name=op.f("uq_niveles_fidelidad_nombre")),
    )
    op.create_table(
        "movimientos_puntos",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("prestamo_id", sa.Integer(), nullable=True),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("motivo", sa.String(length=12), nullable=False),
        sa.Column("puntos", sa.Integer(), nullable=False),
        sa.CheckConstraint("motivo IN ('DEVOLUCION', 'RESERVA')", name=op.f("ck_movimientos_puntos_motivo")),
        sa.CheckConstraint("puntos > 0", name=op.f("ck_movimientos_puntos_puntos")),
        sa.ForeignKeyConstraint(
            ["prestamo_id"], ["prestamos.id"], name=op.f("fk_movimientos_puntos_prestamo_id_prestamos")
        ),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_movimientos_puntos_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_movimientos_puntos")),
        sa.UniqueConstraint("prestamo_id", "motivo", name=op.f("uq_movimientos_puntos_prestamo_id_motivo")),
    )
    op.create_index("ix_movimientos_puntos_socio_fecha", "movimientos_puntos", ["socio_id", "fecha"], unique=False)

    # Todos participan desde el alta: lo ya hecho cuenta (mismas reglas que al devolver y al recoger).
    op.execute(
        sa.text(
            "INSERT INTO movimientos_puntos (socio_id, prestamo_id, fecha, motivo, puntos) "
            "SELECT socio_id, id, fecha_devolucion, 'DEVOLUCION', :puntos FROM prestamos "
            "WHERE fecha_devolucion IS NOT NULL AND fecha_devolucion <= fecha_limite AND multa_cent = 0 ORDER BY id"
        ).bindparams(puntos=PUNTOS_DEVOLUCION)
    )
    op.execute(
        sa.text(
            "INSERT INTO movimientos_puntos (socio_id, prestamo_id, fecha, motivo, puntos) "
            "SELECT socio_id, id, fecha_salida, 'RESERVA', :puntos FROM prestamos WHERE desde_lista ORDER BY id"
        ).bindparams(puntos=PUNTOS_RESERVA)
    )


def downgrade() -> None:
    """Vuelve al esquema 0007 (ver la cabecera: se pierden los apuntes y las reglas del plan)."""
    op.drop_index("ix_movimientos_puntos_socio_fecha", table_name="movimientos_puntos")
    op.drop_table("movimientos_puntos")
    op.drop_table("niveles_fidelidad")
    op.drop_table("ajustes_fidelidad")
    with op.batch_alter_table("prestamos", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "renovado",
                sa.Boolean(create_constraint=True, name="renovado"),
                nullable=False,
                server_default=sa.false(),
            )
        )
    op.execute(sa.text("UPDATE prestamos SET renovado = (renovaciones > 0)"))
    with op.batch_alter_table("prestamos", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_prestamos_renovaciones"), type_="check")
        batch_op.drop_column("renovaciones")
        batch_op.alter_column("renovado", server_default=None)
