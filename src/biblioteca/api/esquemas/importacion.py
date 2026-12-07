"""Esquemas de la importación: propuesta de ficha a partir de un ISBN."""

from __future__ import annotations

from pydantic import Field

from ...aplicacion.importacion import FichaImportada
from ...dominio import limites
from ...dominio.identificadores import isbn_de
from .comunes import Esquema
from .obras import ContribucionEsquema


def _recorte(texto: str | None, limite: int) -> str | None:
    """Texto cortado al largo que admite el catálogo (las fuentes a veces traen más)."""
    return texto[:limite] if texto else None


class PropuestaLibro(Esquema):
    """Datos de un libro encontrados en una fuente externa, listos para el formulario de catalogar.

    Es una propuesta: no se guarda nada hasta que el personal la revisa y pulsa «Catalogar».
    Lo que la fuente no trae (p. ej. el idioma en Open Library) llega como null.
    """

    fuente: str = Field(examples=["BNE"])
    tipo: str = "libro"
    titulo: str
    subtitulo: str | None = None
    isbn: str = Field(description="ISBN-13 (los ISBN-10 se convierten)")
    anio: int | None = None
    paginas: int | None = None
    editorial: str | None = None
    idioma: str | None = None
    contribuciones: list[ContribucionEsquema] = []
    materias: list[str] = []

    @classmethod
    def desde(cls, ficha: FichaImportada, fuente: str, isbn: str) -> PropuestaLibro:
        """Propuesta a partir de la ficha de una fuente.

        Args:
            ficha: Ficha encontrada.
            fuente: Nombre de la fuente.
            isbn: ISBN que se buscó (se devuelve en ISBN-13).

        Returns:
            La propuesta.
        """
        return cls(
            fuente=fuente,
            titulo=ficha.titulo[: limites.TITULO],
            subtitulo=_recorte(ficha.subtitulo, limites.TITULO),
            isbn=isbn_de(isbn).valor,
            anio=ficha.anio,
            paginas=ficha.paginas,
            editorial=_recorte(ficha.editorial, limites.EDITORIAL),
            idioma=ficha.idioma,
            contribuciones=[
                ContribucionEsquema(nombre=n[: limites.NOMBRE_PERSONA], rol=r.name) for n, r in ficha.contribuciones
            ],
            materias=list(dict.fromkeys(m[: limites.MATERIA] for m in ficha.materias if m)),
        )
