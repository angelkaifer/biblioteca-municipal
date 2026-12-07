"""Lectura de MARC 21 (MARCXML e ISO 2709), traducción a fichas y perfiles de importación."""

from __future__ import annotations

import gzip
import io
import json
from pathlib import Path

import pytest

from biblioteca.aplicacion.importacion import CopiaImportada, FichaImportada, PerfilImportacion, RegistroRechazado
from biblioteca.dominio.identificadores import isbn_de
from biblioteca.dominio.obras import RolAutoria
from biblioteca.infraestructura.importacion.marc import (
    RegistroMarc,
    ficha_desde_marc,
    fichas_de_fichero,
    leer_fichero,
    leer_iso2709,
    leer_marcxml,
)
from biblioteca.infraestructura.importacion.perfiles import perfil_desde_json

MUESTRA = Path(__file__).parent / "datos" / "importacion" / "muestra.xml"
PERFIL = PerfilImportacion(
    nombre="Red de prueba",
    campo_copias="949",
    subcampo_signatura="b",
    subcampo_ubicacion="c",
    subcampo_biblioteca="d",
    bibliotecas=frozenset({"Central"}),
    secciones={"Narrativa adultos": "N"},
)


def a_iso2709(registro: RegistroMarc) -> bytes:
    """Escribe un registro en ISO 2709 (UTF-8), como lo haría un sistema de biblioteca."""
    campos = [(etiqueta, valor.encode() + b"\x1e") for etiqueta, valor in registro.control.items()]
    for etiqueta, indicadores, subcampos in registro.datos:
        cuerpo = indicadores.encode() + b"".join(b"\x1f" + c.encode() + v.encode() for c, v in subcampos)
        campos.append((etiqueta, cuerpo + b"\x1e"))
    directorio, datos = b"", b""
    for etiqueta, cuerpo in campos:
        directorio += etiqueta.encode() + f"{len(cuerpo):04d}{len(datos):05d}".encode()
        datos += cuerpo
    directorio += b"\x1e"
    base = 24 + len(directorio)
    total = base + len(datos) + 1
    cabecera = f"{total:05d}" + registro.cabecera[5:9] + "a22" + f"{base:05d}" + registro.cabecera[17:24]
    return cabecera.encode() + directorio + datos + b"\x1d"


def registros() -> list[RegistroMarc]:
    with MUESTRA.open("rb") as fuente:
        return list(leer_marcxml(fuente))


# ------------------------------------------------------------ lectura


def test_marcxml_lee_los_seis_registros_de_la_muestra():
    leidos = registros()
    assert [r.control.get("001") for r in leidos] == ["rec1", "rec2", "rec3", "rec4", "rec5", "rec6"]
    assert leidos[0].cabecera == "00000nam a2200000 i 4500"
    assert leidos[0].primero("245", "a") == "Don Quijote de la Mancha /"


def test_ficha_completa_con_puntuacion_isbd_limpia():
    ficha = ficha_desde_marc(registros()[0], PERFIL, prefijo="red:")
    assert ficha == FichaImportada(
        origen="red:rec1",
        titulo="Don Quijote de la Mancha",
        subtitulo="edición de Francisco Rico",
        anio=2015,
        isbn="9788437604947",
        paginas=1376,
        editorial="Cátedra",
        idioma="es",
        # El editor literario ("ed. lit.") no es autoría; la materia repetida en minúsculas sale una vez.
        contribuciones=(("Cervantes Saavedra, Miguel de", RolAutoria.AUTOR),),
        materias=("Novela española",),
        copias=(
            CopiaImportada("BC001", "N CER don", "Narrativa adultos", "Central"),
            CopiaImportada("BC002", "I CER don", "Infantil", "Central"),
            CopiaImportada("BC003", None, "Narrativa adultos", "Sucursal Norte"),
        ),
    )


def test_ficha_con_260_isbn10_roles_por_codigo_y_paginas_en_ingles():
    ficha = ficha_desde_marc(registros()[1], PERFIL)
    assert (ficha.anio, ficha.isbn, ficha.paginas, ficha.editorial, ficha.idioma) == (
        1985,
        "0306406152",
        250,
        "Plenum Press",
        "en",
    )
    assert ficha.contribuciones == (("Smith, John", RolAutoria.AUTOR), ("Pérez, Ana", RolAutoria.TRADUCTOR))


def test_registros_que_no_son_libros_o_sin_titulo_se_rechazan_con_motivo():
    leidos = registros()
    assert ficha_desde_marc(leidos[3]) == RegistroRechazado(
        "rec4", "Publicación seriada (revistas): aún no se importa", "Revista de prueba"
    )
    assert ficha_desde_marc(leidos[5]) == RegistroRechazado("rec6", "Sin título")


def test_sin_perfil_de_copias_no_hay_copias():
    assert ficha_desde_marc(registros()[0]).copias == ()


@pytest.mark.parametrize(
    ("extension", "paginas"),
    [
        ("xii, 250 pages", 250),
        ("2 v. (350, 420 p.)", 420),
        ("315 págs.", 315),
        ("1 recurso en línea", None),
        ("0 p.", None),
    ],
)
def test_paginas_desde_la_extension(extension, paginas):
    registro = RegistroMarc(
        "00000nam a2200000 i 4500", {}, [("245", "10", [("a", "T")]), ("300", "  ", [("a", extension)])]
    )
    assert ficha_desde_marc(registro).paginas == paginas


