"""Cerrojo entre procesos: que solo un proceso de avisos trabaje a la vez sobre la misma base de datos.

En Postgres se usa un *advisory lock* de sesión: lo libera la base de datos si el proceso muere,
así que nunca queda bloqueado. En SQLite (un solo equipo, desarrollo) no hace falta y siempre se
concede.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, text


def numero_de_cerrojo(nombre: str) -> int:
    """Convierte un nombre en el número de 64 bits con signo que pide Postgres.

    Args:
        nombre: Nombre del cerrojo (p. ej. "biblioteca-avisos").

    Returns:
        Número estable para ese nombre.
    """
    return int.from_bytes(hashlib.sha256(nombre.encode()).digest()[:8], "big", signed=True)


@contextmanager
def cerrojo_exclusivo(motor: Engine, nombre: str) -> Iterator[bool]:
    """Intenta quedarse el cerrojo sin esperar y lo suelta al salir.

    Args:
        motor: Motor de la base de datos.
        nombre: Nombre del cerrojo.

    Yields:
        True si este proceso tiene el cerrojo; False si lo tiene otro.
    """
    if motor.dialect.name != "postgresql":
        yield True
        return
    numero = numero_de_cerrojo(nombre)
    conexion: Connection = motor.connect()  # Conexión propia: el cerrojo vive lo que viva ella.
    try:
        conseguido = bool(conexion.execute(text("SELECT pg_try_advisory_lock(:n)"), {"n": numero}).scalar())
        conexion.commit()
        try:
            yield conseguido
        finally:
            if conseguido:
                conexion.execute(text("SELECT pg_advisory_unlock(:n)"), {"n": numero})
                conexion.commit()
    finally:
        conexion.close()
