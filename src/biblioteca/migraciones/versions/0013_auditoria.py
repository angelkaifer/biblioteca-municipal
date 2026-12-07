"""Registro de auditoría: quién cambió qué y cuándo.

Revision ID: 0013
Revises: 0012

- auditoria: un apunte por cada POST, PUT, PATCH o DELETE de la API (cuenta, rol, ruta, parámetros
  de la ruta, código HTTP e IP; nunca el cuerpo). Sin clave ajena a cuentas: el apunte sobrevive
  aunque la cuenta se borre al anonimizar a un socio.
- ajustes_privacidad.meses_auditoria: meses que se guardan los apuntes (24 por defecto, de 6 a 120);
  los más antiguos se borran en la pasada diaria de los plazos.
- Vuelta atrás: se pierde el registro.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: Union[str, Sequence[str], None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROLES = "rol IN ('SOCIO', 'BIBLIOTECARIO', 'ADMINISTRADOR')"


def upgrade() -> None:
    """Crea la tabla auditoria y el plazo de conservación del registro."""
    op.create_table(
        "auditoria",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("instante", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metodo", sa.String(length=6), nullable=False),
        sa.Column("ruta", sa.String(length=200), nullable=False),
        sa.Column("objeto", sa.String(length=200), nullable=False),
        sa.Column("estado", sa.Integer(), nullable=False),
        sa.Column("cuenta_id", sa.Integer(), nullable=True),
        sa.Column("rol", sa.String(length=15), nullable=True),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.CheckConstraint("metodo IN ('DELETE', 'PATCH', 'POST', 'PUT')", name=op.f("ck_auditoria_metodo")),
        sa.CheckConstraint("estado BETWEEN 100 AND 599", name=op.f("ck_auditoria_estado")),
        sa.CheckConstraint(ROLES, name=op.f("ck_auditoria_rol")),
        sa.CheckConstraint("(cuenta_id IS NULL) = (rol IS NULL)", name=op.f("ck_auditoria_cuenta_rol")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auditoria")),
    )
    with op.batch_alter_table("auditoria", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_auditoria_instante"), ["instante"], unique=False)
        batch_op.create_index(batch_op.f("ix_auditoria_cuenta_id"), ["cuenta_id"], unique=False)
    with op.batch_alter_table("ajustes_privacidad", schema=None) as batch_op:
        batch_op.add_column(sa.Column("meses_auditoria", sa.Integer(), server_default="24", nullable=False))
        batch_op.create_check_constraint(
            batch_op.f("ck_ajustes_privacidad_meses_auditoria"), "meses_auditoria BETWEEN 6 AND 120"
        )


def downgrade() -> None:
    """Borra el registro de auditoría y su plazo."""
    with op.batch_alter_table("ajustes_privacidad", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_ajustes_privacidad_meses_auditoria"), type_="check")
        batch_op.drop_column("meses_auditoria")
    with op.batch_alter_table("auditoria", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_auditoria_cuenta_id"))
        batch_op.drop_index(batch_op.f("ix_auditoria_instante"))
    op.drop_table("auditoria")
