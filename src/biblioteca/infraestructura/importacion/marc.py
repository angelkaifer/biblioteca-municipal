"""Lectura de registros MARC 21 (MARCXML e ISO 2709) y su traducción a fichas importadas.

- ``RegistroMarc`` es una vista mínima de un registro: cabecera y campos con sus subcampos.
- ``leer_marcxml`` y ``leer_iso2709`` recorren un fichero registro a registro (no lo cargan
  entero: los catálogos completos ocupan cientos de MB). El XML se lee con defusedxml.
- ``ficha_desde_marc`` traduce un registro a ``FichaImportada`` con los campos habituales de
  la BNE y de las bibliotecas españolas (MARC 21 bibliográfico). Las copias salen del campo
  local que diga el perfil.
"""

from __future__ import annotations

import gzip
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, cast

from defusedxml.ElementTree import iterparse

from ...aplicacion.importacion import CopiaImportada, FichaImportada, PerfilImportacion, RegistroRechazado
from ...dominio.idiomas import IDIOMAS
from ...dominio.obras import RolAutoria

# Códigos MARC de idioma (ISO 639-2/B y /T) de los idiomas que admite el catálogo.
IDIOMAS_MARC = {
    "spa": "es",
    "cat": "ca",
    "glg": "gl",
    "baq": "eu",
    "eus": "eu",
    "eng": "en",
    "fre": "fr",
    "fra": "fr",
    "ger": "de",
    "deu": "de",
    "ita": "it",
    "por": "pt",
    "ara": "ar",
    "chi": "zh",
    "zho": "zh",
    "rum": "ro",
    "ron": "ro",
    "rus": "ru",
    "ukr": "uk",
    "pol": "pl",
    "dut": "nl",
    "nld": "nl",
    "jpn": "ja",
    "lat": "la",
    "gre": "el",
    "ell": "el",
}
assert set(IDIOMAS_MARC.values()) <= set(IDIOMAS), "Cada idioma MARC tiene que ser uno del catálogo"

# Rol de una persona: códigos de relación MARC ($4) y términos habituales en español o inglés ($e).
ROLES_CODIGO = {
    "aut": RolAutoria.AUTOR,
    "trl": RolAutoria.TRADUCTOR,
    "ill": RolAutoria.ILUSTRADOR,
    "drt": RolAutoria.DIRECTOR,
    "prf": RolAutoria.INTERPRETE,
    "act": RolAutoria.INTERPRETE,
}
ROLES_TERMINO = (
    ("trad", RolAutoria.TRADUCTOR),
    ("transl", RolAutoria.TRADUCTOR),
    ("il", RolAutoria.ILUSTRADOR),
    ("dir", RolAutoria.DIRECTOR),
    ("int", RolAutoria.INTERPRETE),
    ("act", RolAutoria.INTERPRETE),
)
# Roles que no son de autoría de la obra (prologuista, editor literario...): se omiten.
ROLES_OMITIDOS = ("pr", "ed", "coord", "comp", "sel", "notas", "introd")

PUNTUACION_FINAL = " /:;,.=+"


@dataclass
class RegistroMarc:
    """Registro MARC: cabecera (leader) y campos.

    Attributes:
        cabecera: Los 24 caracteres del leader.
        control: Campos de control (001-009): etiqueta -> valor.
        datos: Campos de datos en orden: (etiqueta, indicadores, [(subcampo, valor)]).
    """

    cabecera: str = ""
    control: dict[str, str] = field(default_factory=dict)
    datos: list[tuple[str, str, list[tuple[str, str]]]] = field(default_factory=list)

    def campos(self, *etiquetas: str) -> Iterator[tuple[str, list[tuple[str, str]]]]:
        """(indicadores, subcampos) de cada campo con esas etiquetas, en orden."""
        for etiqueta, indicadores, subcampos in self.datos:
            if etiqueta in etiquetas:
                yield indicadores, subcampos

    def primero(self, etiqueta: str, codigo: str) -> str | None:
        """Primer valor del subcampo en el primer campo que lo tenga."""
        for _, subcampos in self.campos(etiqueta):
            for c, valor in subcampos:
                if c == codigo and valor.strip():
                    return valor.strip()
        return None


