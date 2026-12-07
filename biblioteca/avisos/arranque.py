"""Construcción de los canales y del servicio de avisos a partir de los ajustes del entorno."""

from __future__ import annotations

from ..api.ajustes import AjustesEnvio
from ..aplicacion.avisos import CanalAviso, ServicioAvisos
from ..aplicacion.privacidad import ServicioPrivacidad
from ..aplicacion.puertos import UnidadDeTrabajo
from ..aplicacion.servicio import Biblioteca
from ..dominio.notificaciones import Canal
from ..infraestructura.canales import CanalConsola, CanalEmailSmtp, CanalPush, SeguridadSmtp


def crear_canales(ajustes: AjustesEnvio, *, push: bool = True) -> dict[Canal, CanalAviso]:
    """Crea los adaptadores de los canales configurados.

    Args:
        ajustes: Ajustes de envío.
        push: Si se crea el canal push (solo el proceso de avisos lo necesita).

    Returns:
        Adaptador de cada canal disponible (vacío si no hay nada configurado).

    Raises:
        ValueError: Si la configuración del correo no es válida.
    """
    canales: dict[Canal, CanalAviso] = {}
    if ajustes.correo == "consola":
        canales[Canal.EMAIL] = CanalConsola(Canal.EMAIL)
    elif ajustes.correo == "smtp":
        clave = ajustes.smtp_clave.get_secret_value() if ajustes.smtp_clave is not None else None
        canales[Canal.EMAIL] = CanalEmailSmtp(ajustes.smtp_host, ajustes.smtp_puerto,
                                              SeguridadSmtp(ajustes.smtp_seguridad), ajustes.remitente,
                                              usuario=ajustes.smtp_usuario, clave=clave)
    if push and ajustes.vapid_privada is not None:
        canales[Canal.PUSH] = CanalPush(ajustes.vapid_privada.get_secret_value(), ajustes.vapid_contacto)
    return canales


def crear_servicio(ajustes: AjustesEnvio, uow: UnidadDeTrabajo,
                   canales: dict[Canal, CanalAviso]) -> ServicioAvisos:
    """Crea el servicio de avisos sobre una unidad de trabajo.

    Args:
        ajustes: Ajustes (nombre de la biblioteca y URL pública).
        uow: Unidad de trabajo.
        canales: Adaptadores de envío.

    Returns:
        El servicio, que libera las copias apartadas caducadas al hacer la tarea diaria, aplica los
        plazos de conservación de datos una vez al día y avisa antes de una baja por carnet caducado.
    """
    biblioteca = Biblioteca(ajustes.nombre, ajustes.municipio, uow=uow)
    privacidad = ServicioPrivacidad(uow, biblioteca)
    return ServicioAvisos(uow, canales, nombre_biblioteca=ajustes.nombre, url_publica=ajustes.url_publica,
                          liberar_caducados=biblioteca.liberar_avisos_caducados,
                          plazos_privacidad=privacidad.aplicar_plazos,
                          por_dar_de_baja=privacidad.socios_por_dar_de_baja)
