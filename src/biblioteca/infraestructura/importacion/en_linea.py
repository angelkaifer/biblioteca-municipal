"""Consultas en línea por ISBN: catálogo de la BNE (SRU) y Open Library.

- Solo se llaman cuando alguien del personal pulsa «Rellenar desde ISBN»: una petición cada vez,
  con tiempo máximo y tamaño máximo de respuesta.
- Se identifican con un User-Agent que lleva el contacto de la biblioteca si se configura
  (BIBLIOTECA_CONTACTO_FUENTES); Open Library lo pide para subir su límite de 1 a 3 peticiones/s.
- Los fallos de red se convierten en FuenteNoDisponible: la pantalla lo dice y se sigue a mano.
"""

from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ...aplicacion.importacion import ConsultaIsbn, FichaImportada, FuenteNoDisponible, RegistroRechazado
from ...dominio.obras import RolAutoria
from .marc import ficha_desde_marc, leer_marcxml

BNE_SRU = "https://catalogo.bne.es/view/sru/34BNE_INST"
OPEN_LIBRARY = "https://openlibrary.org"
MAX_BYTES = 2_000_000


class ClienteHttp:
    """GET con tiempo máximo, tamaño máximo e identificación.

    Args:
        contacto: Email o web de la biblioteca para el User-Agent, o None.
        tiempo: Segundos máximos por petición.
    """

    def __init__(self, contacto: str | None = None, tiempo: float = 8.0) -> None:
        self.agente = f"biblioteca-municipal/1.0 ({contacto})" if contacto else "biblioteca-municipal/1.0"
        self.tiempo = tiempo

    def obtener(self, url: str) -> bytes | None:
        """Cuerpo de la respuesta, o None si es 404.

        Raises:
            FuenteNoDisponible: Si no hay red, tarda demasiado, responde con error o es demasiado grande.
        """
        peticion = urllib.request.Request(url, headers={"User-Agent": self.agente})
        try:
            with urllib.request.urlopen(peticion, timeout=self.tiempo) as respuesta:  # noqa: S310 (solo https fijas)
                cuerpo = respuesta.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise FuenteNoDisponible(f"respondió {error.code}") from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise FuenteNoDisponible("no responde") from error
        if len(cuerpo) > MAX_BYTES:
            raise FuenteNoDisponible("respuesta demasiado grande")
        return cuerpo


class ConsultaBne(ConsultaIsbn):
    """Catálogo de la Biblioteca Nacional de España por SRU (registros MARCXML).

    Args:
        cliente: Cliente HTTP.
        base: Dirección del servicio SRU.
    """

    nombre = "BNE"

    def __init__(self, cliente: Any, base: str = BNE_SRU) -> None:
        self._cliente, self._base = cliente, base

    def buscar(self, isbn: str) -> FichaImportada | None:
        """Ver ConsultaIsbn.buscar."""
        parametros = {
            "version": "1.2",
            "operation": "searchRetrieve",
            "recordSchema": "marcxml",
            "maximumRecords": "1",
            "query": f"alma.isbn={re.sub(r'[^0-9Xx]', '', isbn)}",
        }
        cuerpo = self._cliente.obtener(f"{self._base}?{urllib.parse.urlencode(parametros)}")
        if cuerpo is None:
            return None
        for registro in leer_marcxml(io.BytesIO(cuerpo)):
            ficha = ficha_desde_marc(registro, prefijo="bne:")
            return None if isinstance(ficha, RegistroRechazado) else ficha
        return None


class ConsultaOpenLibrary(ConsultaIsbn):
    """Open Library (Internet Archive), API de libros en JSON.

    Args:
        cliente: Cliente HTTP.
        base: Dirección de Open Library.
    """

    nombre = "Open Library"

    def __init__(self, cliente: Any, base: str = OPEN_LIBRARY) -> None:
        self._cliente, self._base = cliente, base

    def buscar(self, isbn: str) -> FichaImportada | None:
        """Ver ConsultaIsbn.buscar."""
        limpio = re.sub(r"[^0-9Xx]", "", isbn)
        cuerpo = self._cliente.obtener(f"{self._base}/api/books?bibkeys=ISBN:{limpio}&format=json&jscmd=data")
        if cuerpo is None:
            return None
        try:
            datos = json.loads(cuerpo).get(f"ISBN:{limpio}")
        except (ValueError, AttributeError) as error:
            raise FuenteNoDisponible("respuesta no válida") from error
        if not isinstance(datos, dict) or not datos.get("title"):
            return None
        anio = re.search(r"(1[4-9]|20)\d\d", str(datos.get("publish_date", "")))
        paginas = datos.get("number_of_pages")

        def nombres(clave: str) -> list[str]:
            return [str(x["name"]).strip() for x in datos.get(clave, []) if isinstance(x, dict) and x.get("name")]

        return FichaImportada(
            origen=f"openlibrary:{limpio}",
            titulo=str(datos["title"]).strip(),
            subtitulo=str(datos["subtitle"]).strip() if datos.get("subtitle") else None,
            anio=int(anio.group()) if anio else None,
            isbn=limpio,
            paginas=paginas if isinstance(paginas, int) and paginas > 0 else None,
            editorial=next(iter(nombres("publishers")), None),
            contribuciones=tuple((n, RolAutoria.AUTOR) for n in nombres("authors")),
            materias=tuple(nombres("subjects")[:10]),
        )


FUENTES = {"bne": ConsultaBne, "openlibrary": ConsultaOpenLibrary}


def consultas_configuradas(nombres: str, contacto: str | None = None, tiempo: float = 8.0) -> list[ConsultaIsbn]:
    """Consultas por ISBN a partir de la configuración ("bne,openlibrary"; vacío = ninguna).

    Args:
        nombres: Fuentes separadas por comas, en orden de preferencia.
        contacto: Contacto para el User-Agent, o None.
        tiempo: Segundos máximos por petición.

    Returns:
        Las consultas.

    Raises:
        ValueError: Si alguna fuente no existe.
    """
    cliente = ClienteHttp(contacto, tiempo)
    elegidas = [n.strip().lower() for n in nombres.split(",") if n.strip()]
    desconocidas = [n for n in elegidas if n not in FUENTES]
    if desconocidas:
        raise ValueError(f"Fuentes desconocidas: {', '.join(desconocidas)} (hay: {', '.join(FUENTES)})")
    return [FUENTES[n](cliente) for n in elegidas]
