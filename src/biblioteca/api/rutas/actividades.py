"""Actividades: programación (personal), consulta pública, inscripciones, asistencia y valoraciones.

- Cualquiera ve la programación (quiosco y web pública): sin datos de quién se apunta.
- El socio se apunta, se da de baja y valora lo suyo; el personal, de cualquiera.
- Solo el personal ve las listas, marca la asistencia y lee los comentarios.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Query, Request, Response, status

from ...aplicacion.actividades import ServicioActividades
from ...aplicacion.paginacion import LIMITE_MAXIMO, LIMITE_POR_DEFECTO
from ...dominio import utilidades
from ...dominio.actividades import Actividad, EstadoInscripcion, Inscripcion
from ..calendario import ics
from ..dependencias import Actividades, Bib, Bibliotecario, CuentaActual, LimitePublico, exigir_propio
from ..esquemas.actividades import (
    ActividadCambio,
    ActividadCrear,
    ActividadSalida,
    Asistencia,
    Cancelacion,
    InscripcionCrear,
    InscripcionSalida,
    MiActividadSalida,
    NuevaSesion,
    ResumenCategoriaSalida,
    ValoracionCrear,
    ValoracionSalida,
)
from ..esquemas.comunes import PaginaSalida, errores

router = APIRouter(prefix="/actividades", tags=["Actividades"])


def salida(servicio: ServicioActividades, actividad: Actividad, ahora: datetime | None = None) -> ActividadSalida:
    """Ficha pública con plazas y valoración media.

    Args:
        servicio: Servicio de actividades.
        actividad: Actividad guardada.
        ahora: Instante. Por defecto, el reloj.

    Returns:
        La ficha.
    """
    return ActividadSalida.desde(
        actividad, servicio.plazas(actividad), servicio.opinion(actividad), ahora or utilidades.ahora_utc()
    )


def puestos(inscripciones: tuple[Inscripcion, ...]) -> dict[int, int]:
    """Puesto en la lista de espera (1 = el siguiente) de cada inscripción que espera, por id.

    Args:
        inscripciones: Inscripciones de una actividad, en orden de llegada.

    Returns:
        Id de inscripción -> puesto.
    """
    en_espera = [i for i in inscripciones if i.estado is EstadoInscripcion.EN_ESPERA]
    return {i.id_guardado: puesto for puesto, i in enumerate(en_espera, start=1)}


def _salida_inscripcion(servicio: ServicioActividades, inscripcion: Inscripcion) -> InscripcionSalida:
    return InscripcionSalida.desde(
        inscripcion, puestos(servicio.inscripciones(inscripcion.actividad)).get(inscripcion.id_guardado)
    )


# ------------------------------------------------------------ consulta pública
@router.get("", response_model=PaginaSalida[ActividadSalida], dependencies=[LimitePublico], responses=errores(422, 429))
def listar(
    servicio: Actividades,
    pasadas: Annotated[bool, Query(description="True = días anteriores, de la más reciente a la más antigua")] = False,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_POR_DEFECTO,
    desde: Annotated[int, Query(ge=0)] = 0,
) -> PaginaSalida[ActividadSalida]:
    """Programación: de hoy en adelante (también las canceladas, marcadas) o las ya pasadas."""
    ahora = utilidades.ahora_utc()
    pagina = servicio.pasadas(ahora, desde, limite) if pasadas else servicio.proximas(ahora, desde, limite)
    return PaginaSalida.desde_pagina(pagina, lambda a: salida(servicio, a, ahora))


@router.get("/categorias", response_model=list[str], dependencies=[LimitePublico], responses=errores(429))
def categorias(servicio: Actividades) -> list[str]:
    """Categorías usadas hasta ahora (para filtrar y para sugerirlas al programar)."""
    return list(servicio.categorias())


@router.get("/resumen", response_model=list[ResumenCategoriaSalida], responses=errores(401, 403))
def resumen(servicio: Actividades, _: Bibliotecario) -> list[ResumenCategoriaSalida]:
    """Balance por categoría de lo ya celebrado: inscritos, asistentes y valoración media."""
    return [ResumenCategoriaSalida.desde(r) for r in servicio.resumen_por_categoria()]


@router.get(
    "/{id_actividad}", response_model=ActividadSalida, dependencies=[LimitePublico], responses=errores(404, 429)
)
def ver(id_actividad: int, servicio: Actividades) -> ActividadSalida:
    """Ficha de una actividad."""
    return salida(servicio, servicio.obtener(id_actividad))


@router.get(
    "/{id_actividad}/calendario.ics",
    dependencies=[LimitePublico],
    responses={
        200: {"content": {"text/calendar": {}}, "description": "Fichero para el calendario"},
        **errores(404, 429),
    },
)
def calendario(id_actividad: int, servicio: Actividades, request: Request) -> Response:
    """La actividad como fichero de calendario (.ics), para añadirla al móvil."""
    actividad = servicio.obtener(id_actividad)
    ajustes = request.app.state.ajustes
    url = ajustes.url_publica.rstrip("/")
    contenido = ics(
        actividad,
        biblioteca=ajustes.nombre,
        dominio=urlsplit(url).hostname or "biblioteca",
        enlace=f"{url}/mi/#/actividades",
        ahora=utilidades.ahora_utc(),
    )
    return Response(
        contenido,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="actividad-{actividad.id}.ics"'},
    )


# ------------------------------------------------------------ programación (personal)
@router.post("", response_model=ActividadSalida, status_code=status.HTTP_201_CREATED, responses=errores(401, 403, 422))
def crear(datos: ActividadCrear, servicio: Actividades, _: Bibliotecario) -> ActividadSalida:
    """Programar una actividad. Las horas sin zona se entienden en hora de Madrid."""
    return salida(servicio, servicio.crear(**datos.a_datos()))


@router.patch("/{id_actividad}", response_model=ActividadSalida, responses=errores(401, 403, 404, 409, 422))
def modificar(id_actividad: int, datos: ActividadCambio, servicio: Actividades, _: Bibliotecario) -> ActividadSalida:
    """Corregir la ficha. Si se amplía el aforo, las plazas nuevas pasan a la lista de espera."""
    return salida(servicio, servicio.modificar(servicio.obtener(id_actividad), **datos.a_cambios()))


@router.post(
    "/{id_actividad}/duplicar",
    response_model=ActividadSalida,
    status_code=status.HTTP_201_CREATED,
    responses=errores(401, 403, 404, 422),
)
def duplicar(id_actividad: int, datos: NuevaSesion, servicio: Actividades, _: Bibliotecario) -> ActividadSalida:
    """Programar otra sesión igual en otro horario."""
    return salida(servicio, servicio.duplicar(servicio.obtener(id_actividad), datos.inicio, datos.fin))


@router.post("/{id_actividad}/cancelar", response_model=ActividadSalida, responses=errores(401, 403, 404, 409, 422))
def cancelar(id_actividad: int, datos: Cancelacion, servicio: Actividades, _: Bibliotecario) -> ActividadSalida:
    """Cancelar la actividad; se avisa con el motivo a quien tenía plaza o esperaba."""
    return salida(servicio, servicio.cancelar(servicio.obtener(id_actividad), datos.motivo))


@router.get("/{id_actividad}/inscripciones", response_model=list[InscripcionSalida], responses=errores(401, 403, 404))
def inscripciones(id_actividad: int, servicio: Actividades, _: Bibliotecario) -> list[InscripcionSalida]:
    """Lista de la actividad en orden de llegada (con plaza, en espera y bajas), para pasar lista."""
    todas = servicio.inscripciones(servicio.obtener(id_actividad))
    puesto = puestos(todas)
    return [InscripcionSalida.desde(i, puesto.get(i.id_guardado)) for i in todas]


@router.put(
    "/{id_actividad}/asistencia/{id_socio}",
    response_model=InscripcionSalida,
    responses=errores(401, 403, 404, 409, 422),
)
def marcar_asistencia(
    id_actividad: int, id_socio: int, datos: Asistencia, servicio: Actividades, biblioteca: Bib, _: Bibliotecario
) -> InscripcionSalida:
    """Marcar si vino (suma o anula sus puntos). Quien viene sin apuntarse entra si queda sitio."""
    inscripcion = servicio.marcar_asistencia(
        servicio.obtener(id_actividad), biblioteca.obtener_socio(id_socio), datos.asistio
    )
    return _salida_inscripcion(servicio, inscripcion)


@router.get("/{id_actividad}/valoraciones", response_model=list[ValoracionSalida], responses=errores(401, 403, 404))
def valoraciones(id_actividad: int, servicio: Actividades, _: Bibliotecario) -> list[ValoracionSalida]:
    """Valoraciones con sus comentarios (solo personal)."""
    return [ValoracionSalida.desde(v) for v in servicio.valoraciones(servicio.obtener(id_actividad))]


# ------------------------------------------------------------ el socio (o el personal por él)
@router.post(
    "/{id_actividad}/inscripciones",
    response_model=InscripcionSalida,
    status_code=status.HTTP_201_CREATED,
    responses=errores(401, 403, 404, 409, 422),
)
def inscribir(
    id_actividad: int, datos: InscripcionCrear, servicio: Actividades, biblioteca: Bib, cuenta: CuentaActual
) -> InscripcionSalida:
    """Apuntarse: con plaza si queda sitio; si no, a la lista de espera (mira ``estado`` y ``puesto_espera``)."""
    socio = biblioteca.obtener_socio(datos.socio_id)
    exigir_propio(cuenta, socio)
    return _salida_inscripcion(servicio, servicio.inscribir(servicio.obtener(id_actividad), socio))


@router.delete(
    "/{id_actividad}/inscripciones/{id_socio}", response_model=InscripcionSalida, responses=errores(401, 403, 404, 409)
)
def desapuntar(
    id_actividad: int, id_socio: int, servicio: Actividades, biblioteca: Bib, cuenta: CuentaActual
) -> InscripcionSalida:
    """Darse de baja (antes de que empiece). La plaza pasa al primero de la lista de espera."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return InscripcionSalida.desde(servicio.desapuntar(servicio.obtener(id_actividad), socio))


