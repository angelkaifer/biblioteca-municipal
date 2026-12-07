"""Registro de auditoría de la API: un apunte por cada petición que intenta cambiar algo.

Lo hace un middleware, así ningún endpoint tiene que acordarse: cualquier POST, PUT, PATCH o
DELETE bajo /api/v1 queda apuntado con la cuenta (si la hay), la ruta de la operación, sus
parámetros, el resultado HTTP y la IP. El cuerpo nunca se guarda: puede llevar contraseñas o
datos personales.

El apunte se escribe en su propia transacción después de responder: si la operación falló,
queda igualmente su intento (p. ej. un 403 o un 401 al entrar). Si el apunte no se puede
escribir, se registra el error y la respuesta no cambia.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from starlette.concurrency import run_in_threadpool

from ..dominio import limites
from ..dominio.auditoria import METODOS, ApunteAuditoria
from ..dominio.cuentas import Cuenta
from ..dominio.utilidades import ahora_utc
from ..infraestructura.sql import UnidadDeTrabajoSql
from .errores import registro

CLAVE_CUENTA = "cuenta_auditoria"


def anotar_cuenta(request: Request, cuenta: Cuenta) -> None:
    """Deja en la petición la cuenta que la hace, para el apunte de auditoría.

    Args:
        request: Petición en curso.
        cuenta: Cuenta de la sesión.
    """
    setattr(request.state, CLAVE_CUENTA, (cuenta.id, cuenta.rol))


def apunte_de(request: Request, estado: int, prefijo: str) -> ApunteAuditoria:
    """Apunte de una petición ya respondida.

    Args:
        request: Petición, ya enrutada (lleva la ruta y sus parámetros).
        estado: Código HTTP de la respuesta.
        prefijo: Prefijo de la API (la ruta del enrutador puede venir sin él).

    Returns:
        El apunte.
    """
    ruta = getattr(request.scope.get("route"), "path", None) or request.url.path
    if not ruta.startswith(prefijo):
        ruta = prefijo + ruta
    objeto = ", ".join(f"{k}={v}" for k, v in sorted(request.path_params.items()))
    cuenta_id, rol = getattr(request.state, CLAVE_CUENTA, (None, None))
    ip = request.client.host if request.client else None
    return ApunteAuditoria(
        ahora_utc(),
        request.method,
        ruta[: limites.RUTA_AUDITORIA],
        objeto[: limites.OBJETO_AUDITORIA],
        estado,
        cuenta_id,
        rol,
        None if ip is None else ip[: limites.IP],
    )


def instalar_auditoria(app: FastAPI, prefijo: str) -> None:
    """Añade el middleware de auditoría a la aplicación.

    Args:
        app: Aplicación; usa ``app.state.motor``.
        prefijo: Prefijo de la API (solo se apuntan sus rutas, no la interfaz web).
    """

    def guardar(apunte: ApunteAuditoria) -> None:
        uow = UnidadDeTrabajoSql(app.state.motor)
        try:
            with uow:
                uow.auditoria.agregar(apunte)
        finally:
            uow.cerrar()

    @app.middleware("http")
    async def auditar(request: Request, siguiente: Callable[[Request], Awaitable[Response]]) -> Response:
        respuesta = await siguiente(request)
        if request.method in METODOS and request.url.path.startswith(prefijo):
            try:
                await run_in_threadpool(guardar, apunte_de(request, respuesta.status_code, prefijo))
            except Exception:  # El registro nunca tumba una respuesta que ya se dio.
                registro.exception(
                    "No se ha podido guardar el apunte de auditoría de %s %s", request.method, request.url.path
                )
        return respuesta
