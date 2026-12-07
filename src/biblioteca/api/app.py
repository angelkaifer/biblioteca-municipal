"""Creación de la aplicación FastAPI.

Arranque en local::

    uvicorn biblioteca.api.app:create_app --factory --reload

La raíz abre la interfaz del bibliotecario (/app/); el quiosco está en /quiosco/ y la
documentación interactiva en /docs. Antes hay que tener la base de datos al día
(``alembic upgrade head``) y la variable BIBLIOTECA_JWT_SECRETO definida.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from importlib import metadata

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine

from ..aplicacion.avisos import CanalAviso
from ..aplicacion.importacion import ConsultaIsbn
from ..avisos.arranque import crear_canales
from ..dominio.notificaciones import Canal
from ..infraestructura.importacion.en_linea import consultas_configuradas
from ..infraestructura.sql import crear_motor
from .ajustes import Ajustes
from .auditoria import instalar_auditoria
from .cache import CacheTemporal
from .dependencias import PREFIJO
from .errores import registrar_manejadores
from .limitador import LimitadorIntentos, LimitadorPeticiones
from .rutas import (
    actividades,
    auditoria,
    auth,
    ejemplares,
    fidelidad,
    importacion,
    informes,
    mensajes,
    obras,
    operacion,
    personal,
    privacidad,
    secciones,
    socios,
    temporadas,
)
from .seguridad import CifradorArgon2
from .web import montar_web

SEGUNDOS_CATALOGO = 300  # El catálogo del quiosco se recalcula como mucho cada 5 minutos.


def create_app(
    ajustes: Ajustes | None = None,
    motor: Engine | None = None,
    canales: Mapping[Canal, CanalAviso] | None = None,
    consultas: Sequence[ConsultaIsbn] | None = None,
) -> FastAPI:
    """Crea la aplicación con sus rutas, manejadores de error y objetos compartidos.

    Args:
        ajustes: Configuración. Por defecto, la de las variables de entorno.
        motor: Motor de base de datos. Por defecto, uno nuevo con ``ajustes.database_url``
            (y se cierra al apagar la aplicación).
        canales: Canales de envío inmediato (código de acceso, correo de prueba). Por defecto,
            el email que digan los ajustes.
        consultas: Fuentes de «Rellenar desde ISBN». Por defecto, las de BIBLIOTECA_FUENTES_ISBN.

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
        version=metadata.version("biblioteca-municipal"),
        description="Catálogo, socios, préstamos, reservas y pagos. Errores en formato Problem Details (RFC 9457).",
        lifespan=ciclo_de_vida,
    )
    app.state.ajustes = ajustes
    app.state.motor = motor
    app.state.cifrador = CifradorArgon2()
    app.state.canales = dict(canales) if canales is not None else crear_canales(ajustes, push=False)
    app.state.consultas_isbn = (
        tuple(consultas)
        if consultas is not None
        else tuple(consultas_configuradas(ajustes.fuentes_isbn, ajustes.contacto_fuentes, ajustes.tiempo_fuentes))
    )
    app.state.limitador = LimitadorPeticiones(ajustes.limite_publico_por_minuto)
    app.state.intentos_cuenta = LimitadorIntentos(ajustes.intentos_por_cuenta)
    app.state.intentos_ip = LimitadorIntentos(ajustes.intentos_por_ip)
    app.state.cache_catalogo = CacheTemporal(SEGUNDOS_CATALOGO)

    if ajustes.lista_origenes_cors:  # Solo los orígenes indicados; nunca "*" con credenciales.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=ajustes.lista_origenes_cors,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type"],
        )

    registrar_manejadores(app)
    instalar_auditoria(app, PREFIJO)
    for router in (
        auth.router,
        obras.router,
        obras.materias,
        obras.vocabularios,
        obras.catalogo,
        secciones.router,
        ejemplares.router,
        socios.router,
        operacion.prestamos,
        operacion.reservas,
        operacion.avisos,
        mensajes.router,
        mensajes.push,
        mensajes.del_socio,
        informes.informes,
        informes.salud,
        fidelidad.router,
        actividades.router,
        actividades.del_socio,
        temporadas.router,
        temporadas.del_socio,
        importacion.router,
        privacidad.router,
        privacidad.del_socio,
        personal.router,
        auditoria.router,
    ):
        app.include_router(router, prefix=PREFIJO)
    montar_web(app)
    return app