# ============================================================ Formatos
def _abrir(ruta: Path) -> IO[bytes]:
    """Abre el fichero, descomprimiendo si es .gz."""
    # GzipFile es un fichero binario más, aunque los tipos de la biblioteca estándar no lo digan así.
    return cast(IO[bytes], gzip.open(ruta, "rb")) if ruta.suffix.lower() == ".gz" else open(ruta, "rb")


def _local(etiqueta: str) -> str:
    """Nombre sin espacio de nombres: "{http://www.loc.gov/MARC21/slim}record" -> "record"."""
    return etiqueta.rsplit("}", 1)[-1]


def leer_marcxml(fuente: IO[bytes]) -> Iterator[RegistroMarc]:
    """Recorre un MARCXML (una colección o un registro suelto, con o sin espacio de nombres).

    Args:
        fuente: Fichero binario abierto.

    Yields:
        Cada registro.
    """
    raiz = None
    for evento, elemento in iterparse(fuente, events=("start", "end")):
        if evento == "start":
            raiz = elemento if raiz is None else raiz
            continue
        if _local(elemento.tag) != "record":
            continue
        registro = RegistroMarc()
        for hijo in elemento:
            nombre = _local(hijo.tag)
            if nombre == "leader":
                registro.cabecera = hijo.text or ""
            elif nombre == "controlfield":
                registro.control[hijo.get("tag", "")] = hijo.text or ""
            elif nombre == "datafield":
                subcampos = [(s.get("code", ""), s.text or "") for s in hijo if _local(s.tag) == "subfield"]
                registro.datos.append(
                    (hijo.get("tag", ""), (hijo.get("ind1") or " ") + (hijo.get("ind2") or " "), subcampos)
                )
        # Libera memoria: el fichero puede tener millones de registros (también los <record> ya vacíos de la raíz).
        elemento.clear()
        if raiz is not None and raiz is not elemento:
            raiz.clear()
        if registro.cabecera or registro.datos:  # El <record> de una respuesta SRU envuelve el MARC: se salta.
            yield registro


FIN_REGISTRO, FIN_CAMPO, SUBCAMPO = b"\x1d", b"\x1e", b"\x1f"


def leer_iso2709(fuente: IO[bytes]) -> Iterator[RegistroMarc]:
    """Recorre un fichero MARC binario (ISO 2709, .mrc) en UTF-8.

    Args:
        fuente: Fichero binario abierto.

    Yields:
        Cada registro.

    Raises:
        ValueError: Si un registro está mal formado o no está en UTF-8 (MARC-8 no se admite).
    """
    while True:
        cabecera = fuente.read(24)
        if not cabecera.strip():
            return
        if len(cabecera) < 24 or not cabecera[:5].isdigit():
            raise ValueError("Fichero ISO 2709 mal formado: cabecera de registro no válida")
        longitud = int(cabecera[:5])
        cuerpo = fuente.read(longitud - 24)
        if cabecera[9:10] != b"a":
            raise ValueError("Solo se admiten ficheros MARC en UTF-8 (posición 9 de la cabecera = a)")
        base = int(cabecera[12:17]) - 24
        directorio = cuerpo[: base - 1]  # Termina con un fin de campo.
        registro = RegistroMarc(cabecera=cabecera.decode("ascii", "replace"))
        for i in range(0, len(directorio), 12):
            entrada = directorio[i : i + 12]
            etiqueta = entrada[:3].decode("ascii")
            largo, inicio = int(entrada[3:7]), int(entrada[7:12])
            datos = cuerpo[base + inicio : base + inicio + largo].rstrip(FIN_CAMPO + FIN_REGISTRO)
            if etiqueta < "010":
                registro.control[etiqueta] = datos.decode("utf-8", "replace")
                continue
            indicadores, *partes = datos.split(SUBCAMPO)
            registro.datos.append(
                (
                    etiqueta,
                    indicadores.decode("utf-8", "replace").ljust(2)[:2],
                    [(p[:1].decode("ascii", "replace"), p[1:].decode("utf-8", "replace")) for p in partes if p],
                )
            )
        yield registro


