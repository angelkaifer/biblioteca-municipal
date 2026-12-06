"""Socios: inscripción y gestión (personal) y consulta de lo propio (cada socio)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from ...aplicacion.paginacion import LIMITE_MAXIMO, LIMITE_POR_DEFECTO
from ..dependencias import Bib, Bibliotecario, CuentaActual, Cuentas, exigir_propio
from ..esquemas.comunes import PaginaSalida, errores
from ..esquemas.operacion import AvisoSalida, PagoCrear, PagoSalida, PrestamoSalida
from ..esquemas.socios import SocioCambios, SocioCrear, SocioSalida, SuspensionCrear

router = APIRouter(prefix="/socios", tags=["Socios y pagos"])


@router.post("", response_model=SocioSalida, status_code=status.HTTP_201_CREATED,
             responses=errores(401, 403, 409, 422))
def inscribir(datos: SocioCrear, biblioteca: Bib, cuentas: Cuentas, _: Bibliotecario) -> SocioSalida:
    """Inscribir a un socio y, si se da contraseña inicial, crear su cuenta (todo o nada)."""
    socio = datos.a_dominio()
    if datos.contrasena_inicial is None:
        biblioteca.registrar_socio(socio)
    else:
        cuentas.inscribir_socio(biblioteca, socio, datos.contrasena_inicial.get_secret_value(), datos.email_acceso)
    return SocioSalida.desde(socio)


@router.get("", response_model=PaginaSalida[SocioSalida], responses=errores(401, 403, 422))
def listar_socios(
    biblioteca: Bib, _: Bibliotecario,
    documento: Annotated[str | None, Query(max_length=20, description="DNI o NIE exacto")] = None,
    limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_POR_DEFECTO,
    desde: Annotated[int, Query(ge=0)] = 0,
) -> PaginaSalida[SocioSalida]:
    """Listar socios en orden de alta, o buscar uno por su DNI/NIE (página con 0 o 1 socios)."""
    if documento is not None:
        socio = biblioteca.buscar_socio_por_documento(documento)
        encontrados = [] if socio is None else [SocioSalida.desde(socio)]
        return PaginaSalida(elementos=encontrados, total=len(encontrados), desde=0, limite=limite)
    return PaginaSalida.desde_pagina(biblioteca.pagina_socios(desde, limite), SocioSalida.desde)


@router.get("/{id_socio}", response_model=SocioSalida, responses=errores(401, 403, 404))
def ver_socio(id_socio: int, biblioteca: Bib, cuenta: CuentaActual) -> SocioSalida:
    """Ficha, tipo, estado y deuda. Un socio solo ve la suya."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return SocioSalida.desde(socio)


@router.patch("/{id_socio}", response_model=SocioSalida, responses=errores(401, 403, 404, 422))
def cambiar_socio(id_socio: int, datos: SocioCambios, biblioteca: Bib, _: Bibliotecario) -> SocioSalida:
    """Corregir datos o renovar el carnet (nueva ``caducidad_carnet``)."""
    return SocioSalida.desde(biblioteca.modificar_socio(biblioteca.obtener_socio(id_socio), **datos.a_cambios()))


@router.post("/{id_socio}/suspension", response_model=SocioSalida, responses=errores(401, 403, 404, 409, 422))
def suspender(id_socio: int, datos: SuspensionCrear, biblioteca: Bib, _: Bibliotecario) -> SocioSalida:
    """Suspender hasta una fecha (incluida)."""
    return SocioSalida.desde(biblioteca.suspender_socio(biblioteca.obtener_socio(id_socio), datos.hasta))


@router.delete("/{id_socio}/suspension", response_model=SocioSalida, responses=errores(401, 403, 404, 409))
def levantar_suspension(id_socio: int, biblioteca: Bib, _: Bibliotecario) -> SocioSalida:
    """Levantar la suspensión antes de tiempo."""
    return SocioSalida.desde(biblioteca.reactivar_socio(biblioteca.obtener_socio(id_socio)))


@router.post("/{id_socio}/baja", response_model=SocioSalida, responses=errores(401, 403, 404, 409))
def dar_de_baja(id_socio: int, biblioteca: Bib, _: Bibliotecario) -> SocioSalida:
    """Dar de baja (irreversible): sale de las colas, sus avisos pasan al siguiente y su cuenta se desactiva."""
    return SocioSalida.desde(biblioteca.dar_de_baja_socio(biblioteca.obtener_socio(id_socio)))


@router.get("/{id_socio}/prestamos", response_model=list[PrestamoSalida], responses=errores(401, 403, 404))
def prestamos_del_socio(id_socio: int, biblioteca: Bib, cuenta: CuentaActual,
                        activos: bool = False) -> list[PrestamoSalida]:
    """Préstamos del socio: todos, o solo los abiertos con ``activos=true``."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    prestamos = biblioteca.prestamos_activos_de(socio) if activos else biblioteca.prestamos_de(socio)
    return [PrestamoSalida.desde(p) for p in prestamos]


@router.get("/{id_socio}/avisos", response_model=list[AvisoSalida], responses=errores(401, 403, 404))
def avisos_del_socio(id_socio: int, biblioteca: Bib, cuenta: CuentaActual) -> list[AvisoSalida]:
    """Copias apartadas para el socio, pendientes de que decida."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return [AvisoSalida.desde(a) for a in biblioteca.avisos_de(socio)]


@router.get("/{id_socio}/pagos", response_model=list[PagoSalida], responses=errores(401, 403, 404))
def pagos_del_socio(id_socio: int, biblioteca: Bib, cuenta: CuentaActual) -> list[PagoSalida]:
    """Recibos del socio."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return [PagoSalida.desde(p) for p in biblioteca.pagos_de(socio)]


@router.post("/{id_socio}/pagos", response_model=PagoSalida, status_code=status.HTTP_201_CREATED,
             responses=errores(401, 403, 404, 409, 422))
def cobrar(id_socio: int, datos: PagoCrear, biblioteca: Bib, _: Bibliotecario) -> PagoSalida:
    """Cobrar deuda (total o parcial). No se puede cobrar más de lo que debe."""
    socio = biblioteca.obtener_socio(id_socio)
    return PagoSalida.desde(biblioteca.pagar_multa(socio, datos.importe, concepto=datos.concepto))
