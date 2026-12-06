"""Creación de la aplicación FastAPI.

Arranque en local::

    uvicorn biblioteca.api.app:create_app --factory --reload

La raíz abre la interfaz del bibliotecario (/app/); el quiosco está en /quiosco/ y la
documentación interactiva en /docs. Antes hay que tener la base de datos al día
(``alembic upgrade head``) y la variable BIBLIOTECA_JWT_SECRETO definida.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine

from ..infraestructura.sql import crear_motor
from .ajustes import Ajustes
from .dependencias import PREFIJO
from .errores import registrar_manejadores
from .limitador import LimitadorIntentos, LimitadorPeticiones
from .rutas import auth, ejemplares, informes, obras, operacion, secciones, socios
from .seguridad import CifradorArgon2
from .web import montar_web


def create_app(ajustes: Ajustes | None = None, motor: Engine | None = None) -> FastAPI:
    """Crea la aplicación con sus rutas, manejadores de error y objetos compartidos.

    Args:
        ajustes: Configuración. Por defecto, la de las variables de entorno.
        motor: Motor de base de datos. Por defecto, uno nuevo con ``ajustes.database_url``
            (y se cierra al apagar la aplicación).

    Returns:
        La aplicación.

    Raises:
        pydantic.ValidationError: Si la configuración del entorno no es válida (p. ej. falta el secreto).
    """
    ajustes = ajustes or Ajustes()
    propio = motor is None
    motor = motor or crear_motor(ajustes.database_url, pool_pre_ping=True)

    @asynccontextmanager
    async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
        yield
        if propio:
            motor.dispose()  # Cierra las conexiones del pool al apagar.

    app = FastAPI(
        title=f"API de {ajustes.nombre}",
        version="1.0.0",
        description="Catálogo, socios, préstamos, reservas y pagos. Errores en formato Problem Details (RFC 9457).",
        lifespan=ciclo_de_vida,
    )
    app.state.ajustes = ajustes
    app.state.motor = motor
    app.state.cifrador = CifradorArgon2()
    app.state.limitador = LimitadorPeticiones(ajustes.limite_publico_por_minuto)
    app.state.intentos_cuenta = LimitadorIntentos(ajustes.intentos_por_cuenta)
    app.state.intentos_ip = LimitadorIntentos(ajustes.intentos_por_ip)

    if ajustes.lista_origenes_cors:  # Solo los orígenes indicados; nunca "*" con credenciales.
        app.add_middleware(CORSMiddleware, allow_origins=ajustes.lista_origenes_cors,
                           allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])

    registrar_manejadores(app)
    for router in (auth.router, obras.router, obras.materias, obras.vocabularios, secciones.router, ejemplares.router, socios.router,
                   operacion.prestamos, operacion.reservas, operacion.avisos, informes.informes, informes.salud):
        app.include_router(router, prefix=PREFIJO)
    montar_web(app)
    return app
