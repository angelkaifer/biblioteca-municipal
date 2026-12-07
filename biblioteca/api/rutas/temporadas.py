"""Temporadas del plan de fidelidad: rutas de retos con premios por el camino.

- Cualquiera ve la temporada vigente (portal, quiosco, «Cómo funciona»): reglas, sin datos de nadie.
- El personal programa temporadas; una vez empezada solo cambian el nombre y el fin.
- Cada socio ve su progreso y sus sellos en /socios/{id}/temporada.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from ...dominio.utilidades import hoy
from ..dependencias import Bib, Bibliotecario, CuentaActual, LimitePublico, Temporadas, exigir_propio
from ..esquemas.comunes import errores
from ..esquemas.temporadas import (
    MiTemporadaSalida,
    ProgresoSalida,
    SelloSalida,
    TemporadaCambio,
    TemporadaCrear,
    TemporadaSalida,
    TiposRetoSalida,
)

router = APIRouter(prefix="/temporadas", tags=["Temporadas"])


@router.get("/actual", response_model=TemporadaSalida | None, dependencies=[LimitePublico], responses=errores(429))
def actual(temporadas: Temporadas) -> TemporadaSalida | None:
    """Temporada de hoy con sus rutas, retos y premios, o null si no hay."""
    temporada = temporadas.en_curso()
    return None if temporada is None else TemporadaSalida.desde(temporada, hoy(), temporadas.nombre_seccion)


@router.get("/tipos-reto", response_model=TiposRetoSalida, responses=errores(401, 403))
def tipos_de_reto(_: Bibliotecario) -> TiposRetoSalida:
    """Tipos de reto que el programa comprueba solo, y los tipos de obra posibles."""
    return TiposRetoSalida.crear()


@router.get("", response_model=list[TemporadaSalida], responses=errores(401, 403))
def listar(temporadas: Temporadas, _: Bibliotecario) -> list[TemporadaSalida]:
    """Todas las temporadas, de la más reciente a la más antigua."""
    dia = hoy()
    return [TemporadaSalida.desde(t, dia, temporadas.nombre_seccion) for t in temporadas.todas()]


@router.post("", response_model=TemporadaSalida, status_code=status.HTTP_201_CREATED,
             responses=errores(401, 403, 404, 409, 422))
def crear(datos: TemporadaCrear, temporadas: Temporadas, _: Bibliotecario) -> TemporadaSalida:
    """Programar una temporada. Sin premios, los de fábrica. No puede coincidir en fechas con otra."""
    cambios = datos.a_cambios()
    temporada = temporadas.crear(cambios.pop("nombre"), cambios.pop("inicio"), cambios.pop("fin"),
                                 cambios.pop("rutas"), **cambios)
    return TemporadaSalida.desde(temporada, hoy(), temporadas.nombre_seccion)


@router.get("/{id_temporada}", response_model=TemporadaSalida, responses=errores(401, 403, 404))
def ver(id_temporada: int, temporadas: Temporadas, _: Bibliotecario) -> TemporadaSalida:
    """Una temporada."""
    return TemporadaSalida.desde(temporadas.obtener(id_temporada), hoy(), temporadas.nombre_seccion)


@router.patch("/{id_temporada}", response_model=TemporadaSalida, responses=errores(401, 403, 404, 409, 422))
def modificar(id_temporada: int, datos: TemporadaCambio, temporadas: Temporadas, _: Bibliotecario) -> TemporadaSalida:
    """Corregir una temporada. Empezada, solo el nombre y el fin (no antes de hoy)."""
    temporada = temporadas.modificar(temporadas.obtener(id_temporada), **datos.a_cambios())
    return TemporadaSalida.desde(temporada, hoy(), temporadas.nombre_seccion)


del_socio = APIRouter(prefix="/socios", tags=["Temporadas"])


@del_socio.get("/{id_socio}/temporada", response_model=MiTemporadaSalida, responses=errores(401, 403, 404))
def temporada_del_socio(id_socio: int, temporadas: Temporadas, biblioteca: Bib, cuenta: CuentaActual) -> MiTemporadaSalida:
    """Cómo va el socio en la ruta de la temporada de hoy, y todos sus sellos de temporada."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    progreso = temporadas.progreso(socio)
    sello = None if progreso is None else temporadas.sello_de(socio, progreso.temporada)
    return MiTemporadaSalida(
        progreso=None if progreso is None else ProgresoSalida.desde(progreso, sello, temporadas.nombre_seccion),
        sellos=[SelloSalida.desde(s) for s in temporadas.sellos_de(socio)])
