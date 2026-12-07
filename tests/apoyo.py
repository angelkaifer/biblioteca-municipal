"""Apoyo de las pruebas de la API: constantes, reloj fijo, ajustes y comprobación de errores."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from biblioteca.api.ajustes import Ajustes
from biblioteca.dominio import utilidades

HOY = date(2026, 3, 10)
CLAVE = "contraseña de prueba"
SECRETO = "secreto-de-pruebas-con-mas-de-32-caracteres"


def fijar_hoy(monkeypatch: pytest.MonkeyPatch, dia: date) -> None:
    """Hace que "hoy" sea `dia` (a mediodía en UTC, que es el mismo día en Madrid)."""
    monkeypatch.setattr(
        utilidades, "ahora_utc", lambda: datetime(dia.year, dia.month, dia.day, 12, tzinfo=timezone.utc)
    )


def ajustes(**cambios) -> Ajustes:
    """Ajustes de prueba, sin leer variables de entorno ni .env."""
    datos = {
        "jwt_secreto": SECRETO,
        "nombre": "Biblioteca del barrio",
        "municipio": "Madrid",
        "limite_publico_por_minuto": 0,
    } | cambios
    return Ajustes(_env_file=None, **datos)


def problema(respuesta, estado: int, codigo: str) -> dict:
    """Comprueba que la respuesta es un error Problem Details con ese estado y código.

    Returns:
        El cuerpo del error.
    """
    assert respuesta.status_code == estado, respuesta.text
    assert respuesta.headers["content-type"].startswith("application/problem+json")
    cuerpo = respuesta.json()
    assert cuerpo["status"] == estado and cuerpo["codigo"] == codigo
    return cuerpo
