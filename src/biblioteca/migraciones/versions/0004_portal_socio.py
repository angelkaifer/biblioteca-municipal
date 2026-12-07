"""Portal del socio: códigos de acceso de un solo uso y versión de sesión de las cuentas.

Revision ID: 0004
Revises: 0003

- Tabla nueva codigos_acceso: el mostrador entrega un código (se guarda solo su hash) con
  el que el socio crea o recupera su contraseña. Caduca y sirve una vez.
- cuentas.version_sesion: va dentro de cada token; al subirla (cambio de contraseña) los
  tokens anteriores dejan de valer. Las cuentas existentes empiezan en 1.
- Vuelta atrás: borra la tabla y la columna (los códigos pendientes se pierden).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea codigos_acceso y añade version_sesion a cuentas."""
    op.create_table(
        "codigos_acceso",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("hash_codigo", sa.String(length=255), nullable=False),
        sa.Column("creado", sa.DateTime(timezone=True), nullable=False),
        sa.Column("caduca", sa.DateTime(timezone=True), nullable=False),
        sa.Column("creado_por", sa.Integer(), nullable=True),
        sa.Column("usado", sa.DateTime(timezone=True), nullable=True),
        sa.Column("anulado", sa.Boolean(create_constraint=True, name="anulado"), nullable=False),
        sa.CheckConstraint("caduca > creado", name=op.f("ck_codigos_acceso_caduca")),
        sa.CheckConstraint("NOT (anulado AND usado IS NOT NULL)", name=op.f("ck_codigos_acceso_usado_o_anulado")),
        sa.ForeignKeyConstraint(["creado_por"], ["cuentas.id"], name=op.f("fk_codigos_acceso_creado_por_cuentas")),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_codigos_acceso_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_codigos_acceso")),
    )
    op.create_index(op.f("ix_codigos_acceso_socio_id"), "codigos_acceso", ["socio_id"], unique=False)
    with op.batch_alter_table("cuentas", schema=None) as batch_op:
        batch_op.add_column(sa.Column("version_sesion", sa.Integer(), server_default="1", nullable=False))
        batch_op.create_check_constraint(batch_op.f("ck_cuentas_version_sesion"), "version_sesion >= 1")


def downgrade() -> None:
    """Quita version_sesion de cuentas y borra codigos_acceso."""
    with op.batch_alter_table("cuentas", schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f("ck_cuentas_version_sesion"), type_="check")
        batch_op.drop_column("version_sesion")
    op.drop_index(op.f("ix_codigos_acceso_socio_id"), table_name="codigos_acceso")
    op.drop_table("codigos_acceso")
