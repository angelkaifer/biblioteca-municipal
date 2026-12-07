"""Traducción de errores a respuestas HTTP con formato Problem Details (RFC 9457).

Cada respuesta de error lleva ``codigo``: un texto estable para que el cliente decida
qué hacer sin leer el mensaje, que es para personas.

| Error                                   | HTTP | codigo           |
|-----------------------------------------|------|------------------|
| NoEncontrado                            | 404  | NO_ENCONTRADO    |
| ReglaIncumplida                         | 409  | REGLA_INCUMPLIDA |
| Duplicado                               | 409  | DUPLICADO        |
| ValueError / TypeError del dominio      | 422  | DATO_INVALIDO    |
| JSON mal formado (Pydantic)             | 422  | DATO_INVALIDO    |
| Sin token o token no válido             | 401  | NO_AUTENTICADO   |
| Sin permiso                             | 403  | PROHIBIDO        |
| Demasiadas peticiones                   | 429  | DEMASIADAS_PETICIONES |
| FuenteNoDisponible (BNE, Open Library)  | 503  | FUENTE_NO_DISPONIBLE |
| IntegrityError (dos peticiones a la vez)| 409  | CONFLICTO        |
| Cualquier otro                          | 500  | ERROR_INTERNO    |
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..aplicacion.avisos import ErrorEnvio
from ..aplicacion.importacion import FuenteNoDisponible
from ..dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida

registro = logging.getLogger("biblioteca.api")

TIPO_MEDIO = "application/problem+json"


class ErrorApi(Exception):
    """Error propio de la capa HTTP (sesión, permisos, límite de peticiones).

    Args:
        estado: Código HTTP.
        codigo: Código estable para el cliente.
        detalle: Mensaje para personas.
        cabeceras: Cabeceras extra de la respuesta. Opcional.
    """

    def __init__(self, estado: int, codigo: str, detalle: str, cabeceras: dict[str, str] | None = None) -> None:
        super().__init__(detalle)
        self.estado = estado
        self.codigo = codigo
        self.detalle = detalle
        self.cabeceras = cabeceras


def no_autenticado(detalle: str = "Hace falta iniciar sesión") -> ErrorApi:
    """Error 401 con la cabecera que indica cómo autenticarse.

    Args:
        detalle: Mensaje.

    Returns:
        El error.
    """
    return ErrorApi(401, "NO_AUTENTICADO", detalle, {"WWW-Authenticate": "Bearer"})


def prohibido(detalle: str = "No tienes permiso para esta operación") -> ErrorApi:
    """Error 403.

    Args:
        detalle: Mensaje.

    Returns:
        El error.
    """
    return ErrorApi(403, "PROHIBIDO", detalle)


TITULOS = {
    400: "Petición incorrecta",
    401: "Sin autenticar",
    403: "Prohibido",
    404: "No encontrado",
    405: "Método no permitido",
    409: "Conflicto",
    422: "Datos no válidos",
    429: "Demasiadas peticiones",
    500: "Error interno",
    503: "Servicio no disponible",
}


def problema(
    request: Request, estado: int, codigo: str, detalle: str, cabeceras: dict[str, str] | None = None, **extra: Any
) -> JSONResponse:
    """Construye una respuesta de error Problem Details.

    Args:
        request: Petición que falló.
        estado: Código HTTP.
        codigo: Código estable.
        detalle: Mensaje para personas.
        cabeceras: Cabeceras extra. Opcional.
        **extra: Campos adicionales (p. ej. la lista de errores de validación).

    Returns:
        La respuesta JSON.
    """
    cuerpo = {
        "type": "about:blank",
        "title": TITULOS.get(estado, "Error"),
        "status": estado,
        "codigo": codigo,
        "detail": detalle,
        "instance": request.url.path,
        **extra,
    }
    return JSONResponse(cuerpo, status_code=estado, headers=cabeceras, media_type=TIPO_MEDIO)


def _campo(error: dict[str, Any]) -> str:
    """Nombre legible del campo de un error de Pydantic (sin "body")."""
    partes = [str(p) for p in error.get("loc", ()) if p not in ("body", "query", "path")]
    return ".".join(partes) or "petición"


def registrar_manejadores(app: FastAPI) -> None:
    """Registra en la app la traducción de cada error a su respuesta.

    Args:
        app: Aplicación FastAPI.
    """
    # Se registran de más concreto a más general; FastAPI elige por la clase del error.
    traducciones: tuple[tuple[type[Exception], int, str], ...] = (
        (ErrorEnvio, 502, "ENVIO_FALLIDO"),
        (FuenteNoDisponible, 503, "FUENTE_NO_DISPONIBLE"),
        (NoEncontrado, 404, "NO_ENCONTRADO"),
        (ReglaIncumplida, 409, "REGLA_INCUMPLIDA"),
        (Duplicado, 409, "DUPLICADO"),
        (ValueError, 422, "DATO_INVALIDO"),
        (TypeError, 422, "DATO_INVALIDO"),
    )
    for clase, estado, codigo in traducciones:
        app.add_exception_handler(clase, _manejador(estado, codigo))

    @app.exception_handler(ErrorApi)
    def _error_api(request: Request, error: ErrorApi) -> JSONResponse:
        return problema(request, error.estado, error.codigo, error.detalle, error.cabeceras)

    @app.exception_handler(RequestValidationError)
    def _validacion(request: Request, error: RequestValidationError) -> JSONResponse:
        errores = [{"campo": _campo(e), "mensaje": e.get("msg", "")} for e in error.errors()]
        detalle = "; ".join(f"{e['campo']}: {e['mensaje']}" for e in errores)
        return problema(request, 422, "DATO_INVALIDO", detalle, errores=errores)

    @app.exception_handler(ValidationError)
    def _validacion_interna(request: Request, error: ValidationError) -> JSONResponse:
        # Un esquema de salida que no valida es un fallo nuestro, no del cliente.
        registro.exception("Respuesta no válida en %s", request.url.path, exc_info=error)
        return problema(request, 500, "ERROR_INTERNO", "Error interno")

    @app.exception_handler(IntegrityError)
    def _integridad(request: Request, error: IntegrityError) -> JSONResponse:
        # La aplicación valida antes; esto solo pasa si dos peticiones chocan a la vez.
        registro.warning("Conflicto de integridad en %s: %s", request.url.path, error.orig)
        return problema(request, 409, "CONFLICTO", "Otra operación acaba de cambiar estos datos; repítela")

    @app.exception_handler(StarletteHTTPException)
    def _http(request: Request, error: StarletteHTTPException) -> JSONResponse:
        codigos = {404: "NO_ENCONTRADO", 405: "METODO_NO_PERMITIDO"}
        return problema(
            request,
            error.status_code,
            codigos.get(error.status_code, "ERROR_HTTP"),
            str(error.detail),
            getattr(error, "headers", None),
        )

    @app.exception_handler(Exception)
    def _inesperado(request: Request, error: Exception) -> JSONResponse:
        # El detalle técnico va al log, nunca al cliente.
        registro.exception("Error inesperado en %s", request.url.path, exc_info=error)
        return problema(request, 500, "ERROR_INTERNO", "Error interno")


def _manejador(estado: int, codigo: str):
    """Crea un manejador que responde con el mensaje del error de dominio."""

    def manejar(request: Request, error: Exception) -> JSONResponse:
        return problema(request, estado, codigo, str(error))

    return manejar
