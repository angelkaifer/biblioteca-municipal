"""Interfaz web: ficheros fijos de ``biblioteca/web/`` servidos junto a la API, con cabeceras de seguridad.

- ``/app/``: vista del bibliotecario. ``/mi/``: portal del socio. ``/quiosco/``: catálogo público.
  ``/comun/``: piezas compartidas (cliente de la API, formatos, estilos).
- La interfaz es un cliente más de la API: no importa nada de Python ni toca la base de datos.
"""

from __future__ import annotations

from pathlib import Path
from typing import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

CARPETA_WEB = Path(__file__).resolve().parents[1] / "web"
SECCIONES = ("app", "mi", "quiosco", "comun")

# Solo scripts, estilos y datos del propio servidor: corta la inyección de código de terceros.
CSP_WEB = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
           "font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
CABECERAS_COMUNES = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def montar_web(app: FastAPI, carpeta: Path = CARPETA_WEB) -> None:
    """Sirve la interfaz y redirige la raíz a la vista del bibliotecario.

    Si la carpeta no existe (p. ej. una instalación solo de API), la raíz lleva a /docs.

    Args:
        app: Aplicación FastAPI.
        carpeta: Carpeta con app/, mi/, quiosco/ y comun/.
    """
    hay_web = all((carpeta / s).is_dir() for s in SECCIONES)
    if hay_web:
        for seccion in SECCIONES:
            app.mount(f"/{seccion}", StaticFiles(directory=carpeta / seccion, html=True), name=seccion)

    @app.get("/", include_in_schema=False)
    def raiz() -> RedirectResponse:
        """La raíz abre la interfaz (o la documentación si no está instalada)."""
        return RedirectResponse("/app/" if hay_web else "/docs")

    @app.middleware("http")
    async def cabeceras_de_seguridad(request: Request,
                                     siguiente: Callable[[Request], Awaitable[Response]]) -> Response:
        respuesta = await siguiente(request)
        for nombre, valor in CABECERAS_COMUNES.items():
            respuesta.headers.setdefault(nombre, valor)
        # /docs carga Swagger desde una CDN: la política estricta solo va en la interfaz propia.
        if request.url.path.startswith(tuple(f"/{s}" for s in SECCIONES)):
            respuesta.headers["Content-Security-Policy"] = CSP_WEB
            respuesta.headers["Cache-Control"] = "no-cache"  # Tras actualizar, el navegador no usa la versión vieja.
        return respuesta
