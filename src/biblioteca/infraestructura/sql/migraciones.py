"""Migraciones de Alembic desde Python: crear o poner al día el esquema de una base."""

from __future__ import annotations

from alembic import command
from alembic.config import Config

# Paquete:carpeta, para que funcione igual desde el código fuente que con el paquete instalado.
UBICACION_MIGRACIONES = "biblioteca:migraciones"


def configuracion_alembic(url: str) -> Config:
    """Configuración de Alembic (migraciones de ``biblioteca/migraciones``) apuntando a una base concreta.

    Args:
        url: URL de la base de datos.

    Returns:
        La configuración, sin tocar los logs de la aplicación.
    """
    config = Config()
    config.set_main_option("script_location", UBICACION_MIGRACIONES)
    # configparser trata "%" como interpolación: una contraseña con caracteres codificados (%40...) la rompería.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configurar_logs"] = False
    return config


def aplicar_migraciones(url: str, version: str = "head") -> None:
    """Crea o pone al día el esquema (equivale a ``alembic upgrade``).

    Args:
        url: URL de la base de datos.
        version: Versión de destino. Por defecto, la última.
    """
    command.upgrade(configuracion_alembic(url), version)
