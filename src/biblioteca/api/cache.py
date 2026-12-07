"""Respuestas costosas calculadas como mucho una vez cada cierto tiempo y servidas con ETag."""

from __future__ import annotations

import hashlib
import threading
import time
from typing import Callable

from fastapi import Request, Response


class CacheTemporal:
    """Guarda un texto (p. ej. un JSON) y su ETag durante unos segundos.

    Varios quioscos que piden el catálogo a la vez lo calculan una sola vez; quien ya lo
    tiene recibe ``304 Not Modified``. La ETag solo depende del contenido: si no cambió
    nada, sigue siendo la misma aunque se vuelva a calcular.

    Args:
        segundos: Cuánto vale lo calculado. 0 = se calcula en cada petición.
        reloj: Reloj monotónico en segundos (para las pruebas).

    Raises:
        ValueError: Si ``segundos`` es negativo.
    """

    def __init__(self, segundos: float, reloj: Callable[[], float] = time.monotonic) -> None:
        if segundos < 0:
            raise ValueError("Los segundos de la caché no pueden ser negativos")
        self._segundos = segundos
        self._reloj = reloj
        self._cerrojo = threading.Lock()
        self._guardado: tuple[float, str, str] | None = None

    def obtener(self, calcular: Callable[[], str]) -> tuple[str, str]:
        """Devuelve el texto guardado o lo calcula si caducó.

        Args:
            calcular: Función que produce el texto.

        Returns:
            El texto y su ETag (entre comillas, como en la cabecera HTTP).
        """
        with self._cerrojo:
            ahora = self._reloj()
            if self._guardado is None or ahora - self._guardado[0] >= self._segundos:
                texto = calcular()
                etag = f'"{hashlib.sha256(texto.encode()).hexdigest()[:32]}"'
                self._guardado = (ahora, texto, etag)
            _, texto, etag = self._guardado
            return texto, etag


def respuesta_con_etag(request: Request, texto: str, etag: str) -> Response:
    """JSON con su ETag, o 304 sin cuerpo si quien pregunta ya tiene esa versión.

    Args:
        request: Petición (se mira ``If-None-Match``).
        texto: JSON ya serializado.
        etag: Su ETag.

    Returns:
        La respuesta. ``no-cache``: el navegador puede guardarla pero debe preguntar antes de usarla.
    """
    cabeceras = {"ETag": etag, "Cache-Control": "no-cache"}
    pedidas = {e.strip() for e in request.headers.get("if-none-match", "").split(",")}
    if etag in pedidas:
        return Response(status_code=304, headers=cabeceras)
    return Response(texto, media_type="application/json", headers=cabeceras)
