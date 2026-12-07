"""Dependencias de FastAPI: lo que cada endpoint recibe ya preparado.

- Una unidad de trabajo (una conexión) por petición, cerrada siempre al terminar.
- La Biblioteca y los servicios de cuentas, avisos, actividades, temporadas, importación y privacidad sobre esa
  misma unidad de trabajo.
- La cuenta que hace la petición, a partir del token, y las comprobaciones de rol.

Los objetos de larga vida (ajustes, motor, cifrador, limitador) se crean una vez en
create_app y se guardan en ``app.state``.
"""

from __future__ import annotations

from typing import Annotated, Iterator

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer

from ..aplicacion.actividades import ServicioActividades
from ..aplicacion.avisos import ServicioAvisos
from ..aplicacion.cuentas import ServicioCuentas
from ..aplicacion.importacion import ServicioImportacion
from ..aplicacion.personal import ServicioPersonal
from ..aplicacion.privacidad import ServicioPrivacidad
from ..aplicacion.servicio import Biblioteca
from ..aplicacion.temporadas import ServicioTemporadas
from ..avisos.arranque import crear_servicio
from ..dominio.cuentas import Cuenta, Rol
from ..dominio.errores import NoEncontrado
from ..dominio.socios import Socio
from ..infraestructura.sql import UnidadDeTrabajoSql
from .ajustes import Ajustes
from .auditoria import anotar_cuenta
from .errores import ErrorApi, no_autenticado, prohibido
from .seguridad import leer_token

PREFIJO = "/api/v1"

# auto_error=False: sin token no se corta aquí, así el catálogo público también lo usa.
_esquema_oauth = OAuth2PasswordBearer(tokenUrl=f"{PREFIJO}/auth/token", auto_error=False)


def ajustes(request: Request) -> Ajustes:
    """Ajustes de la aplicación."""
    return request.app.state.ajustes


def unidad_de_trabajo(request: Request) -> Iterator[UnidadDeTrabajoSql]:
    """Abre una unidad de trabajo para la petición y la cierra al terminar, falle o no.

    Yields:
        La unidad de trabajo.
    """
    uow = UnidadDeTrabajoSql(request.app.state.motor)
    try:
        yield uow
    finally:
        uow.cerrar()


UoW = Annotated[UnidadDeTrabajoSql, Depends(unidad_de_trabajo)]


def biblioteca(uow: UoW, request: Request) -> Biblioteca:
    """Biblioteca sobre la unidad de trabajo de la petición."""
    datos: Ajustes = request.app.state.ajustes
    return Biblioteca(datos.nombre, datos.municipio, uow=uow)


def servicio_cuentas(uow: UoW, request: Request) -> ServicioCuentas:
    """Servicio de cuentas sobre la unidad de trabajo de la petición."""
    return ServicioCuentas(uow, request.app.state.cifrador)


def servicio_avisos(uow: UoW, request: Request) -> ServicioAvisos:
    """Servicio de avisos sobre la unidad de trabajo de la petición (sin canal push: eso es del proceso de avisos)."""
    return crear_servicio(request.app.state.ajustes, uow, request.app.state.canales)


def servicio_actividades(uow: UoW) -> ServicioActividades:
    """Servicio de actividades sobre la unidad de trabajo de la petición."""
    return ServicioActividades(uow)


def servicio_importacion(
    uow: UoW, bib: Annotated[Biblioteca, Depends(biblioteca)], request: Request
) -> ServicioImportacion:
    """Servicio de importación con las fuentes en línea configuradas al crear la app."""
    return ServicioImportacion(uow, bib, request.app.state.consultas_isbn)


def servicio_temporadas(uow: UoW) -> ServicioTemporadas:
    """Servicio de temporadas sobre la unidad de trabajo de la petición."""
    return ServicioTemporadas(uow)


def servicio_personal(uow: UoW, request: Request) -> ServicioPersonal:
    """Gestión del personal sobre la unidad de trabajo de la petición."""
    return ServicioPersonal(uow, request.app.state.cifrador)


def servicio_privacidad(uow: UoW, bib: Annotated[Biblioteca, Depends(biblioteca)]) -> ServicioPrivacidad:
    """Servicio de protección de datos sobre la unidad de trabajo de la petición."""
    return ServicioPrivacidad(uow, bib)


Bib = Annotated[Biblioteca, Depends(biblioteca)]
Privacidad = Annotated[ServicioPrivacidad, Depends(servicio_privacidad)]
Importacion = Annotated[ServicioImportacion, Depends(servicio_importacion)]
Actividades = Annotated[ServicioActividades, Depends(servicio_actividades)]
Temporadas = Annotated[ServicioTemporadas, Depends(servicio_temporadas)]
Cuentas = Annotated[ServicioCuentas, Depends(servicio_cuentas)]
Personal = Annotated[ServicioPersonal, Depends(servicio_personal)]
Avisos = Annotated[ServicioAvisos, Depends(servicio_avisos)]


