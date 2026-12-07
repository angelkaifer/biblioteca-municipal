"""Secciones configurables: cada copia apunta a una sección y guarda su signatura.

Revision ID: 0003
Revises: 0002

- Tabla nueva secciones (código, nombre, planta, lugar, orden, activa).
- ejemplares: la columna ubicacion se sustituye por seccion_codigo (clave foránea) y
  signatura. La ubicación se calcula: código de la sección + signatura.
- Datos existentes: cada ubicación se parte por el primer espacio ("N CER qui" -> sección
  N, signatura "CER qui"). Por cada código distinto se crea una sección con nombre igual al
  código y planta "Sin indicar", para revisarla en la pantalla Secciones. Lo que no empieza
  por un código válido va a la sección SIN con la ubicación entera como signatura.
- Vuelta atrás: junta otra vez la ubicación y borra la tabla secciones.
"""

import re
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Copia fija de las reglas de hoy: una migración no importa el dominio, que puede cambiar después.
CODIGO_VALIDO = re.compile(r"[A-Z0-9]{1,5}")
SIN_SECCION = ("SIN", "Sin sección (revisar)")
PLANTA_PENDIENTE = "Sin indicar"
SIGNATURA_MAXIMA = 24


def partir(ubicacion: str) -> tuple[str, str]:
    """Separa una ubicación antigua en código de sección y signatura.

    Args:
        ubicacion: Texto libre guardado hasta ahora (p. ej. "N CER qui").

    Returns:
        (código en mayúsculas, signatura). Si no empieza por un código válido seguido de algo más,
        ("SIN", ubicación entera recortada a la longitud de una signatura).
    """
    texto = ubicacion.strip()
    codigo, _, resto = texto.partition(" ")
    codigo = codigo.upper()  # "n CER qui" es la sección N escrita en minúscula.
    if CODIGO_VALIDO.fullmatch(codigo) and resto.strip():
        return codigo, resto.strip()[:SIGNATURA_MAXIMA]
    return SIN_SECCION[0], texto[:SIGNATURA_MAXIMA]


def upgrade() -> None:
    """Crea secciones, reparte las ubicaciones existentes y quita la columna ubicacion."""
    op.create_table(
        "secciones",
        sa.Column("codigo", sa.String(length=5), nullable=False),
        sa.Column("nombre", sa.String(length=60), nullable=False),
        sa.Column("planta", sa.String(length=20), nullable=False),
        sa.Column("lugar", sa.String(length=80), nullable=True),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("activa", sa.Boolean(create_constraint=True, name="activa"), nullable=False),
        sa.CheckConstraint(
            "codigo = upper(codigo) AND codigo NOT LIKE '% %' AND length(codigo) >= 1", name=op.f("ck_secciones_codigo")
        ),
        sa.CheckConstraint("orden >= 0", name=op.f("ck_secciones_orden")),
        sa.PrimaryKeyConstraint("codigo", name=op.f("pk_secciones")),
    )
    with op.batch_alter_table("ejemplares", schema=None) as batch_op:
        batch_op.add_column(sa.Column("seccion_codigo", sa.String(length=5), nullable=True))
        batch_op.add_column(sa.Column("signatura", sa.String(length=24), nullable=True))

    conexion = op.get_bind()
    ejemplares = sa.table(
        "ejemplares",
        sa.column("codigo_barras"),
        sa.column("ubicacion"),
        sa.column("seccion_codigo"),
        sa.column("signatura"),
    )
    secciones = sa.table(
        "secciones",
        sa.column("codigo"),
        sa.column("nombre"),
        sa.column("planta"),
        sa.column("lugar"),
        sa.column("orden"),
        sa.column("activa"),
    )
    codigos: dict[str, str] = {}
    for codigo_barras, ubicacion in conexion.execute(sa.select(ejemplares.c.codigo_barras, ejemplares.c.ubicacion)):
        codigo, signatura = partir(ubicacion)
        codigos.setdefault(codigo, SIN_SECCION[1] if codigo == SIN_SECCION[0] else codigo)
        conexion.execute(
            sa.update(ejemplares)
            .where(ejemplares.c.codigo_barras == codigo_barras)
            .values(seccion_codigo=codigo, signatura=signatura)
        )
    if codigos:
        op.bulk_insert(
            secciones,
            [
                {
                    "codigo": c,
                    "nombre": nombre,
                    "planta": PLANTA_PENDIENTE,
                    "lugar": None,
                    "orden": i * 10,
                    "activa": True,
                }
                for i, (c, nombre) in enumerate(sorted(codigos.items()))
            ],
        )

    with op.batch_alter_table("ejemplares", schema=None) as batch_op:
        batch_op.alter_column("seccion_codigo", existing_type=sa.String(length=5), nullable=False)
        batch_op.alter_column("signatura", existing_type=sa.String(length=24), nullable=False)
        batch_op.create_index(batch_op.f("ix_ejemplares_seccion_codigo"), ["seccion_codigo"], unique=False)
        batch_op.create_foreign_key(
            batch_op.f("fk_ejemplares_seccion_codigo_secciones"), "secciones", ["seccion_codigo"], ["codigo"]
        )
        batch_op.drop_column("ubicacion")


def downgrade() -> None:
    """Vuelve a juntar la ubicación ("N" + "CER qui" -> "N CER qui") y borra las secciones."""
    with op.batch_alter_table("ejemplares", schema=None) as batch_op:
        batch_op.add_column(sa.Column("ubicacion", sa.String(length=60), nullable=True))
    ejemplares = sa.table("ejemplares", sa.column("ubicacion"), sa.column("seccion_codigo"), sa.column("signatura"))
    op.execute(
        sa.update(ejemplares).values(ubicacion=ejemplares.c.seccion_codigo + sa.literal(" ") + ejemplares.c.signatura)
    )
    with op.batch_alter_table("ejemplares", schema=None) as batch_op:
        batch_op.alter_column("ubicacion", existing_type=sa.String(length=60), nullable=False)
        batch_op.drop_constraint(batch_op.f("fk_ejemplares_seccion_codigo_secciones"), type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_ejemplares_seccion_codigo"))
        batch_op.drop_column("signatura")
        batch_op.drop_column("seccion_codigo")
    op.drop_table("secciones")