FORMATOS = ("marcxml", "iso2709")


def _formato_de(ruta: Path) -> str:
    """Formato por la extensión (.xml, .mrc...) o, si no la dice, por el primer carácter ("<" = XML)."""
    sufijos = [s.lower() for s in ruta.suffixes if s.lower() != ".gz"]
    ultimo = sufijos[-1] if sufijos else ""
    if ultimo in (".xml", ".marcxml"):
        return "marcxml"
    if ultimo in (".mrc", ".iso", ".marc"):
        return "iso2709"
    with _abrir(ruta) as fuente:
        inicio = fuente.read(64).lstrip(b"\xef\xbb\xbf \t\r\n")
    return "marcxml" if inicio.startswith(b"<") else "iso2709" if inicio[:5].isdigit() else ""


def leer_fichero(ruta: Path, formato: str = "auto") -> Iterator[RegistroMarc]:
    """Recorre un fichero MARC, eligiendo el formato por la extensión o el contenido si no se indica.

    Args:
        ruta: Fichero (.xml, .marcxml, .mrc, .iso; también comprimido en .gz).
        formato: "marcxml", "iso2709" o "auto".

    Yields:
        Cada registro.

    Raises:
        ValueError: Si el formato no se reconoce.
    """
    if formato == "auto":
        formato = _formato_de(ruta)
    lectores = {"marcxml": leer_marcxml, "iso2709": leer_iso2709}
    if formato not in lectores:
        raise ValueError("Formato no reconocido: usa --formato marcxml o iso2709")
    with _abrir(ruta) as fuente:
        yield from lectores[formato](fuente)


# ============================================================ Traducción
def _limpio(texto: str | None) -> str | None:
    """Quita la puntuación ISBD del final ("Título /" -> "Título") y los corchetes de datos supuestos."""
    if texto is None:
        return None
    limpio = texto.strip().rstrip(PUNTUACION_FINAL).strip().strip("[]").strip()
    return limpio or None


def _anio(registro: RegistroMarc) -> int | None:
    for etiqueta in ("264", "260"):
        fecha = registro.primero(etiqueta, "c")
        if fecha and (encontrado := re.search(r"(1[4-9]|20)\d\d", fecha)):
            return int(encontrado.group())
    fijo = registro.control.get("008", "")
    return int(fijo[7:11]) if fijo[7:11].isdigit() else None


def _paginas(registro: RegistroMarc) -> int | None:
    extension = registro.primero("300", "a") or ""
    numeros = [int(n) for n in re.findall(r"(\d+)\s*(?:p\b|pp\b|pág|págs|pages)", extension)]
    return max(numeros) if numeros and max(numeros) > 0 else None


def _idioma(registro: RegistroMarc) -> str | None:
    codigo = (registro.primero("041", "a") or registro.control.get("008", "")[35:38]).strip().lower()[:3]
    return IDIOMAS_MARC.get(codigo)


def _isbn(registro: RegistroMarc) -> str | None:
    for _, subcampos in registro.campos("020"):
        for codigo, valor in subcampos:
            if codigo == "a" and (encontrado := re.match(r"[\d\-\s]{9,17}[\dXx]", valor.strip())):
                return re.sub(r"[\s-]", "", encontrado.group()).upper()
    return None


def _rol(subcampos: list[tuple[str, str]]) -> RolAutoria | None:
    """Rol de un 100/700: por el código $4, por el término $e, o autor si no dice nada."""
    for codigo, valor in subcampos:
        if codigo == "4" and valor.strip().lower() in ROLES_CODIGO:
            return ROLES_CODIGO[valor.strip().lower()]
    terminos = [v.strip().lower().rstrip(".") for c, v in subcampos if c == "e"]
    for termino in terminos:
        for inicio, rol in ROLES_TERMINO:
            if termino.startswith(inicio):
                return rol
        if termino.startswith(ROLES_OMITIDOS):
            return None
    return RolAutoria.AUTOR


def _contribuciones(registro: RegistroMarc) -> tuple[tuple[str, RolAutoria], ...]:
    resultado: list[tuple[str, RolAutoria]] = []
    for _, subcampos in registro.campos("100", "700"):
        nombre = _limpio(next((v for c, v in subcampos if c == "a"), None))
        rol = _rol(subcampos)
        if nombre and rol is not None and (nombre, rol) not in resultado:
            resultado.append((nombre, rol))
    return tuple(resultado)