@router.post(
    "/{id_actividad}/valoraciones",
    response_model=ValoracionSalida,
    status_code=status.HTTP_201_CREATED,
    responses=errores(401, 403, 404, 409, 422),
)
def valorar(
    id_actividad: int, datos: ValoracionCrear, servicio: Actividades, biblioteca: Bib, cuenta: CuentaActual
) -> ValoracionSalida:
    """Valorar una actividad a la que se asistió (hasta 30 días después). Suma puntos del plan."""
    socio = biblioteca.obtener_socio(datos.socio_id)
    exigir_propio(cuenta, socio)
    return ValoracionSalida.desde(
        servicio.valorar(servicio.obtener(id_actividad), socio, datos.estrellas, datos.comentario)
    )


del_socio = APIRouter(prefix="/socios", tags=["Actividades"])


@del_socio.get("/{id_socio}/actividades", response_model=list[MiActividadSalida], responses=errores(401, 403, 404))
def actividades_del_socio(
    id_socio: int, servicio: Actividades, biblioteca: Bib, cuenta: CuentaActual
) -> list[MiActividadSalida]:
    """Actividades a las que se ha apuntado el socio (sin las bajas), con su asistencia y si puede valorarlas."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    ahora = utilidades.ahora_utc()
    resultado = []
    for inscripcion in servicio.de_socio(socio):
        if inscripcion.estado is EstadoInscripcion.BAJA:
            continue
        actividad = inscripcion.actividad
        valoracion = servicio.valoracion_de(inscripcion)
        resultado.append(
            MiActividadSalida(
                actividad=salida(servicio, actividad, ahora),
                estado=inscripcion.estado.name,
                puesto_espera=puestos(servicio.inscripciones(actividad)).get(inscripcion.id_guardado),
                asistio=inscripcion.asistio,
                inasistencia=inscripcion.inasistencia(ahora),
                puede_valorar=servicio.puede_valorar(inscripcion, ahora) is None,
                ultimo_dia_para_valorar=servicio.ultimo_dia_para_valorar(actividad),
                estrellas=None if valoracion is None else valoracion.estrellas,
            )
        )
    return resultado
