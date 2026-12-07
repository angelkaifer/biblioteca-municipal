"""Esquemas de las secciones de la biblioteca."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ...dominio import limites
from ...dominio.secciones import Seccion
from .comunes import Esquema


class SeccionCrear(Esquema):
    """Alta de una sección. El código no se puede cambiar después."""

    codigo: str = Field(
        max_length=limites.CODIGO_SECCION,
        examples=["N"],
        description=f"De 1 a {limites.CODIGO_SECCION} letras sin tildes o cifras; se guarda en mayúsculas",
    )
    nombre: str = Field(max_length=limites.NOMBRE_SECCION, examples=["Narrativa adultos"])
    planta: str = Field(max_length=limites.PLANTA, examples=["Baja"])
    lugar: str | None = Field(None, max_length=limites.LUGAR, examples=["Junto a la entrada"])
    orden: int = Field(0, ge=0, description="Posición en listas y desplegables (de menor a mayor)")

    def a_dominio(self) -> Seccion:
        """Sección del dominio con estos datos."""
        return Seccion(self.codigo, self.nombre, self.planta, self.lugar, self.orden)


class SeccionCambios(Esquema):
    """Cambios de una sección: solo se envía lo que cambia (``lugar: null`` lo borra)."""

    nombre: str | None = Field(None, max_length=limites.NOMBRE_SECCION)
    planta: str | None = Field(None, max_length=limites.PLANTA)
    lugar: str | None = Field(None, max_length=limites.LUGAR)
    orden: int | None = Field(None, ge=0)

    def a_cambios(self) -> dict[str, Any]:
        """Cambios enviados."""
        return self.model_dump(exclude_unset=True)


class SeccionResumen(Esquema):
    """Lo que hace falta para encontrar una sección: va dentro de cada copia."""

    codigo: str
    nombre: str
    planta: str
    lugar: str | None

    @classmethod
    def desde(cls, seccion: Seccion) -> SeccionResumen:
        """Construye el resumen de una sección.

        Args:
            seccion: Sección del dominio.

        Returns:
            El esquema.
        """
        return cls(codigo=seccion.codigo, nombre=seccion.nombre, planta=seccion.planta, lugar=seccion.lugar)


class SeccionSalida(SeccionResumen):
    """Sección completa. `copias` solo lo ve el personal."""

    orden: int
    activa: bool
    copias: int | None = Field(None, description="Copias en el catálogo (sin las de baja). Solo para el personal")

    @classmethod
    def desde(cls, seccion: Seccion, copias: int | None = None) -> SeccionSalida:  # type: ignore[override]
        """Construye la salida de una sección.

        Args:
            seccion: Sección del dominio.
            copias: Cuántas copias tiene, o None si no se debe mostrar.

        Returns:
            El esquema.
        """
        return cls(
            **SeccionResumen.desde(seccion).model_dump(), orden=seccion.orden, activa=seccion.activa, copias=copias
        )
