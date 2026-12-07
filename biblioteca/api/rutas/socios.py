"""Socios: inscripción y gestión (personal) y consulta de lo propio (cada socio, desde el portal)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from ...aplicacion.avisos import ErrorEnvio
from ...aplicacion.paginacion import LIMITE_MAXIMO, LIMITE_POR_DEFECTO
from ...dominio.errores import ReglaIncumplida
from ...dominio.obras import Audiovisual, Libro, Revista
from ..dependencias import Avisos, Bib, Bibliotecario, CuentaActual, Cuentas, exigir_propio
from ..esquemas.auth import CodigoAccesoEntrada, CodigoAccesoSalida
from ..esquemas.comunes import PaginaSalida, errores
from ..esquemas.fidelidad import PuntuacionSalida
from ..esquemas.operacion import AvisoSalida, PagoCrear, PagoSalida, PrestamoSalida
from ..esquemas.socios import (
    CondicionesSalida,
    ContactoCambio,
    ReservaDeSocioSalida,
    SocioCambios,
    SocioCrear,
    SocioSalida,
    SuspensionCrear,
)
from .operacion import salida_aviso

PLAZOS = {"libro": Libro.PLAZO_PRESTAMO, "revista": Revista.PLAZO_PRESTAMO, "audiovisual": Audiovisual.PLAZO_PRESTAMO}
TIPO_OBRA = {Libro: "libro", Revista: "revista", Audiovisual: "audiovisual"}

router = APIRouter(prefix="/socios", tags=["Socios y pagos"])


@router.post("", response_model=SocioSalida, status_code=status.HTTP_201_CREATED,
             responses=errores(401, 403, 409, 422))
def inscribir(datos: SocioCrear, biblioteca: Bib, _: Bibliotecario) -> SocioSalida:
    """Inscribir a un socio. Para que use el portal, dale después un código de acceso."""
    socio = datos.a_dominio()
    biblioteca.registrar_socio(socio)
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
    """Préstamos del socio: todos, o solo los abiertos con ``activos=true``.

    Los abiertos dicen si se pueden renovar ahora (``motivo_no_renovar`` vacío) o por qué no.
    """
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    prestamos = biblioteca.prestamos_activos_de(socio) if activos else biblioteca.prestamos_de(socio)
    return [PrestamoSalida.desde(p, biblioteca.motivo_para_no_renovar(p) if p.activo else None)
            for p in prestamos]


@router.get("/{id_socio}/avisos", response_model=list[AvisoSalida], responses=errores(401, 403, 404))
def avisos_del_socio(id_socio: int, biblioteca: Bib, cuenta: CuentaActual) -> list[AvisoSalida]:
    """Copias apartadas para el socio por su turno: por aceptar o por recoger."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return [salida_aviso(biblioteca, a) for a in biblioteca.avisos_de(socio)]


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


@router.post("/{id_socio}/codigo-acceso", response_model=CodigoAccesoSalida, status_code=status.HTTP_201_CREATED,
             responses=errores(401, 403, 404, 409))
def dar_codigo_acceso(id_socio: int, biblioteca: Bib, cuentas: Cuentas, avisos: Avisos, cuenta: Bibliotecario,
                      datos: CodigoAccesoEntrada | None = None) -> CodigoAccesoSalida:
    """Crear un código de acceso de un solo uso (72 h) para que el socio active su cuenta o
    recupere su contraseña en el portal. Anula los anteriores. Solo se muestra esta vez.

    Con ``enviar_email`` también se envía al email del socio. Si el envío falla, el código
    se crea igual y la respuesta dice por qué no salió el email."""
    socio = biblioteca.obtener_socio(id_socio)
    claro, codigo = cuentas.dar_codigo_acceso(socio, por=cuenta)
    salida = CodigoAccesoSalida(codigo=claro, caduca=codigo.caduca, numero_carnet=socio.numero_carnet)
    if datos is not None and datos.enviar_email:
        try:
            avisos.enviar_codigo(codigo, claro)
            salida.email_enviado = True
        except (ReglaIncumplida, ErrorEnvio) as error:
            salida.error_email = str(error)
    return salida


@router.get("/{id_socio}/reservas", response_model=list[ReservaDeSocioSalida], responses=errores(401, 403, 404))
def reservas_del_socio(id_socio: int, biblioteca: Bib, cuenta: CuentaActual) -> list[ReservaDeSocioSalida]:
    """Listas de espera del socio, con su puesto en cada una."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return [ReservaDeSocioSalida(obra_id=r.obra.id, titulo=r.obra.titulo, tipo=TIPO_OBRA[type(r.obra)],
                                 posicion=r.posicion, en_cola=r.en_cola) for r in biblioteca.reservas_de(socio)]


@router.get("/{id_socio}/condiciones", response_model=CondicionesSalida, responses=errores(401, 403, 404))
def condiciones_del_socio(id_socio: int, biblioteca: Bib, cuenta: CuentaActual) -> CondicionesSalida:
    """Condiciones de préstamo del socio hoy y cuántos préstamos tiene abiertos."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    condiciones, plazos = biblioteca.condiciones(socio), biblioteca.plazos_reserva
    return CondicionesSalida(limite_prestamos=condiciones.limite_prestamos,
                             prestamos_abiertos=len(biblioteca.prestamos_activos_de(socio)),
                             renovaciones=condiciones.renovaciones, dias_para_aceptar=plazos.dias_para_aceptar,
                             dias_para_recoger=plazos.dias_para_recoger + condiciones.dias_extra_recoger, motivo=condiciones.motivo,
                             nivel=condiciones.nivel, plazos=PLAZOS)


@router.get("/{id_socio}/fidelidad", response_model=PuntuacionSalida, responses=errores(401, 403, 404))
def fidelidad_del_socio(id_socio: int, biblioteca: Bib, cuenta: CuentaActual) -> PuntuacionSalida:
    """Nivel del socio en el plan de fidelidad: puntos por antigüedad y por uso, sellos y apuntes recientes."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    puntuacion = biblioteca.puntuacion(socio)
    return PuntuacionSalida.desde(puntuacion, biblioteca.movimientos_de(socio, puntuacion.uso_desde))


@router.patch("/{id_socio}/contacto", response_model=SocioSalida, responses=errores(401, 403, 404, 422))
def cambiar_contacto(id_socio: int, datos: ContactoCambio, biblioteca: Bib, cuenta: CuentaActual) -> SocioSalida:
    """Cambiar email y teléfono de contacto (el propio socio o el personal). No cambia el email de acceso."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return SocioSalida.desde(biblioteca.cambiar_contacto(socio, datos.email, datos.telefono or None))
