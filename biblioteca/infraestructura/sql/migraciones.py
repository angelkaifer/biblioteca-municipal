"""Migraciones de Alembic desde Python: crear o poner al día el esquema de una base."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

RAIZ = Path(__file__).resolve().parents[3]


def configuracion_alembic(url: str) -> Config:
    """Configuración de Alembic (``alembic.ini`` y ``migraciones/``) apuntando a una base concreta.

    Args:
        url: URL de la base de datos.

    Returns:
        La configuración, sin tocar los logs de la aplicación.
    """
    config = Config(str(RAIZ / "alembic.ini"))
    config.set_main_option("script_location", str(RAIZ / "migraciones"))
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
