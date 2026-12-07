"""Operación diaria: préstamos, renovaciones, devoluciones, reservas y avisos."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Query, status

from ...aplicacion.paginacion import LIMITE_MAXIMO, LIMITE_POR_DEFECTO
from ...aplicacion.servicio import Biblioteca, fecha_sin_conexion
from ...dominio.cuentas import Cuenta
from ...dominio.reservas import AvisoReserva
from ...dominio.socios import Socio
from ..dependencias import Bib, Bibliotecario, CuentaActual, exigir_propio
from ..errores import prohibido
from ..esquemas.comunes import PaginaSalida, errores
from ..esquemas.operacion import (
    AvisoSalida,
    DevolucionCrear,
    PlazosReservaCambio,
    PlazosReservaSalida,
    PrestamoCrear,
    PrestamoSalida,
    ReservaCrear,
    ReservaSalida,
)

prestamos = APIRouter(prefix="/prestamos", tags=["Operación diaria"])
reservas = APIRouter(prefix="/reservas", tags=["Operación diaria"])
avisos = APIRouter(prefix="/avisos", tags=["Operación diaria"])


def salida_aviso(biblioteca: Biblioteca, aviso: AvisoReserva) -> AvisoSalida:
    """Salida de un aviso con lo que el socio tendría que resolver para recogerlo hoy.

    Args:
        biblioteca: Biblioteca de la petición.
        aviso: Aviso pendiente.

    Returns:
        El esquema de salida.
    """
    return AvisoSalida.desde(aviso, biblioteca.impedimento_para_recoger(aviso))


@prestamos.post(
    "", response_model=PrestamoSalida, status_code=status.HTTP_201_CREATED, responses=errores(401, 403, 404, 409, 422)
)
def prestar(datos: PrestamoCrear, biblioteca: Bib, _: Bibliotecario) -> PrestamoSalida:
    """Prestar una copia a un socio en el mostrador. La fecha es la de hoy en Madrid.

    Si la copia estaba apartada para ese socio por su turno en la lista de espera, es la recogida.
    Un préstamo hecho sin conexión con el servidor llega después con su día real (``fecha``).
    """
    fecha = fecha_sin_conexion(datos.fecha)
    socio = biblioteca.obtener_socio(datos.socio_id)
    return PrestamoSalida.desde(biblioteca.prestar(socio, biblioteca.obtener_ejemplar(datos.codigo_barras), fecha))


@prestamos.get("", response_model=PaginaSalida[PrestamoSalida], responses=errores(401, 403, 422))
def listar_prestamos(
    biblioteca: Bib,
    _: Bibliotecario,
    activos: bool = False,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_POR_DEFECTO,
    desde: Annotated[int, Query(ge=0)] = 0,
) -> PaginaSalida[PrestamoSalida]:
    """Histórico de préstamos, o solo los abiertos con ``activos=true``."""
    pagina = biblioteca.pagina_prestamos(desde, limite, solo_activos=activos)
    return PaginaSalida.desde_pagina(pagina, PrestamoSalida.desde)


@prestamos.post("/{codigo}/renovar", response_model=PrestamoSalida, responses=errores(401, 403, 404, 409))
def renovar(codigo: str, biblioteca: Bib, cuenta: CuentaActual) -> PrestamoSalida:
    """Renovar el préstamo abierto de esa copia (una sola vez). Un socio solo renueva los suyos."""
    ejemplar = biblioteca.obtener_ejemplar(codigo)
    abierto = biblioteca.prestamo_activo(ejemplar)
    if abierto is not None:
        exigir_propio(cuenta, abierto.socio)
    elif not cuenta.es_personal:
        raise prohibido("Solo puedes renovar tus propios préstamos")  # Sin dar pistas de la copia.
    return PrestamoSalida.desde(biblioteca.renovar(ejemplar))


@prestamos.post("/{codigo}/devolver", response_model=PrestamoSalida, responses=errores(401, 403, 404, 409, 422))
def devolver(
    codigo: str, biblioteca: Bib, _: Bibliotecario, datos: Annotated[DevolucionCrear | None, Body()] = None
) -> PrestamoSalida:
    """Registrar la devolución. Si vuelve peor, indicar su estado (dañada = se cobra su reposición).

    Una devolución hecha sin conexión con el servidor llega después con su día real (``fecha``):
    el retraso y la multa se cuentan hasta ese día.
    """
    estado = None if datos is None else datos.a_dominio()
    fecha = None if datos is None else fecha_sin_conexion(datos.fecha)
    return PrestamoSalida.desde(biblioteca.devolver(biblioteca.obtener_ejemplar(codigo), fecha, estado))


def _socio_de_la_peticion(biblioteca: Bib, cuenta: Cuenta, id_socio: int | None) -> Socio:
    """Socio sobre el que actúa la petición: el propio para un socio; el indicado para el personal.

    Raises:
        ValueError: Si el personal no indica socio.
        ErrorApi: 403 si un socio intenta actuar por otro.
    """
    socio = cuenta.socio
    if socio is not None:  # Cuenta de socio (las del personal no tienen socio).
        if id_socio is not None and id_socio != socio.id:
            exigir_propio(cuenta, biblioteca.obtener_socio(id_socio))
        return socio
    if id_socio is None:
        raise ValueError("Indica el socio (socio_id)")
    return biblioteca.obtener_socio(id_socio)


@reservas.post(
    "", response_model=ReservaSalida, status_code=status.HTTP_201_CREATED, responses=errores(401, 403, 404, 409, 422)
)
def reservar(datos: ReservaCrear, biblioteca: Bib, cuenta: CuentaActual) -> ReservaSalida:
    """Apuntarse a la lista de espera de una obra sin copias libres."""
    socio = _socio_de_la_peticion(biblioteca, cuenta, datos.socio_id)
    posicion = biblioteca.reservar(socio, biblioteca.obtener_obra(datos.obra_id))
    return ReservaSalida(obra_id=datos.obra_id, socio_id=socio.id, posicion=posicion)


@reservas.delete("/{id_obra}", status_code=status.HTTP_204_NO_CONTENT, responses=errores(401, 403, 404, 409))
def cancelar_reserva(id_obra: int, biblioteca: Bib, cuenta: CuentaActual, socio_id: int | None = None) -> None:
    """Salir de la lista de espera de una obra (el personal indica ``socio_id``)."""
    socio = _socio_de_la_peticion(biblioteca, cuenta, socio_id)
    biblioteca.cancelar_reserva(socio, biblioteca.obtener_obra(id_obra))


@avisos.get("/plazos", response_model=PlazosReservaSalida, responses=errores(401))
def ver_plazos(biblioteca: Bib, _: CuentaActual) -> PlazosReservaSalida:
    """Días para aceptar y para recoger una copia apartada (el portal los explica al socio)."""
    return PlazosReservaSalida.desde(biblioteca.plazos_reserva)


@avisos.patch("/plazos", response_model=PlazosReservaSalida, responses=errores(401, 403, 422))
def cambiar_plazos(datos: PlazosReservaCambio, biblioteca: Bib, _: Bibliotecario) -> PlazosReservaSalida:
    """Cambiar los plazos. Los avisos ya dados conservan los suyos."""
    return PlazosReservaSalida.desde(biblioteca.cambiar_plazos_reserva(**datos.model_dump(exclude_none=True)))


@avisos.post("/{codigo}/aceptar", response_model=AvisoSalida, responses=errores(401, 403, 404, 409))
def aceptar_aviso(codigo: str, biblioteca: Bib, cuenta: CuentaActual) -> AvisoSalida:
    """Aceptar la copia apartada (el propio socio desde el portal, o el personal).

    No es un préstamo: se le guarda unos días para que la recoja; el préstamo empieza cuando el
    mostrador se la entrega con ``POST /prestamos``.
    """
    aviso = biblioteca.aviso_de_ejemplar(biblioteca.obtener_ejemplar(codigo))
    exigir_propio(cuenta, aviso.socio)
    return salida_aviso(biblioteca, biblioteca.aceptar_reserva(aviso.socio, aviso.ejemplar))


@avisos.post("/{codigo}/renunciar", status_code=status.HTTP_204_NO_CONTENT, responses=errores(401, 403, 404))
def renunciar_aviso(codigo: str, biblioteca: Bib, cuenta: CuentaActual) -> None:
    """Renunciar a la copia apartada: pasa al siguiente de la cola."""
    aviso = biblioteca.aviso_de_ejemplar(biblioteca.obtener_ejemplar(codigo))
    exigir_propio(cuenta, aviso.socio)
    biblioteca.renunciar_reserva(aviso.socio, aviso.ejemplar)


@avisos.get("", response_model=list[AvisoSalida], responses=errores(401, 403))
def listar_avisos(biblioteca: Bib, _: Bibliotecario) -> list[AvisoSalida]:
    """Copias apartadas por turno de la lista de espera (por aceptar o por recoger), primero las que caducan antes."""
    return [salida_aviso(biblioteca, a) for a in biblioteca.avisos_por_caducidad()]


@avisos.post("/liberar-caducados", response_model=list[AvisoSalida], responses=errores(401, 403))
def liberar_caducados(biblioteca: Bib, _: Bibliotecario) -> list[AvisoSalida]:
    """Tarea diaria: retira los avisos vencidos y pasa cada copia al siguiente."""
    return [AvisoSalida.desde(a) for a in biblioteca.liberar_avisos_caducados()]