def test_anio_del_008_si_no_hay_264_ni_260():
    registro = RegistroMarc(
        "00000nam a2200000 i 4500", {"008": "150101s1999    sp " + " " * 17 + "spa d"}, [("245", "10", [("a", "T")])]
    )
    assert ficha_desde_marc(registro).anio == 1999


def test_iso2709_da_lo_mismo_que_marcxml():
    leidos = registros()
    binario = b"".join(a_iso2709(r) for r in leidos)
    releidos = list(leer_iso2709(io.BytesIO(binario)))
    assert [ficha_desde_marc(r, PERFIL) for r in releidos] == [ficha_desde_marc(r, PERFIL) for r in leidos]


def test_iso2709_solo_en_utf8():
    binario = bytearray(a_iso2709(registros()[0]))
    binario[9] = ord(" ")  # MARC-8
    with pytest.raises(ValueError, match="UTF-8"):
        list(leer_iso2709(io.BytesIO(bytes(binario))))


def test_iso2709_mal_formado():
    with pytest.raises(ValueError, match="mal formado"):
        list(leer_iso2709(io.BytesIO(b"esto no es MARC en absoluto")))


def test_xml_con_entidades_se_rechaza_sin_expandirlas():
    bomba = (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
        b"<collection><record><leader>&b;</leader></record></collection>"
    )
    with pytest.raises(ValueError):  # defusedxml: EntitiesForbidden es un ValueError.
        list(leer_marcxml(io.BytesIO(bomba)))


def test_formato_por_extension_o_por_contenido_tambien_en_gz(tmp_path):
    xml_gz = tmp_path / "catalogo20261013.gz"  # Como lo publica Madrid: sin extensión dentro del .gz.
    xml_gz.write_bytes(gzip.compress(MUESTRA.read_bytes()))
    mrc = tmp_path / "catalogo.mrc"
    mrc.write_bytes(b"".join(a_iso2709(r) for r in registros()))
    sin_extension = tmp_path / "volcado"
    sin_extension.write_bytes(mrc.read_bytes())
    for ruta in (xml_gz, mrc, sin_extension):
        assert len(list(leer_fichero(ruta))) == 6, ruta
    assert len(list(fichas_de_fichero(MUESTRA, PERFIL))) == 6
    raro = tmp_path / "raro.txt"
    raro.write_text("hola")
    with pytest.raises(ValueError, match="Formato no reconocido"):
        list(leer_fichero(raro))


# ------------------------------------------------------------ ISBN y perfil


@pytest.mark.parametrize(
    ("entrada", "isbn13"),
    [
        ("84-376-0494-X", "9788437604947"),  # Control X (=10): 8·10+4·9+3·8+7·7+6·6+0·5+4·4+9·3+4·2+10 = 286 = 11·26.
        ("0-306-40615-2", "9780306406157"),
        ("978-84-376-0494-7", "9788437604947"),
    ],
)
def test_isbn10_se_convierte_a_13(entrada, isbn13):
    assert isbn_de(entrada).valor == isbn13


@pytest.mark.parametrize("entrada", ["84-376-0494-1", "123", "978-84-376-0494-0"])
def test_isbn_no_valido(entrada):
    with pytest.raises(ValueError):
        isbn_de(entrada)


def test_perfil_normaliza_ubicaciones_y_secciones():
    perfil = PerfilImportacion(secciones={" Narrativa Adultos ": "n"}, seccion_por_defecto="r")
    assert perfil.seccion_de(CopiaImportada("X", ubicacion="NARRATIVA adultos")) == "N"
    assert perfil.seccion_de(CopiaImportada("X", ubicacion="Otra")) == "R"
    assert perfil.codigos_de_seccion() == {"N", "R"}
    assert perfil.quiere(CopiaImportada("X", biblioteca="Cualquiera"))  # Sin filtro de bibliotecas.
    assert not PERFIL.quiere(CopiaImportada("X", biblioteca="Sucursal Norte"))


@pytest.mark.parametrize("datos", [{"campo_copias": "94"}, {"campo_copias": "abc"}, {"subcampo_codigo": "ab"}])
def test_perfil_no_valido(datos):
    with pytest.raises(ValueError):
        PerfilImportacion(**datos)


def test_perfil_desde_json(tmp_path):
    ruta = tmp_path / "perfil.json"
    ruta.write_text(
        json.dumps(
            {
                "_nota": "comentario",
                "nombre": "Red",
                "campo_copias": "949",
                "bibliotecas": ["Central"],
                "secciones": {"Infantil": "I"},
            }
        ),
        encoding="utf-8",
    )
    perfil = perfil_desde_json(ruta)
    assert (perfil.nombre, perfil.campo_copias, perfil.bibliotecas, dict(perfil.secciones)) == (
        "Red",
        "949",
        frozenset({"Central"}),
        {"infantil": "I"},
    )
    ruta.write_text('{"campo_copia": "949"}', encoding="utf-8")
    with pytest.raises(ValueError, match="campo_copia"):
        perfil_desde_json(ruta)
    ruta.write_text("{no es json", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON"):
        perfil_desde_json(ruta)


@pytest.mark.parametrize("ejemplo", sorted((Path(__file__).parent.parent / "docs" / "importacion").glob("*.json")))
def test_perfiles_de_ejemplo_son_validos(ejemplo):
    assert perfil_desde_json(ejemplo).nombre
