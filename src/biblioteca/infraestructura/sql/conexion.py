"""Conexión a la base de datos: URL desde el entorno y ajustes por motor.

La URL nunca va en el código: se lee de la variable de entorno DATABASE_URL
(p. ej. ``postgresql+psycopg://usuario:clave@host/biblioteca``). Sin ella se usa un
fichero SQLite local, cómodo para desarrollar.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import Engine, create_engine, event

VARIABLE_URL = "DATABASE_URL"
URL_POR_DEFECTO = "sqlite:///biblioteca.db"


def url_desde_entorno(por_defecto: str = URL_POR_DEFECTO) -> str:
    """Lee la URL de la base de datos del entorno.

    Args:
        por_defecto: URL si DATABASE_URL no está definida.

    Returns:
        La URL de conexión.
    """
    return os.environ.get(VARIABLE_URL) or por_defecto


def _preparar_sqlite(conexion_dbapi: Any, _registro: Any) -> None:
    """Ajusta cada conexión nueva de SQLite.

    - Activa las claves foráneas (SQLite las ignora si no se piden).
    - Sustituye lower() por la de Python: la de SQLite solo entiende ASCII y no
      encontraría "Ángel" buscando "ángel". Postgres ya lo hace bien.

    Args:
        conexion_dbapi: Conexión sqlite3.
        _registro: Registro de la conexión (no se usa).
    """
    conexion_dbapi.execute("PRAGMA foreign_keys = ON")
    conexion_dbapi.create_function("lower", 1, lambda t: t.lower() if isinstance(t, str) else t, deterministic=True)


def crear_motor(url: str | None = None, **opciones: Any) -> Engine:
    """Crea el motor de SQLAlchemy con los ajustes de cada base de datos.

    Args:
        url: URL de conexión. Por defecto, la de DATABASE_URL o SQLite local.
        **opciones: Opciones extra para create_engine (poolclass, echo...).

    Returns:
        El motor.
    """
    motor = create_engine(url or url_desde_entorno(), **opciones)
    if motor.dialect.name == "sqlite":
        event.listen(motor, "connect", _preparar_sqlite)
    return motor
