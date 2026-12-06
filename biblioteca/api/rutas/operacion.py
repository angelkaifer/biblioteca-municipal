"""Operación diaria: préstamos, renovaciones, devoluciones, reservas y avisos."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Query, status

from ...aplicacion.paginacion import LIMITE_MAXIMO, LIMITE_POR_DEFECTO
from ...dominio.cuentas import Cuenta, Rol
from ...dominio.socios import Socio
from ..dependencias import Bib, Bibliotecario, CuentaActual, exigir_propio
from ..errores import prohibido
from ..esquemas.comunes import PaginaSalida, errores
from ..esquemas.operacion import (
    AvisoSalida,
    DevolucionCrear,
    PrestamoCrear,
    PrestamoSalida,
    ReservaCrear,
    ReservaSalida,
)

prestamos = APIRouter(prefix="/prestamos", tags=["Operación diaria"])
reservas = APIRouter(prefix="/reservas", tags=["Operación diaria"])
avisos = APIRouter(prefix="/avisos", tags=["Operación diaria"])


@prestamos.post("", response_model=PrestamoSalida, status_code=status.HTTP_201_CREATED,
                responses=errores(401, 403, 404, 409, 422))
def prestar(datos: PrestamoCrear, biblioteca: Bib, _: Bibliotecario) -> PrestamoSalida:
    """Prestar una copia a un socio en el mostrador. La fecha es la de hoy en Madrid."""
    socio = biblioteca.obtener_socio(datos.socio_id)
    return PrestamoSalida.desde(biblioteca.prestar(socio, biblioteca.obtener_ejemplar(datos.codigo_barras)))


@prestamos.get("", response_model=PaginaSalida[PrestamoSalida], responses=errores(401, 403, 422))
def listar_prestamos(
    biblioteca: Bib, _: Bibliotecario,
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
    elif cuenta.rol is not Rol.BIBLIOTECARIO:
        raise prohibido("Solo puedes renovar tus propios préstamos")  # Sin dar pistas de la copia.
    return PrestamoSalida.desde(biblioteca.renovar(ejemplar))


@prestamos.post("/{codigo}/devolver", response_model=PrestamoSalida, responses=errores(401, 403, 404, 409, 422))
def devolver(codigo: str, biblioteca: Bib, _: Bibliotecario,
             datos: Annotated[DevolucionCrear | None, Body()] = None) -> PrestamoSalida:
    """Registrar la devolución. Si vuelve peor, indicar su estado (dañada = se cobra su reposición)."""
    estado = None if datos is None else datos.a_dominio()
    return PrestamoSalida.desde(biblioteca.devolver(biblioteca.obtener_ejemplar(codigo), estado=estado))


def _socio_de_la_peticion(biblioteca: Bib, cuenta: Cuenta, id_socio: int | None) -> Socio:
    """Socio sobre el que actúa la petición: el propio para un socio; el indicado para el personal.

    Raises:
        ValueError: Si el personal no indica socio.
        ErrorApi: 403 si un socio intenta actuar por otro.
    """
    if cuenta.rol is Rol.SOCIO:
        socio = cuenta.socio
        if id_socio is not None and id_socio != socio.id:
            exigir_propio(cuenta, biblioteca.obtener_socio(id_socio))
        return socio
    if id_socio is None:
        raise ValueError("Indica el socio (socio_id)")
    return biblioteca.obtener_socio(id_socio)


@reservas.post("", response_model=ReservaSalida, status_code=status.HTTP_201_CREATED,
               responses=errores(401, 403, 404, 409, 422))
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


@avisos.post("/{codigo}/aceptar", response_model=PrestamoSalida, status_code=status.HTTP_201_CREATED,
             responses=errores(401, 403, 404, 409))
def aceptar_aviso(codigo: str, biblioteca: Bib, _: Bibliotecario) -> PrestamoSalida:
    """Entregar la copia apartada en el mostrador: se convierte en préstamo.

    Solo el personal: el préstamo empieza cuando la copia sale de la biblioteca, no desde casa.
    """
    aviso = biblioteca.aviso_de_ejemplar(biblioteca.obtener_ejemplar(codigo))
    return PrestamoSalida.desde(biblioteca.aceptar_reserva(aviso.socio, aviso.ejemplar))


@avisos.post("/{codigo}/renunciar", status_code=status.HTTP_204_NO_CONTENT, responses=errores(401, 403, 404))
def renunciar_aviso(codigo: str, biblioteca: Bib, cuenta: CuentaActual) -> None:
    """Renunciar a la copia apartada: pasa al siguiente de la cola."""
    aviso = biblioteca.aviso_de_ejemplar(biblioteca.obtener_ejemplar(codigo))
    exigir_propio(cuenta, aviso.socio)
    biblioteca.renunciar_reserva(aviso.socio, aviso.ejemplar)


@avisos.get("", response_model=list[AvisoSalida], responses=errores(401, 403))
def listar_avisos(biblioteca: Bib, _: Bibliotecario) -> list[AvisoSalida]:
    """Copias apartadas pendientes de que el socio decida, primero las que caducan antes."""
    return [AvisoSalida.desde(a) for a in biblioteca.avisos_por_caducidad()]


@avisos.post("/liberar-caducados", response_model=list[AvisoSalida], responses=errores(401, 403))
def liberar_caducados(biblioteca: Bib, _: Bibliotecario) -> list[AvisoSalida]:
    """Tarea diaria: retira los avisos vencidos y pasa cada copia al siguiente."""
    return [AvisoSalida.desde(a) for a in biblioteca.liberar_avisos_caducados()]
