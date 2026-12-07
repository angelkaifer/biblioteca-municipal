"""Avisos al socio: pantalla Mensajes del personal (registro, ajustes, plantillas), preferencias del
socio y sus dispositivos con notificaciones push."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request, status

from ...aplicacion.paginacion import LIMITE_MAXIMO, LIMITE_POR_DEFECTO
from ...dominio.notificaciones import EstadoAviso, TipoAviso
from ..dependencias import Avisos, Bib, Bibliotecario, CuentaActual, exigir_propio
from ..esquemas.comunes import PaginaSalida, errores, nombres
from ..esquemas.mensajes import (
    AjustesAvisosCambio,
    AjustesAvisosSalida,
    ClavePublicaSalida,
    MensajeSalida,
    NotificacionSalida,
    PlantillaCambio,
    PlantillaSalida,
    PruebaEntrada,
    RecordatoriosCambio,
    ResumenSalida,
    SuscripcionCrear,
    SuscripcionSalida,
    VistaPreviaEntrada,
)
from ..esquemas.socios import SocioSalida

router = APIRouter(prefix="/mensajes", tags=["Mensajes"])
push = APIRouter(prefix="/push", tags=["Mensajes"])
del_socio = APIRouter(prefix="/socios", tags=["Mensajes"])  # Mensajes, recordatorios y dispositivos de un socio.

Tipo = nombres(TipoAviso)


def _plantilla(avisos: Avisos, tipo: TipoAviso) -> PlantillaSalida:
    return next(PlantillaSalida.desde(p, editada) for p, editada in avisos.plantillas() if p.tipo is tipo)


@router.get("", response_model=PaginaSalida[NotificacionSalida], responses=errores(401, 403, 422))
def registro(avisos: Avisos, biblioteca: Bib, _: Bibliotecario,
             estado: Annotated[nombres(EstadoAviso) | None, Query()] = None,  # type: ignore[valid-type]
             socio: Annotated[int | None, Query(description="Id del socio")] = None,
             desde: Annotated[int, Query(ge=0)] = 0,
             limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_POR_DEFECTO,
             ) -> PaginaSalida[NotificacionSalida]:
    """Registro de avisos, el más reciente primero."""
    del_socio = biblioteca.obtener_socio(socio) if socio is not None else None
    pagina = avisos.mensajes(EstadoAviso[estado] if estado else None, del_socio, desde, limite)
    return PaginaSalida.desde_pagina(pagina, NotificacionSalida.desde)


@router.get("/resumen", response_model=ResumenSalida, responses=errores(401, 403))
def resumen(avisos: Avisos, _: Bibliotecario) -> ResumenSalida:
    """Si los avisos están activos, qué canales hay y cuántos están pendientes o fallidos."""
    return ResumenSalida.desde(avisos.resumen())


@router.post("/{id_notificacion}/reintentar", response_model=NotificacionSalida, responses=errores(401, 403, 404, 409))
def reintentar(id_notificacion: int, avisos: Avisos, _: Bibliotecario) -> NotificacionSalida:
    """Volver a poner en cola un aviso fallido (p. ej. tras corregir el email del socio)."""
    return NotificacionSalida.desde(avisos.reintentar(id_notificacion))


@router.get("/ajustes", response_model=AjustesAvisosSalida, responses=errores(401, 403))
def ver_ajustes(avisos: Avisos, _: Bibliotecario) -> AjustesAvisosSalida:
    """Ajustes de los avisos."""
    return AjustesAvisosSalida.desde(avisos.ajustes())


@router.patch("/ajustes", response_model=AjustesAvisosSalida, responses=errores(401, 403, 422))
def cambiar_ajustes(datos: AjustesAvisosCambio, avisos: Avisos, _: Bibliotecario) -> AjustesAvisosSalida:
    """Activar o pausar los avisos y cambiar plazos, hora y pie."""
    cambios = datos.model_dump(exclude_unset=True)
    return AjustesAvisosSalida.desde(avisos.cambiar_ajustes(**cambios))


@router.get("/plantillas", response_model=list[PlantillaSalida], responses=errores(401, 403))
def plantillas(avisos: Avisos, _: Bibliotecario) -> list[PlantillaSalida]:
    """Textos de cada tipo de aviso."""
    return [PlantillaSalida.desde(p, editada) for p, editada in avisos.plantillas()]


@router.patch("/plantillas/{tipo}", response_model=PlantillaSalida, responses=errores(401, 403, 422))
def cambiar_plantilla(tipo: Tipo, datos: PlantillaCambio, avisos: Avisos,  # type: ignore[valid-type]
                      _: Bibliotecario) -> PlantillaSalida:
    """Cambiar el texto de un tipo de aviso o desactivarlo."""
    avisos.cambiar_plantilla(TipoAviso[tipo], **datos.model_dump(exclude_unset=True))
    return _plantilla(avisos, TipoAviso[tipo])


@router.post("/plantillas/{tipo}/restaurar", response_model=PlantillaSalida, responses=errores(401, 403, 422))
def restaurar_plantilla(tipo: Tipo, avisos: Avisos, _: Bibliotecario) -> PlantillaSalida:  # type: ignore[valid-type]
    """Volver al texto original."""
    avisos.restaurar_plantilla(TipoAviso[tipo])
    return _plantilla(avisos, TipoAviso[tipo])


@router.post("/plantillas/{tipo}/vista-previa", response_model=MensajeSalida, responses=errores(401, 403, 422))
def vista_previa(tipo: Tipo, datos: VistaPreviaEntrada, avisos: Avisos,  # type: ignore[valid-type]
                 _: Bibliotecario) -> MensajeSalida:
    """Cómo quedaría un texto con datos de ejemplo, sin guardarlo."""
    return MensajeSalida.desde(avisos.vista_previa(TipoAviso[tipo], datos.asunto, datos.cuerpo, datos.texto_push))


@router.post("/prueba", status_code=status.HTTP_204_NO_CONTENT, responses=errores(401, 403, 409, 422) | {
    502: {"description": "El servidor de correo no lo aceptó"}})
def correo_de_prueba(datos: PruebaEntrada, avisos: Avisos, _: Bibliotecario) -> None:
    """Enviar un correo de prueba para comprobar la configuración del servidor de correo."""
    avisos.enviar_prueba(datos.para)


# ------------------------------------------------------------ push
@push.get("/clave-publica", response_model=ClavePublicaSalida, responses=errores(401))
def clave_publica(request: Request, _: CuentaActual) -> ClavePublicaSalida:
    """Clave pública VAPID con la que el navegador se suscribe."""
    return ClavePublicaSalida(clave=request.app.state.ajustes.vapid_publica)


@del_socio.get("/{id_socio}/mensajes", response_model=PaginaSalida[NotificacionSalida],
               responses=errores(401, 403, 404, 422))
def mensajes_del_socio(id_socio: int, avisos: Avisos, biblioteca: Bib, cuenta: CuentaActual,
                       desde: Annotated[int, Query(ge=0)] = 0,
                       limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE_POR_DEFECTO,
                       ) -> PaginaSalida[NotificacionSalida]:
    """Avisos enviados a un socio (el propio socio o el personal)."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return PaginaSalida.desde_pagina(avisos.mensajes(socio=socio, desde=desde, limite=limite),
                                     NotificacionSalida.desde)


