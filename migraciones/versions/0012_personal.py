"""Gestión del personal: rol de administrador, nombre y contraseña provisional.

Revision ID: 0012
Revises: 0011

- cuentas.nombre: nombre de la persona del personal (NULL en las cuentas de socio, CHECK
  nombre_personal). Las cuentas del personal que ya existían toman lo que va antes de la @ de
  su email; se puede cambiar después en la pantalla Personal.
- cuentas.debe_cambiar_contrasena: la contraseña la puso un administrador y hay que cambiarla.
- Rol nuevo ADMINISTRADOR. Las cuentas de bibliotecario que ya existían pasan a administrador:
  hasta ahora podían hacerlo todo y así nadie se queda sin poder gestionar al personal.
- Vuelta atrás: los administradores vuelven a bibliotecario; se pierden nombres y marcas.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0012'
down_revision: Union[str, Sequence[str], None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROLES_ANTES = ('SOCIO', 'BIBLIOTECARIO')
ROLES_AHORA = ROLES_ANTES + ('ADMINISTRADOR',)


def _en(columna: str, valores: tuple[str, ...]) -> str:
    return f"{columna} IN (" + ", ".join(f"'{v}'" for v in valores) + ")"


def _parte_local() -> str:
    """Expresión SQL con lo que va antes de la @ del email, en el dialecto de la conexión."""
    if op.get_bind().dialect.name == 'sqlite':
        return "substr(email, 1, instr(email, '@') - 1)"
    return "split_part(email, '@', 1)"


def upgrade() -> None:
    """Añade nombre y contraseña provisional a cuentas y el rol de administrador."""
    with op.batch_alter_table('cuentas', schema=None) as batch_op:
        batch_op.add_column(sa.Column('nombre', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('debe_cambiar_contrasena',
                                      sa.Boolean(create_constraint=True, name='debe_cambiar_contrasena'),
                                      server_default=sa.false(), nullable=False))
        batch_op.drop_constraint(batch_op.f('ck_cuentas_rol'), type_='check')
        batch_op.create_check_constraint(batch_op.f('ck_cuentas_rol'), _en('rol', ROLES_AHORA))
    op.execute(sa.text(f"UPDATE cuentas SET nombre = {_parte_local()}, rol = 'ADMINISTRADOR' "
                       "WHERE rol = 'BIBLIOTECARIO'"))
    with op.batch_alter_table('cuentas', schema=None) as batch_op:
        batch_op.create_check_constraint(batch_op.f('ck_cuentas_nombre_personal'),
                                         "(rol = 'SOCIO') = (nombre IS NULL)")


def downgrade() -> None:
    """Vuelve a un solo rol del personal y quita nombre y contraseña provisional."""
    with op.batch_alter_table('cuentas', schema=None) as batch_op:
        batch_op.drop_constraint(batch_op.f('ck_cuentas_nombre_personal'), type_='check')
        batch_op.drop_constraint(batch_op.f('ck_cuentas_rol'), type_='check')
    op.execute(sa.text("UPDATE cuentas SET rol = 'BIBLIOTECARIO' WHERE rol = 'ADMINISTRADOR'"))
    with op.batch_alter_table('cuentas', schema=None) as batch_op:
        batch_op.create_check_constraint(batch_op.f('ck_cuentas_rol'), _en('rol', ROLES_ANTES))
        if op.get_bind().dialect.name == 'sqlite':
            # Postgres tiene booleanos de verdad y no crea este CHECK; SQLite sí.
            batch_op.drop_constraint(batch_op.f('ck_cuentas_debe_cambiar_contrasena'), type_='check')
        batch_op.drop_column('debe_cambiar_contrasena')
        batch_op.drop_column('nombre')
