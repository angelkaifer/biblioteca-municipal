"""Entorno de Alembic: conecta con la base de datos de DATABASE_URL y aplica las migraciones.

El esquema de referencia es biblioteca.infraestructura.sql.tablas.metadata: `alembic revision
--autogenerate` compara la base de datos con él y propone la migración.
"""

from logging.config import fileConfig

from alembic import context

from biblioteca.infraestructura.sql import crear_motor, url_desde_entorno
from biblioteca.infraestructura.sql.tablas import metadata

config = context.config
if config.config_file_name is not None and config.attributes.get("configurar_logs", True):
    fileConfig(config.config_file_name)


def _url() -> str:
    """URL de la base de datos: la que pase quien llama (pruebas) o la de DATABASE_URL."""
    return config.get_main_option("sqlalchemy.url") or url_desde_entorno()


def ejecutar_sin_conexion() -> None:
    """Genera el SQL de las migraciones sin conectarse (``alembic upgrade head --sql``)."""
    context.configure(url=_url(), target_metadata=metadata, literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def ejecutar_con_conexion() -> None:
    """Aplica las migraciones sobre la base de datos."""
    motor = crear_motor(_url())
    with motor.connect() as conexion:
        sqlite = conexion.dialect.name == "sqlite"
        if sqlite:
            # Al recrear una tabla (modo batch) SQLite la borra y la vuelve a crear: con las claves
            # foráneas activas fallaría si otras tablas la apuntan. Se desactivan antes de abrir la
            # transacción (dentro no tiene efecto) y al final se comprueba que todo sigue enlazado.
            conexion.exec_driver_sql("PRAGMA foreign_keys = OFF")
            conexion.commit()  # Cierra la transacción que SQLAlchemy abre sola con la primera sentencia.
        # render_as_batch: SQLite no sabe alterar columnas; Alembic recrea la tabla por él.
        context.configure(connection=conexion, target_metadata=metadata, render_as_batch=True,
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
            if sqlite:
                rotas = conexion.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if rotas:
                    raise RuntimeError(f"La migración dejaría referencias rotas: {rotas[:5]}")
    motor.dispose()


if context.is_offline_mode():
    ejecutar_sin_conexion()
else:
    ejecutar_con_conexion()
