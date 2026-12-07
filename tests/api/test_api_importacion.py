"""API y consola de la importación: «Rellenar desde ISBN» y la orden importar."""

from __future__ import annotations

from pathlib import Path

import pytest

import fabricas as f
from apoyo import problema
from biblioteca.aplicacion.importacion import FichaImportada, FuenteNoDisponible
from biblioteca.dominio.obras import RolAutoria
from biblioteca.infraestructura.sql import UnidadDeTrabajoSql, crear_motor

MUESTRA = Path(__file__).parent.parent / "datos" / "importacion" / "muestra.xml"
URL = "/api/v1/catalogo/isbn"


class Consulta:
    def __init__(self, ficha=None, falla=False):
        self.nombre, self._ficha, self._falla = "BNE", ficha, falla

    def buscar(self, isbn):
        if self._falla:
            raise FuenteNoDisponible("no responde")
        return self._ficha


FICHA = FichaImportada(origen="bne:1", titulo="T" * 350, subtitulo="edición de Francisco Rico", anio=2015,
                       isbn="9788437604947", paginas=1376, editorial="Cátedra", idioma="es",
                       contribuciones=(("Cervantes Saavedra, Miguel de", RolAutoria.AUTOR),
                                       ("Rico, Francisco", RolAutoria.TRADUCTOR)),
                       materias=("Novela", "Novela", "Clásicos"))


def test_propuesta_desde_isbn10(api):
    api.app.state.consultas_isbn = (Consulta(FICHA),)
    r = api.cliente.get(f"{URL}/84-376-0494-X", headers=api.marta)
    assert r.status_code == 200, r.text
    datos = r.json()
    assert (datos["fuente"], datos["isbn"], datos["anio"], datos["paginas"], datos["idioma"]) == (
        "BNE", "9788437604947", 2015, 1376, "es")
    assert len(datos["titulo"]) == 300  # Recortado al largo del catálogo.
    assert datos["contribuciones"] == [{"nombre": "Cervantes Saavedra, Miguel de", "rol": "AUTOR"},
                                       {"nombre": "Rico, Francisco", "rol": "TRADUCTOR"}]
    assert datos["materias"] == ["Novela", "Clásicos"]
    # La propuesta, tal cual (salvo el título), sirve para catalogar.
    alta = {k: v for k, v in datos.items() if k != "fuente"} | {"titulo": "Don Quijote", "isbn": f.nuevo_isbn()}
    assert api.cliente.post("/api/v1/obras", json=alta, headers=api.marta).status_code == 201


def test_isbn_sin_resultado_caido_o_mal_escrito(api):
    api.app.state.consultas_isbn = (Consulta(),)
    problema(api.cliente.get(f"{URL}/9788437604947", headers=api.marta), 404, "NO_ENCONTRADO")
    problema(api.cliente.get(f"{URL}/12345", headers=api.marta), 422, "DATO_INVALIDO")
    api.app.state.consultas_isbn = (Consulta(falla=True),)
    problema(api.cliente.get(f"{URL}/9788437604947", headers=api.marta), 503, "FUENTE_NO_DISPONIBLE")
    api.app.state.consultas_isbn = ()
    cuerpo = problema(api.cliente.get(f"{URL}/9788437604947", headers=api.marta), 503, "FUENTE_NO_DISPONIBLE")
    assert "BIBLIOTECA_FUENTES_ISBN" in cuerpo["detail"]


def test_solo_el_personal(api):
    api.app.state.consultas_isbn = (Consulta(FICHA),)
    problema(api.cliente.get(f"{URL}/9788437604947"), 401, "NO_AUTENTICADO")
    problema(api.cliente.get(f"{URL}/9788437604947", headers=api.ana), 403, "PROHIBIDO")


def test_fuentes_configurables(monkeypatch):
    from apoyo import ajustes
    from biblioteca.api.app import create_app

    app = create_app(ajustes(fuentes_isbn="openlibrary", contacto_fuentes=" "), f.motor_sql())
    assert [c.nombre for c in app.state.consultas_isbn] == ["Open Library"]
    assert app.state.ajustes.contacto_fuentes is None  # Vacío (Compose) = sin contacto.
    with pytest.raises(ValueError, match="Fuentes desconocidas"):
        create_app(ajustes(fuentes_isbn="bne,otra"), f.motor_sql())


# ------------------------------------------------------------ consola


@pytest.fixture
def base(tmp_path):
    """Base con las migraciones aplicadas y la sección N."""
    from main import preparar_base_de_datos

    url = f.url_vacia(tmp_path)
    preparar_base_de_datos(url)
    motor = crear_motor(url)
    uow = UnidadDeTrabajoSql(motor)
    try:
        f.preparar_secciones(uow)
    finally:
        uow.cerrar()
        motor.dispose()
    return url


def contar(url: str) -> tuple[int, int]:
    motor = crear_motor(url)
    uow = UnidadDeTrabajoSql(motor)
    try:
        bib = f.Biblioteca("B", "M", uow=uow)
        return len(bib.obras), sum(len(bib.ejemplares_de(o)) for o in bib.obras)
    finally:
        uow.cerrar()
        motor.dispose()


def test_orden_importar_simula_y_luego_aplica(base, tmp_path, capsys, monkeypatch):
    from biblioteca.api.__main__ import importar, main

    perfil = tmp_path / "perfil.json"
    perfil.write_text('{"campo_copias": "949", "subcampo_signatura": "b", "subcampo_ubicacion": "c",'
                      ' "subcampo_biblioteca": "d", "bibliotecas": ["Central"], "secciones": {"Narrativa adultos": "N"}}',
                      encoding="utf-8")
    informe = importar(MUESTRA, perfil, url=base)
    assert (informe.obras_nuevas, informe.copias_nuevas) == (2, 2) and contar(base) == (0, 0)
    informe = importar(MUESTRA, perfil, aplicar=True, lote=1, url=base)
    assert informe.aplicado and contar(base) == (2, 2)

    monkeypatch.setenv("DATABASE_URL", base)
    rechazos = tmp_path / "rechazos.csv"
    main(["importar", str(MUESTRA), "--perfil", str(perfil), "--rechazos", str(rechazos)])
    salida = capsys.readouterr().out
    assert "Simulación" in salida and "ya en el catálogo: 2" in salida
    lineas = rechazos.read_text(encoding="utf-8-sig").splitlines()
    assert lineas[0] == "origen;titulo;motivo" and len(lineas) == 5


def test_orden_importar_errores(base, tmp_path):
    from biblioteca.api.__main__ import importar

    with pytest.raises(SystemExit, match="No existe"):
        importar(tmp_path / "no-esta.xml", url=base)
    perfil = tmp_path / "perfil.json"
    perfil.write_text('{"secciones": {"Infantil": "INF"}}', encoding="utf-8")
    with pytest.raises(SystemExit, match="INF"):
        importar(MUESTRA, perfil, url=base)
    roto = tmp_path / "roto.xml"
    roto.write_text("<collection><record>", encoding="utf-8")
    with pytest.raises(SystemExit, match="Fichero no válido"):
        importar(roto, url=base)
