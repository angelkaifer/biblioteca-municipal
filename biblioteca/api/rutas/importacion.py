"""Ayudas para catalogar desde fuentes externas: ficha propuesta a partir de un ISBN."""

from __future__ import annotations

from fastapi import APIRouter

from ..dependencias import Bibliotecario, Importacion
from ..errores import ErrorApi
from ..esquemas.comunes import errores
from ..esquemas.importacion import PropuestaLibro

router = APIRouter(prefix="/catalogo", tags=["Catálogo"])


@router.get("/isbn/{isbn}", response_model=PropuestaLibro, responses=errores(401, 403, 404, 422, 503))
def buscar_por_isbn(isbn: str, importacion: Importacion, _: Bibliotecario) -> PropuestaLibro:
    """Busca un libro por ISBN en las fuentes configuradas (BNE, Open Library) y propone su ficha.

    No guarda nada. 404 si ninguna fuente lo tiene; 503 si ninguna responde o no hay fuentes;
    422 si el ISBN no es válido.
    """
    encontrado = importacion.buscar_isbn(isbn)
    if encontrado is None:
        raise ErrorApi(404, "NO_ENCONTRADO", f"Ninguna fuente tiene el ISBN {isbn}; rellena la ficha a mano")
    ficha, fuente = encontrado
    return PropuestaLibro.desde(ficha, fuente, isbn)
