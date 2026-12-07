"""Catálogo: obras. Leer es público (quiosco, web); catalogar y corregir, solo el personal."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response, status

from ...aplicacion.paginacion import LIMITE_MAXIMO, LIMITE_POR_DEFECTO
from ...aplicacion.puertos import CampoBusqueda, FiltroObras
from ...aplicacion.servicio import Biblioteca, SituacionEjemplar
from ...dominio.obras import Obra
from ..cache import respuesta_con_etag
from ..dependencias import Bib, Bibliotecario, CuentaOpcional, LimitePublico
from ..esquemas.comunes import PaginaSalida, errores
from ..esquemas.ejemplares import EjemplarPublico, EjemplarSalida
from ..esquemas.obras import (
    CatalogoLocal,
    Disponibilidad,
    MateriaSalida,
    ObraCambios,
    ObraCrear,
    ObraSalida,
    VocabulariosSalida,
)
from ..esquemas.socios import SocioResumen
from .ejemplares import ficha_ejemplar

router = APIRouter(prefix="/obras", tags=["Catálogo"])
materias = APIRouter(prefix="/materias", tags=["Catálogo"])
vocabularios = APIRouter(prefix="/vocabularios", tags=["Catálogo"])
catalogo = APIRouter(prefix="/catalogo", tags=["Catálogo"])


@catalogo.get(
    "",
    response_model=CatalogoLocal,
    dependencies=[LimitePublico],
    responses={304: {"description": "El quiosco ya tiene esta versión (``If-None-Match``)"}},
)
def catalogo_completo(request: Request, biblioteca: Bib) -> Response:
    """Todo el catálogo en una respuesta, para que el quiosco siga buscando si se cae el servidor.

    Sin disponibilidad ni datos de personas. Se calcula como mucho cada pocos minutos y lleva
    ``ETag``: con ``If-None-Match`` y sin cambios responde 304 sin cuerpo.
    """
    texto, etag = request.app.state.cache_catalogo.obtener(
        lambda: CatalogoLocal.desde(biblioteca.catalogo_con_copias()).model_dump_json()
    )
    return respuesta_con_etag(request, texto, etag)


@materias.get("", response_model=list[MateriaSalida], dependencies=[LimitePublico])
def listar_materias(biblioteca: Bib) -> list[MateriaSalida]:
    """Temas del catálogo con cuántas obras tiene cada uno (botones del quiosco)."""
    return [MateriaSalida(materia=m, obras=n) for m, n in biblioteca.materias()]


def salida_obra(biblioteca: Biblioteca, obra: Obra) -> ObraSalida:
    """Obra con su disponibilidad (las copias de baja no cuentan).

    Args:
        biblioteca: Biblioteca de la petición.
        obra: Obra del catálogo.

    Returns:
        El esquema de salida.
    """
    situaciones = [biblioteca.situacion(e) for e in biblioteca.ejemplares_de(obra)]
    en_catalogo = [s for s in situaciones if s is not SituacionEjemplar.BAJA]
    disponibles = sum(s is SituacionEjemplar.DISPONIBLE for s in en_catalogo)
    return ObraSalida.desde(obra, Disponibilidad(disponibles=disponibles, total=len(en_catalogo)))


@router.get("", response_model=PaginaSalida[ObraSalida], dependencies=[LimitePublico], responses=errores(422))
def listar_obras(
    biblioteca: Bib,
    titulo: Annotated[str | None, Query(max_length=100)] = None,
    autor: Annotated[str | None, Query(max_length=100)] = None,
    materia: Annotated[str | None, Query(max_length=100)] = None,
    q: Annotated[str | None, Query(max_length=100, description="Busca a la vez en título, autor y materia")] = None,
    tipo: Annotated[Literal["libro", "revista", "audiovisual"] | None, Query()] = None,
    disponibles: Annotated[bool, Query(description="Solo obras con alguna copia que se pueda llevar ahora")] = False,
    orden: Annotated[Literal["alta", "recientes"], Query(description="alta: las más antiguas primero")] = "alta",
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_POR_DEFECTO,
    desde: Annotated[int, Query(ge=0)] = 0,
) -> PaginaSalida[ObraSalida]:
    """Listar el catálogo con filtros combinables: texto (``q`` o un campo concreto), tipo, disponibles y orden.

    El texto se busca sin distinguir mayúsculas. Solo se admite un criterio de texto a la vez.
    """
    criterios = {
        CampoBusqueda.TODO: q,
        CampoBusqueda.TITULO: titulo,
        CampoBusqueda.AUTOR: autor,
        CampoBusqueda.MATERIA: materia,
    }
    pedidos = {campo: texto for campo, texto in criterios.items() if texto is not None}
    if len(pedidos) > 1:
        raise ValueError("Busca por un solo criterio de texto a la vez: q, título, autor o materia")
    ((campo, texto),) = pedidos.items() if pedidos else ((CampoBusqueda.TODO, None),)
    filtro = FiltroObras(texto, campo, tipo, disponibles, orden == "recientes")
    pagina = biblioteca.filtrar_obras(filtro, desde, limite)
    return PaginaSalida.desde_pagina(pagina, lambda o: salida_obra(biblioteca, o))


@router.get("/{id_obra}", response_model=ObraSalida, dependencies=[LimitePublico], responses=errores(404))
def ver_obra(id_obra: int, biblioteca: Bib) -> ObraSalida:
    """Ficha de una obra con su disponibilidad."""
    return salida_obra(biblioteca, biblioteca.obtener_obra(id_obra))


@router.get(
    "/{id_obra}/ejemplares",
    response_model=list[EjemplarSalida | EjemplarPublico],
    dependencies=[LimitePublico],
    responses=errores(404),
)
def ejemplares_de_obra(id_obra: int, biblioteca: Bib, cuenta: CuentaOpcional) -> list[EjemplarSalida | EjemplarPublico]:
    """Copias de una obra: dónde están y si están libres. El personal ve además su ficha completa.

    Para el público se omiten las copias de baja y nunca se dice para quién está apartada una copia.
    """
    obra = biblioteca.obtener_obra(id_obra)
    personal = cuenta is not None and cuenta.es_personal
    salida: list[EjemplarSalida | EjemplarPublico] = []
    for ejemplar in biblioteca.ejemplares_de(obra):
        situacion = biblioteca.situacion(ejemplar)
        if personal:
            salida.append(ficha_ejemplar(biblioteca, ejemplar))
        elif situacion is not SituacionEjemplar.BAJA:
            salida.append(EjemplarPublico.desde(ejemplar, situacion))
    return salida


@router.post("", response_model=ObraSalida, status_code=status.HTTP_201_CREATED, responses=errores(401, 403, 409, 422))
def catalogar(datos: ObraCrear, biblioteca: Bib, _: Bibliotecario) -> ObraSalida:
    """Catalogar un libro, revista o audiovisual (el campo ``tipo`` decide qué datos pide)."""
    obra = datos.a_dominio()
    biblioteca.agregar_obra(obra)
    return salida_obra(biblioteca, obra)


@router.patch("/{id_obra}", response_model=ObraSalida, responses=errores(401, 403, 404, 422))
def corregir_obra(id_obra: int, datos: ObraCambios, biblioteca: Bib, _: Bibliotecario) -> ObraSalida:
    """Corregir datos de una obra. El identificador (ISBN, ISSN, EAN) no se cambia."""
    obra = biblioteca.modificar_obra(biblioteca.obtener_obra(id_obra), **datos.a_cambios())
    return salida_obra(biblioteca, obra)


@router.get("/{id_obra}/lista-espera", response_model=list[SocioResumen], responses=errores(401, 403, 404))
def lista_espera(id_obra: int, biblioteca: Bib, _: Bibliotecario) -> list[SocioResumen]:
    """Cola de una obra, en orden de llegada."""
    return [SocioResumen.desde(s) for s in biblioteca.lista_espera(biblioteca.obtener_obra(id_obra))]


@vocabularios.get("", response_model=VocabulariosSalida, dependencies=[LimitePublico])
def listar_vocabularios() -> VocabulariosSalida:
    """Idiomas, papeles de autoría y formatos admitidos, con el nombre para mostrar."""
    return VocabulariosSalida.desde_dominio()
