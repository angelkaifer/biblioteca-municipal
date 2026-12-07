"""Cuentas de acceso a la API (bibliotecarios y socios).

Revision ID: 0002
Revises: 0001

Email único, hash de la contraseña (nunca la contraseña), rol y, para los socios, su
socio (como mucho una cuenta por socio). Una cuenta de socio lleva socio y una de
bibliotecario no.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea la tabla cuentas."""
    op.create_table(
        "cuentas",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("hash_contrasena", sa.String(length=255), nullable=False),
        sa.Column("rol", sa.String(length=15), nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=True),
        sa.Column("activa", sa.Boolean(create_constraint=True, name="activa"), nullable=False),
        sa.CheckConstraint("(rol = 'SOCIO') = (socio_id IS NOT NULL)", name=op.f("ck_cuentas_rol_socio")),
        sa.CheckConstraint("rol IN ('SOCIO', 'BIBLIOTECARIO')", name=op.f("ck_cuentas_rol")),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_cuentas_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cuentas")),
        sa.UniqueConstraint("email", name=op.f("uq_cuentas_email")),
        sa.UniqueConstraint("socio_id", name=op.f("uq_cuentas_socio_id")),
    )


def downgrade() -> None:
    """Borra la tabla cuentas (y con ella todas las cuentas)."""
    op.drop_table("cuentas")
