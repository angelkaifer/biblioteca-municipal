"""Paginación: pedir los listados por trozos en vez de enteros.

Una página dice qué elementos trae, cuántos hay en total y qué trozo es, para que
quien la muestre sepa si hay más.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

from ..dominio.validaciones import validar_entero

T = TypeVar("T")

LIMITE_POR_DEFECTO = 20
LIMITE_MAXIMO = 100  # Ninguna petición carga más de 100 elementos de golpe.


@dataclass(frozen=True, slots=True)
class Pagina(Generic[T]):
    """Trozo de un listado.

    Args:
        elementos: Elementos de esta página.
        total: Número total de elementos del listado.
        desde: Cuántos se han saltado.
        limite: Tamaño máximo de la página.
    """

    elementos: tuple[T, ...]
    total: int
    desde: int
    limite: int


def validar_pagina(desde: int, limite: int) -> tuple[int, int]:
    """Comprueba los datos de una página.

    Args:
        desde: Cuántos saltar; 0 o más.
        limite: Tamaño de la página; de 1 a LIMITE_MAXIMO.

    Returns:
        Los dos valores validados.

    Raises:
        TypeError: Si alguno no es un entero.
        ValueError: Si están fuera de rango.
    """
    return (
        validar_entero(desde, "Desde", minimo=0),
        validar_entero(limite, "El límite", minimo=1, maximo=LIMITE_MAXIMO),
    )