@del_socio.patch("/{id_socio}/recordatorios", response_model=SocioSalida, responses=errores(401, 403, 404, 422))
def cambiar_recordatorios(id_socio: int, datos: RecordatoriosCambio, avisos: Avisos, biblioteca: Bib,
                          cuenta: CuentaActual) -> SocioSalida:
    """Activar o quitar los recordatorios opcionales (vence pronto, recoger mañana)."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return SocioSalida.desde(avisos.cambiar_recordatorios(socio, datos.activos))


@del_socio.get("/{id_socio}/push", response_model=list[SuscripcionSalida], responses=errores(401, 403, 404))
def dispositivos(id_socio: int, avisos: Avisos, biblioteca: Bib, cuenta: CuentaActual) -> list[SuscripcionSalida]:
    """Dispositivos del socio con las notificaciones activadas."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return [SuscripcionSalida.desde(s) for s in avisos.suscripciones(socio)]


@del_socio.post("/{id_socio}/push", response_model=SuscripcionSalida, status_code=status.HTTP_201_CREATED,
                 responses=errores(401, 403, 404, 422))
def suscribir(id_socio: int, datos: SuscripcionCrear, avisos: Avisos, biblioteca: Bib,
              cuenta: CuentaActual) -> SuscripcionSalida:
    """Activar las notificaciones en este dispositivo (lo llama Mi biblioteca)."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    return SuscripcionSalida.desde(avisos.suscribir(socio, datos.endpoint, datos.keys.p256dh, datos.keys.auth,
                                                    datos.dispositivo))


@del_socio.delete("/{id_socio}/push/{id_suscripcion}", status_code=status.HTTP_204_NO_CONTENT,
                   responses=errores(401, 403, 404))
def quitar_dispositivo(id_socio: int, id_suscripcion: int, avisos: Avisos, biblioteca: Bib,
                       cuenta: CuentaActual) -> None:
    """Dejar de recibir notificaciones en un dispositivo."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    avisos.quitar_suscripcion(socio, id_suscripcion)
