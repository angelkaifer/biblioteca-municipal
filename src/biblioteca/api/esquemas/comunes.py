"""Piezas comunes de los esquemas: dinero, enumerados, páginas y errores."""

from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from ...aplicacion.paginacion import Pagina

T = TypeVar("T")

# Dinero: en JSON viaja como texto ("20.50") para llegar exacto; dentro es Decimal.
Dinero = Annotated[Decimal, Field(max_digits=9, decimal_places=2, examples=["20.50"])]


def nombres(enumerado: type[Enum]) -> Any:
    """Tipo Literal con los nombres de un Enum del dominio (p. ej. "BUENO", "DANADO").

    Args:
        enumerado: Enum del dominio.

    Returns:
        Un Literal para usar como tipo de campo.
    """
    return Literal[tuple(m.name for m in enumerado)]  # type: ignore[valid-type]


class Esquema(BaseModel):
    """Base de todos los esquemas: rechaza campos desconocidos (una errata no pasa en silencio)."""

    model_config = ConfigDict(extra="forbid")


class PaginaSalida(Esquema, Generic[T]):
    """Una página de un listado."""

    elementos: list[T]
    total: int = Field(description="Elementos en total, en todas las páginas")
    desde: int
    limite: int

    @classmethod
    def desde_pagina(cls, pagina: Pagina[Any], convertir: Any) -> PaginaSalida[T]:
        """Convierte una página de la aplicación.

        Args:
            pagina: Página con objetos del dominio.
            convertir: Función objeto -> esquema de salida.

        Returns:
            La página de salida.
        """
        return cls(
            elementos=[convertir(e) for e in pagina.elementos],
            total=pagina.total,
            desde=pagina.desde,
            limite=pagina.limite,
        )


class Problema(Esquema):
    """Formato de todos los errores (RFC 9457 Problem Details)."""

    type: str = "about:blank"
    title: str
    status: int
    codigo: str = Field(description="Código estable para decidir qué hacer sin leer el mensaje")
    detail: str
    instance: str


ERRORES = {
    401: {"model": Problema, "description": "Sin sesión o sesión caducada"},
    403: {"model": Problema, "description": "Sin permiso"},
    404: {"model": Problema, "description": "No existe"},
    409: {"model": Problema, "description": "Una regla de negocio lo impide"},
    422: {"model": Problema, "description": "Datos no válidos"},
    429: {"model": Problema, "description": "Demasiadas peticiones o intentos; ver Retry-After"},
    503: {"model": Problema, "description": "Una fuente externa no responde"},
}


def errores(*codigos: int) -> dict[int | str, dict[str, Any]]:
    """Respuestas de error documentadas en OpenAPI para un endpoint.

    Args:
        *codigos: Códigos HTTP que puede devolver.

    Returns:
        Diccionario para el parámetro ``responses`` del endpoint.
    """
    return {c: ERRORES[c] for c in codigos}
