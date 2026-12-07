"""Fichero de calendario (.ics, RFC 5545) de una actividad, para añadirla al móvil o al ordenador."""

from __future__ import annotations

from datetime import datetime, timezone

from ..dominio.actividades import Actividad

ANCHO_LINEA = 75  # Octetos por línea; las más largas se pliegan (RFC 5545, 3.1).


def _texto(valor: str) -> str:
    """Escapa un texto según RFC 5545 (3.3.11)."""
    for original, escapado in (("\\", "\\\\"), (";", "\\;"), (",", "\\,"), ("\r\n", "\\n"), ("\n", "\\n")):
        valor = valor.replace(original, escapado)
    return valor


def _instante(valor: datetime) -> str:
    return valor.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _plegar(linea: str) -> list[str]:
    """Parte una línea en trozos de 75 octetos como mucho, sin cortar caracteres UTF-8.

    Las líneas de continuación empiezan con un espacio, que también cuenta.
    """
    trozos: list[str] = []
    actual = ""
    for caracter in linea:
        prefijo = " " if trozos else ""
        if len((prefijo + actual + caracter).encode()) > ANCHO_LINEA:
            trozos.append(prefijo + actual)
            actual = caracter
        else:
            actual += caracter
    trozos.append((" " if trozos else "") + actual)
    return trozos


def ics(actividad: Actividad, *, biblioteca: str, dominio: str, enlace: str, ahora: datetime) -> str:
    """Genera el calendario de una actividad.

    Args:
        actividad: Actividad guardada.
        biblioteca: Nombre de la biblioteca (organizador y lugar).
        dominio: Dominio para el identificador único (p. ej. biblioteca.ejemplo.es).
        enlace: Dirección de la ficha.
        ahora: Instante de generación.

    Returns:
        El contenido del fichero, con saltos CRLF.
    """
    descripcion = actividad.descripcion or ""
    if actividad.cancelada:
        descripcion = f"CANCELADA: {actividad.motivo_cancelacion}\n\n{descripcion}".rstrip()
    lineas = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:-//{_texto(biblioteca)}//Actividades//ES",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:actividad-{actividad.id}@{dominio}",
        f"DTSTAMP:{_instante(ahora)}",
        f"DTSTART:{_instante(actividad.inicio)}",
        f"DTEND:{_instante(actividad.fin)}",
        f"SUMMARY:{_texto(actividad.titulo)}",
        f"LOCATION:{_texto(f'{actividad.lugar}, {biblioteca}')}",
        f"DESCRIPTION:{_texto(descripcion)}",
        f"CATEGORIES:{_texto(actividad.categoria)}",
        f"URL:{enlace}",
        f"STATUS:{'CANCELLED' if actividad.cancelada else 'CONFIRMED'}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "".join(trozo + "\r\n" for linea in lineas for trozo in _plegar(linea))