def cuenta_opcional(
    cuentas: Cuentas, request: Request, token: Annotated[str | None, Depends(_esquema_oauth)]
) -> Cuenta | None:
    """Cuenta del token, o None si la petición no trae token.

    Raises:
        ErrorApi: 401 si trae un token no válido, caducado, de una cuenta desactivada o de
            una sesión cerrada.
    """
    if token is None:
        return None
    datos = leer_token(token, request.app.state.ajustes.jwt_secreto.get_secret_value())
    try:
        cuenta = cuentas.obtener(datos[0]) if datos is not None else None
    except NoEncontrado:
        cuenta = None
    # Versión distinta: la contraseña cambió después de emitir el token (sesión cerrada).
    if datos is None or cuenta is None or not cuenta.activa or cuenta.version_sesion != datos[1]:
        raise no_autenticado("La sesión no es válida o ha caducado")
    anotar_cuenta(request, cuenta)
    return cuenta


def cuenta_de_sesion(cuenta: Annotated[Cuenta | None, Depends(cuenta_opcional)]) -> Cuenta:
    """Cuenta de la petición, aunque tenga la contraseña provisional (solo para ver la sesión y cambiarla).

    Raises:
        ErrorApi: 401 si no hay sesión.
    """
    if cuenta is None:
        raise no_autenticado()
    return cuenta


def cuenta_actual(cuenta: Annotated[Cuenta, Depends(cuenta_de_sesion)]) -> Cuenta:
    """Cuenta de la petición; obligatoria y con su contraseña definitiva.

    Raises:
        ErrorApi: 401 si no hay sesión; 403 (CAMBIAR_CONTRASENA) si debe cambiar la contraseña provisional.
    """
    if cuenta.debe_cambiar_contrasena:
        raise ErrorApi(403, "CAMBIAR_CONTRASENA", "Cambia tu contraseña provisional antes de seguir")
    return cuenta


def bibliotecario(cuenta: Annotated[Cuenta, Depends(cuenta_actual)]) -> Cuenta:
    """Cuenta del personal (bibliotecario o administrador); cualquier otra recibe 403.

    Raises:
        ErrorApi: 401 sin sesión, 403 si no es del personal.
    """
    if not cuenta.es_personal:
        raise prohibido("Solo el personal de la biblioteca puede hacer esto")
    return cuenta


def administrador(cuenta: Annotated[Cuenta, Depends(cuenta_actual)]) -> Cuenta:
    """Cuenta de administrador; cualquier otra recibe 403.

    Raises:
        ErrorApi: 401 sin sesión, 403 si no es administrador.
    """
    if cuenta.rol is not Rol.ADMINISTRADOR:
        raise prohibido("Solo un administrador puede gestionar al personal")
    return cuenta


CuentaOpcional = Annotated[Cuenta | None, Depends(cuenta_opcional)]
CuentaSesion = Annotated[Cuenta, Depends(cuenta_de_sesion)]
CuentaActual = Annotated[Cuenta, Depends(cuenta_actual)]
Bibliotecario = Annotated[Cuenta, Depends(bibliotecario)]
Administrador = Annotated[Cuenta, Depends(administrador)]


def exigir_propio(cuenta: Cuenta, socio: Socio) -> None:
    """Un socio solo opera sobre lo suyo; el personal, sobre todo.

    Args:
        cuenta: Cuenta de la petición.
        socio: Socio dueño de lo que se pide.

    Raises:
        ErrorApi: 403 si la cuenta es de otro socio.
    """
    if not cuenta.es_personal and not cuenta.es_de(socio):
        raise prohibido("Solo puedes acceder a tus propios datos")


def limite_publico(request: Request, cuenta: CuentaOpcional) -> None:
    """Aplica el límite de peticiones a quien consulta sin sesión (quiosco, web pública).

    Raises:
        ErrorApi: 429 si la IP supera el límite por minuto.
    """
    if cuenta is not None:
        return
    ip = request.client.host if request.client else "desconocida"
    permitida, espera = request.app.state.limitador.permitir(ip)
    if not permitida:
        raise ErrorApi(
            429,
            "DEMASIADAS_PETICIONES",
            "Demasiadas consultas seguidas; espera un momento",
            {"Retry-After": str(espera)},
        )


LimitePublico = Depends(limite_publico)