def _materias(registro: RegistroMarc) -> tuple[str, ...]:
    materias: list[str] = []
    for _, subcampos in registro.campos("650", "600", "610", "651", "655"):
        valor = _limpio(next((v for c, v in subcampos if c == "a"), None))
        if valor and valor.casefold() not in (m.casefold() for m in materias):
            materias.append(valor)
    return tuple(materias)


def _copias(registro: RegistroMarc, perfil: PerfilImportacion) -> tuple[CopiaImportada, ...]:
    if perfil.campo_copias is None:
        return ()
    copias = []
    for _, subcampos in registro.campos(perfil.campo_copias):
        valores = dict(reversed(subcampos))  # El primero de cada subcampo gana.

        def de(codigo: str | None) -> str | None:
            valor = valores.get(codigo, "").strip() if codigo else ""
            return valor or None

        codigo = de(perfil.subcampo_codigo)
        if codigo:
            copias.append(
                CopiaImportada(
                    codigo, de(perfil.subcampo_signatura), de(perfil.subcampo_ubicacion), de(perfil.subcampo_biblioteca)
                )
            )
    return tuple(copias)


def _tipo(cabecera: str) -> str | None:
    """ "libro" para textos monográficos; None para el resto (seriadas, vídeo, música...)."""
    if len(cabecera) >= 8 and cabecera[6] in "at" and cabecera[7] in "acdm":
        return "libro"
    return None


TIPOS_RECHAZADOS = {
    "s": "Publicación seriada (revistas): aún no se importa",
    "g": "Vídeo: aún no se importa",
    "j": "Música grabada: no está en el catálogo",
    "i": "Grabación no musical: no está en el catálogo",
    "c": "Partitura: no está en el catálogo",
    "e": "Mapa: no está en el catálogo",
}


def ficha_desde_marc(
    registro: RegistroMarc, perfil: PerfilImportacion = PerfilImportacion(), prefijo: str = ""
) -> FichaImportada | RegistroRechazado:
    """Traduce un registro MARC 21 bibliográfico.

    Args:
        registro: Registro leído.
        perfil: Dónde vienen las copias.
        prefijo: Antes del número de registro en el origen (p. ej. "bne:").

    Returns:
        La ficha, o el registro rechazado con su motivo.
    """
    origen = prefijo + (registro.control.get("001", "").strip() or "?")
    titulo = _limpio(registro.primero("245", "a"))
    if not titulo:
        return RegistroRechazado(origen, "Sin título")
    if _tipo(registro.cabecera) is None:
        clave = registro.cabecera[7:8] if registro.cabecera[6:7] in "at" else registro.cabecera[6:7]
        return RegistroRechazado(
            origen, TIPOS_RECHAZADOS.get(clave, "Tipo de documento que no está en el catálogo"), titulo
        )
    editorial = _limpio(registro.primero("264", "b") or registro.primero("260", "b"))
    return FichaImportada(
        origen=origen,
        titulo=titulo,
        subtitulo=_limpio(registro.primero("245", "b")),
        anio=_anio(registro),
        isbn=_isbn(registro),
        paginas=_paginas(registro),
        editorial=editorial,
        idioma=_idioma(registro),
        contribuciones=_contribuciones(registro),
        materias=_materias(registro),
        copias=_copias(registro, perfil),
    )


def fichas_de_fichero(
    ruta: Path, perfil: PerfilImportacion, formato: str = "auto", prefijo: str = ""
) -> Iterator[FichaImportada | RegistroRechazado]:
    """Fichas de todos los registros de un fichero MARC.

    Args:
        ruta: Fichero.
        perfil: Dónde vienen las copias.
        formato: "marcxml", "iso2709" o "auto".
        prefijo: Antes del número de registro en los informes.

    Yields:
        Cada ficha o registro rechazado.
    """
    for registro in leer_fichero(ruta, formato):
        yield ficha_desde_marc(registro, perfil, prefijo)
