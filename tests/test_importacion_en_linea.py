"""Consultas por ISBN a la BNE (SRU) y a Open Library, con un cliente HTTP falso (sin red)."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from biblioteca.aplicacion.importacion import FuenteNoDisponible
from biblioteca.dominio.obras import RolAutoria
from biblioteca.infraestructura.importacion import en_linea
from biblioteca.infraestructura.importacion.en_linea import (
    ClienteHttp,
    ConsultaBne,
    ConsultaOpenLibrary,
    consultas_configuradas,
)

# Respuesta SRU 1.2 de un catálogo Alma (como el de la BNE): el MARCXML va dentro de recordData.
SRU = """<?xml version="1.0" encoding="UTF-8"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
  <version>1.2</version><numberOfRecords>1</numberOfRecords>
  <records><record>
    <recordSchema>marcxml</recordSchema><recordPacking>xml</recordPacking>
    <recordData>
      <record xmlns="http://www.loc.gov/MARC21/slim">
        <leader>00000cam a2200000 i 4500</leader>
        <controlfield tag="001">a1234567</controlfield>
        <controlfield tag="008">CAMPO_008</controlfield>
        <datafield tag="020" ind1=" " ind2=" "><subfield code="a">9788437604947</subfield></datafield>
        <datafield tag="100" ind1="1" ind2=" "><subfield code="a">Cervantes Saavedra, Miguel de</subfield></datafield>
        <datafield tag="245" ind1="1" ind2="0"><subfield code="a">Don Quijote de la Mancha /</subfield></datafield>
        <datafield tag="264" ind1=" " ind2="1"><subfield code="b">Cátedra,</subfield><subfield code="c">2015</subfield></datafield>
        <datafield tag="300" ind1=" " ind2=" "><subfield code="a">1376 p.</subfield></datafield>
      </record>
    </recordData>
    <recordPosition>1</recordPosition>
  </record></records>
</searchRetrieveResponse>""".replace("CAMPO_008", "150101s2015    sp ".ljust(35) + "spa d").encode()

SRU_VACIA = b"""<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/"><version>1.2</version>
<numberOfRecords>0</numberOfRecords></searchRetrieveResponse>"""

OPEN_LIBRARY = {
    "ISBN:9780306406157": {
        "title": "Mathematical tables",
        "subtitle": "a handbook",
        "publish_date": "March 1985",
        "number_of_pages": 250,
        "publishers": [{"name": "Plenum Press"}],
        "authors": [{"name": "John Smith"}],
        "subjects": [{"name": f"Tema {i}"} for i in range(12)],
    }
}


class Cliente:
    """Cliente HTTP falso: apunta las direcciones pedidas y responde lo que se le dé."""

    def __init__(self, respuesta: bytes | None) -> None:
        self.respuesta, self.urls = respuesta, []

    def obtener(self, url: str) -> bytes | None:
        self.urls.append(url)
        return self.respuesta


def test_bne_pide_por_sru_y_traduce_el_marcxml():
    cliente = Cliente(SRU)
    ficha = ConsultaBne(cliente).buscar("9788437604947")
    assert "query=alma.isbn%3D9788437604947" in cliente.urls[0] and "recordSchema=marcxml" in cliente.urls[0]
    assert cliente.urls[0].startswith("https://catalogo.bne.es/")
    assert (ficha.origen, ficha.titulo, ficha.anio, ficha.paginas, ficha.editorial, ficha.idioma) == (
        "bne:a1234567",
        "Don Quijote de la Mancha",
        2015,
        1376,
        "Cátedra",
        "es",
    )
    assert ficha.contribuciones == (("Cervantes Saavedra, Miguel de", RolAutoria.AUTOR),)


def test_bne_sin_resultados():
    assert ConsultaBne(Cliente(SRU_VACIA)).buscar("9788437604947") is None
    assert ConsultaBne(Cliente(None)).buscar("9788437604947") is None


def test_open_library_traduce_el_json():
    cliente = Cliente(json.dumps(OPEN_LIBRARY).encode())
    ficha = ConsultaOpenLibrary(cliente).buscar("9780306406157")
    assert cliente.urls == ["https://openlibrary.org/api/books?bibkeys=ISBN:9780306406157&format=json&jscmd=data"]
    assert (ficha.titulo, ficha.subtitulo, ficha.anio, ficha.paginas, ficha.editorial, ficha.idioma) == (
        "Mathematical tables",
        "a handbook",
        1985,
        250,
        "Plenum Press",
        None,
    )
    assert ficha.contribuciones == (("John Smith", RolAutoria.AUTOR),)
    assert len(ficha.materias) == 10  # Como mucho 10 temas.


@pytest.mark.parametrize("respuesta", [b"{}", None, b'{"ISBN:9780306406157": {"title": ""}}'])
def test_open_library_sin_el_libro(respuesta):
    assert ConsultaOpenLibrary(Cliente(respuesta)).buscar("9780306406157") is None


def test_open_library_respuesta_rota():
    with pytest.raises(FuenteNoDisponible):
        ConsultaOpenLibrary(Cliente(b"<html>")).buscar("9780306406157")


def test_consultas_configuradas():
    assert [c.nombre for c in consultas_configuradas(" OpenLibrary , bne")] == ["Open Library", "BNE"]
    assert consultas_configuradas("") == []
    with pytest.raises(ValueError, match="google"):
        consultas_configuradas("bne,google")


class Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def test_cliente_http_identifica_y_limita(monkeypatch):
    pedidas = []

    def abrir(peticion, timeout):
        pedidas.append((peticion.get_header("User-agent"), timeout))
        return Respuesta(b"x" * (en_linea.MAX_BYTES + 1))

    monkeypatch.setattr(en_linea.urllib.request, "urlopen", abrir)
    with pytest.raises(FuenteNoDisponible, match="demasiado grande"):
        ClienteHttp("biblioteca@ayuntamiento.es", tiempo=3).obtener("https://ejemplo.org")
    assert pedidas == [("biblioteca-municipal/1.0 (biblioteca@ayuntamiento.es)", 3)]
    assert ClienteHttp().agente == "biblioteca-municipal/1.0"  # Sin contacto configurado no se inventa ninguno.


@pytest.mark.parametrize(
    ("error", "esperado"),
    [
        (urllib.error.HTTPError("u", 404, "No", {}, None), None),
        (urllib.error.HTTPError("u", 503, "Caído", {}, None), FuenteNoDisponible),
        (urllib.error.URLError("sin red"), FuenteNoDisponible),
        (TimeoutError(), FuenteNoDisponible),
    ],
)
def test_cliente_http_errores(monkeypatch, error, esperado):
    def abrir(peticion, timeout):
        raise error

    monkeypatch.setattr(en_linea.urllib.request, "urlopen", abrir)
    if esperado is None:
        assert ClienteHttp().obtener("https://ejemplo.org") is None
    else:
        with pytest.raises(esperado):
            ClienteHttp().obtener("https://ejemplo.org")
