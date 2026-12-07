"""Esquema inicial: las 12 tablas de la biblioteca.

Revision ID: 0001
Revises: (ninguna)

Catálogo (obras + libros/revistas/audiovisuales, contribuciones, materias, ejemplares),
socios y pagos, y operación diaria (prestamos, esperas, avisos). Dinero en céntimos
enteros. Un solo préstamo abierto por copia (índice único parcial).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea las tablas, restricciones e índices."""
    op.create_table(
        "obras",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tipo", sa.String(length=15), nullable=False),
        sa.Column("titulo", sa.String(length=300), nullable=False),
        sa.Column("subtitulo", sa.String(length=300), nullable=True),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("idioma", sa.String(length=2), nullable=False),
        sa.Column("editorial", sa.String(length=200), nullable=True),
        sa.CheckConstraint("tipo IN ('libro', 'revista', 'audiovisual')", name=op.f("ck_obras_tipo")),
        sa.CheckConstraint("anio >= 1450", name=op.f("ck_obras_anio")),
        sa.CheckConstraint("length(idioma) = 2", name=op.f("ck_obras_idioma")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_obras")),
    )
    op.create_table(
        "socios",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("nombre", sa.String(length=100), nullable=False),
        sa.Column("apellidos", sa.String(length=200), nullable=False),
        sa.Column("documento", sa.String(length=9), nullable=False),
        sa.Column("fecha_nacimiento", sa.Date(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("telefono", sa.String(length=9), nullable=True),
        sa.Column("dir_via", sa.String(length=200), nullable=True),
        sa.Column("dir_numero", sa.String(length=20), nullable=True),
        sa.Column("dir_cp", sa.String(length=5), nullable=True),
        sa.Column("dir_municipio", sa.String(length=100), nullable=True),
        sa.Column("dir_provincia", sa.String(length=100), nullable=True),
        sa.Column("fecha_alta", sa.Date(), nullable=False),
        sa.Column("caducidad_carnet", sa.Date(), nullable=False),
        sa.Column("estado", sa.String(length=10), nullable=False),
        sa.Column("suspendido_hasta", sa.Date(), nullable=True),
        sa.Column("multas_pendientes_cent", sa.Integer(), nullable=False),
        sa.CheckConstraint("estado IN ('ACTIVO', 'SUSPENDIDO', 'BAJA')", name=op.f("ck_socios_estado")),
        sa.CheckConstraint(
            "(dir_via IS NULL AND dir_numero IS NULL AND dir_cp IS NULL AND dir_municipio IS NULL AND dir_provincia IS NULL) OR (dir_via IS NOT NULL AND dir_numero IS NOT NULL AND dir_cp IS NOT NULL AND dir_municipio IS NOT NULL AND dir_provincia IS NOT NULL)",
            name=op.f("ck_socios_direccion_completa"),
        ),
        sa.CheckConstraint("caducidad_carnet >= fecha_alta", name=op.f("ck_socios_caducidad")),
        sa.CheckConstraint("multas_pendientes_cent >= 0", name=op.f("ck_socios_multas")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_socios")),
        sa.UniqueConstraint("documento", name=op.f("uq_socios_documento")),
    )
    with op.batch_alter_table("socios", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_socios_email"), ["email"], unique=False)

    op.create_table(
        "audiovisuales",
        sa.Column("obra_id", sa.Integer(), nullable=False),
        sa.Column("ean", sa.String(length=13), nullable=False),
        sa.Column("formato", sa.String(length=10), nullable=False),
        sa.Column("duracion_min", sa.Integer(), nullable=False),
        sa.Column("edad_minima", sa.Integer(), nullable=False),
        sa.CheckConstraint("formato IN ('DVD', 'BLURAY')", name=op.f("ck_audiovisuales_formato")),
        sa.CheckConstraint("duracion_min > 0", name=op.f("ck_audiovisuales_duracion")),
        sa.CheckConstraint("edad_minima IN (0, 7, 12, 16, 18)", name=op.f("ck_audiovisuales_edad_minima")),
        sa.ForeignKeyConstraint(
            ["obra_id"], ["obras.id"], name=op.f("fk_audiovisuales_obra_id_obras"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("obra_id", name=op.f("pk_audiovisuales")),
        sa.UniqueConstraint("ean", name=op.f("uq_audiovisuales_ean")),
    )
    op.create_table(
        "contribuciones",
        sa.Column("obra_id", sa.Integer(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("nombre", sa.String(length=200), nullable=False),
        sa.Column("rol", sa.String(length=20), nullable=False),
        sa.CheckConstraint(
            "rol IN ('AUTOR', 'TRADUCTOR', 'ILUSTRADOR', 'DIRECTOR', 'INTERPRETE')", name=op.f("ck_contribuciones_rol")
        ),
        sa.ForeignKeyConstraint(
            ["obra_id"], ["obras.id"], name=op.f("fk_contribuciones_obra_id_obras"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("obra_id", "orden", name=op.f("pk_contribuciones")),
    )
    with op.batch_alter_table("contribuciones", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_contribuciones_nombre"), ["nombre"], unique=False)

    op.create_table(
        "ejemplares",
        sa.Column("codigo_barras", sa.String(length=30), nullable=False),
        sa.Column("obra_id", sa.Integer(), nullable=False),
        sa.Column("ubicacion", sa.String(length=60), nullable=False),
        sa.Column("estado_fisico", sa.String(length=12), nullable=False),
        sa.Column("solo_sala", sa.Boolean(create_constraint=True, name="solo_sala"), nullable=False),
        sa.Column("fecha_alta", sa.Date(), nullable=False),
        sa.Column("valor_reposicion_cent", sa.Integer(), nullable=False),
        sa.Column("de_baja", sa.Boolean(create_constraint=True, name="de_baja"), nullable=False),
        sa.CheckConstraint(
            "estado_fisico IN ('NUEVO', 'BUENO', 'DESGASTADO', 'DANADO')", name=op.f("ck_ejemplares_estado_fisico")
        ),
        sa.CheckConstraint("valor_reposicion_cent > 0", name=op.f("ck_ejemplares_valor_reposicion")),
        sa.ForeignKeyConstraint(["obra_id"], ["obras.id"], name=op.f("fk_ejemplares_obra_id_obras")),
        sa.PrimaryKeyConstraint("codigo_barras", name=op.f("pk_ejemplares")),
    )
    with op.batch_alter_table("ejemplares", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_ejemplares_obra_id"), ["obra_id"], unique=False)

    op.create_table(
        "esperas",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("obra_id", sa.Integer(), nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["obra_id"], ["obras.id"], name=op.f("fk_esperas_obra_id_obras")),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_esperas_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_esperas")),
        sa.UniqueConstraint("obra_id", "socio_id", name=op.f("uq_esperas_obra_id_socio_id")),
    )
    op.create_table(
        "libros",
        sa.Column("obra_id", sa.Integer(), nullable=False),
        sa.Column("isbn", sa.String(length=13), nullable=False),
        sa.Column("paginas", sa.Integer(), nullable=False),
        sa.Column("edicion", sa.Integer(), nullable=True),
        sa.CheckConstraint("edicion IS NULL OR edicion > 0", name=op.f("ck_libros_edicion")),
        sa.CheckConstraint("paginas > 0", name=op.f("ck_libros_paginas")),
        sa.ForeignKeyConstraint(["obra_id"], ["obras.id"], name=op.f("fk_libros_obra_id_obras"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("obra_id", name=op.f("pk_libros")),
        sa.UniqueConstraint("isbn", name=op.f("uq_libros_isbn")),
    )
    op.create_table(
        "materias",
        sa.Column("obra_id", sa.Integer(), nullable=False),
        sa.Column("materia", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(["obra_id"], ["obras.id"], name=op.f("fk_materias_obra_id_obras"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("obra_id", "materia", name=op.f("pk_materias")),
    )
    with op.batch_alter_table("materias", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_materias_materia"), ["materia"], unique=False)

    op.create_table(
        "pagos",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("importe_cent", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("concepto", sa.String(length=200), nullable=False),
        sa.CheckConstraint("importe_cent > 0", name=op.f("ck_pagos_importe")),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_pagos_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pagos")),
    )
    with op.batch_alter_table("pagos", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_pagos_socio_id"), ["socio_id"], unique=False)

    op.create_table(
        "revistas",
        sa.Column("obra_id", sa.Integer(), nullable=False),
        sa.Column("issn", sa.String(length=8), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha_publicacion", sa.Date(), nullable=False),
        sa.CheckConstraint("numero > 0", name=op.f("ck_revistas_numero")),
        sa.ForeignKeyConstraint(["obra_id"], ["obras.id"], name=op.f("fk_revistas_obra_id_obras"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("obra_id", name=op.f("pk_revistas")),
        sa.UniqueConstraint("issn", "numero", name=op.f("uq_revistas_issn_numero")),
    )
    op.create_table(
        "avisos",
        sa.Column("codigo_barras", sa.String(length=30), nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("fecha_limite", sa.Date(), nullable=False),
        sa.Column("motivo", sa.String(length=300), nullable=False),
        sa.CheckConstraint("fecha_limite >= fecha", name=op.f("ck_avisos_fecha_limite")),
        sa.ForeignKeyConstraint(
            ["codigo_barras"], ["ejemplares.codigo_barras"], name=op.f("fk_avisos_codigo_barras_ejemplares")
        ),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_avisos_socio_id_socios")),
        sa.PrimaryKeyConstraint("codigo_barras", name=op.f("pk_avisos")),
    )
    with op.batch_alter_table("avisos", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_avisos_socio_id"), ["socio_id"], unique=False)

    op.create_table(
        "prestamos",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("codigo_barras", sa.String(length=30), nullable=False),
        sa.Column("socio_id", sa.Integer(), nullable=False),
        sa.Column("fecha_salida", sa.Date(), nullable=False),
        sa.Column("plazo_dias", sa.Integer(), nullable=False),
        sa.Column("fecha_limite", sa.Date(), nullable=False),
        sa.Column("renovado", sa.Boolean(create_constraint=True, name="renovado"), nullable=False),
        sa.Column("fecha_devolucion", sa.Date(), nullable=True),
        sa.Column("multa_cent", sa.Integer(), nullable=True),
        sa.Column("estado_al_devolver", sa.String(length=12), nullable=True),
        sa.CheckConstraint(
            "estado_al_devolver IS NULL OR estado_al_devolver IN ('NUEVO', 'BUENO', 'DESGASTADO', 'DANADO')",
            name=op.f("ck_prestamos_estado_al_devolver"),
        ),
        sa.CheckConstraint(
            "(fecha_devolucion IS NULL AND multa_cent IS NULL AND estado_al_devolver IS NULL) OR (fecha_devolucion IS NOT NULL AND multa_cent IS NOT NULL AND estado_al_devolver IS NOT NULL)",
            name=op.f("ck_prestamos_cierre_completo"),
        ),
        sa.CheckConstraint(
            "fecha_devolucion IS NULL OR fecha_devolucion >= fecha_salida", name=op.f("ck_prestamos_fecha_devolucion")
        ),
        sa.CheckConstraint("fecha_limite >= fecha_salida", name=op.f("ck_prestamos_fecha_limite")),
        sa.CheckConstraint("multa_cent IS NULL OR multa_cent >= 0", name=op.f("ck_prestamos_multa")),
        sa.CheckConstraint("plazo_dias > 0", name=op.f("ck_prestamos_plazo")),
        sa.ForeignKeyConstraint(
            ["codigo_barras"], ["ejemplares.codigo_barras"], name=op.f("fk_prestamos_codigo_barras_ejemplares")
        ),
        sa.ForeignKeyConstraint(["socio_id"], ["socios.id"], name=op.f("fk_prestamos_socio_id_socios")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_prestamos")),
    )
    with op.batch_alter_table("prestamos", schema=None) as batch_op:
        batch_op.create_index(
            "ix_prestamos_abiertos_por_socio",
            ["socio_id"],
            unique=False,
            sqlite_where=sa.text("fecha_devolucion IS NULL"),
            postgresql_where=sa.text("fecha_devolucion IS NULL"),
        )
        batch_op.create_index(
            "ux_prestamos_abierto_por_copia",
            ["codigo_barras"],
            unique=True,
            sqlite_where=sa.text("fecha_devolucion IS NULL"),
            postgresql_where=sa.text("fecha_devolucion IS NULL"),
        )


def downgrade() -> None:
    """Borra todas las tablas (se pierden los datos)."""
    with op.batch_alter_table("prestamos", schema=None) as batch_op:
        batch_op.drop_index(
            "ux_prestamos_abierto_por_copia",
            sqlite_where=sa.text("fecha_devolucion IS NULL"),
            postgresql_where=sa.text("fecha_devolucion IS NULL"),
        )
        batch_op.drop_index(
            "ix_prestamos_abiertos_por_socio",
            sqlite_where=sa.text("fecha_devolucion IS NULL"),
            postgresql_where=sa.text("fecha_devolucion IS NULL"),
        )

    op.drop_table("prestamos")
    with op.batch_alter_table("avisos", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_avisos_socio_id"))

    op.drop_table("avisos")
    op.drop_table("revistas")
    with op.batch_alter_table("pagos", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_pagos_socio_id"))

    op.drop_table("pagos")
    with op.batch_alter_table("materias", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_materias_materia"))

    op.drop_table("materias")
    op.drop_table("libros")
    op.drop_table("esperas")
    with op.batch_alter_table("ejemplares", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_ejemplares_obra_id"))

    op.drop_table("ejemplares")
    with op.batch_alter_table("contribuciones", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_contribuciones_nombre"))

    op.drop_table("contribuciones")
    op.drop_table("audiovisuales")
    with op.batch_alter_table("socios", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_socios_email"))

    op.drop_table("socios")
    op.drop_table("obras")
