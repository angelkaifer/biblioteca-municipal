"""Servicio de importación: simular y aplicar, lotes, repeticiones, copias y secciones (en los 3 almacenes)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

import fabricas as f
from biblioteca.aplicacion.importacion import (
    CopiaImportada,
    FichaImportada,
    FuenteNoDisponible,
    PerfilImportacion,
    ServicioImportacion,
    libro_desde,
    sugerir_signatura,
)
from biblioteca.dominio import limites
from biblioteca.dominio.errores import NoEncontrado
from biblioteca.dominio.obras import Contribucion, RolAutoria
from biblioteca.dominio.secciones import Seccion
from biblioteca.infraestructura.importacion.marc import fichas_de_fichero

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
RECHAZOS_MUESTRA = Counter(
    {
        "Sin número de páginas": 1,
        "Publicación seriada (revistas): aún no se importa": 1,
        "Idioma no admitido en el catálogo": 1,
        "Sin título": 1,
    }
)


def servicio(bib, consultas=()) -> ServicioImportacion:
    return ServicioImportacion(bib._uow, bib, consultas)


def muestra(perfil: PerfilImportacion = PERFIL):
    return fichas_de_fichero(MUESTRA, perfil)


def ficha(origen: str, isbn: str, *copias: CopiaImportada, **extra) -> FichaImportada:
    datos = {"titulo": "Libro de prueba", "anio": 2001, "paginas": 100, "idioma": "es"} | extra
    return FichaImportada(origen=origen, isbn=isbn, copias=copias, **datos)


def copia(codigo: str, ubicacion: str = "Narrativa adultos", signatura: str | None = None) -> CopiaImportada:
    return CopiaImportada(codigo, signatura, ubicacion, "Central")


# ------------------------------------------------------------ simular y aplicar


def test_simular_cuenta_lo_que_pasaria_y_no_guarda_nada():
    bib = f.biblioteca()
    informe = servicio(bib).importar(muestra(), PERFIL)
    # 6 registros: Quijote y Mathematical tables entran; 4 rechazados, uno por motivo.
    # Copias: BC001 y bc004 a Narrativa; BC002 (Infantil) sin equivalencia; BC003 de otra biblioteca.
    assert not informe.aplicado
    assert (informe.leidos, informe.obras_nuevas, informe.obras_existentes) == (6, 2, 0)
    assert (informe.copias_nuevas, informe.copias_existentes, informe.copias_fuera) == (2, 0, 1)
    assert informe.rechazados == RECHAZOS_MUESTRA
    assert informe.copias_rechazadas == Counter({"Ubicación sin sección equivalente: Infantil": 1})
    assert ("rec4", "Revista de prueba", "Publicación seriada (revistas): aún no se importa") in informe.ejemplos
    assert bib.obras == ()
    assert "Simulación" in informe.texto() and "Obras nuevas: 2" in informe.texto()


def test_aplicar_guarda_obras_y_copias_con_su_seccion_y_signatura():
    bib = f.biblioteca()
    informe = servicio(bib).importar(muestra(), PERFIL, aplicar=True)
    assert (informe.aplicado, informe.obras_nuevas, informe.copias_nuevas) == (True, 2, 2)
    quijote, tablas = sorted(bib.obras, key=lambda o: o.titulo)
    assert (quijote.titulo, str(quijote.isbn), quijote.paginas, quijote.idioma) == (
        "Don Quijote de la Mancha",
        "9788437604947",
        1376,
        "es",
    )
    assert str(tablas.isbn) == "9780306406157"  # ISBN-10 convertido.
    assert [c.rol for c in tablas.contribuciones] == [RolAutoria.AUTOR, RolAutoria.TRADUCTOR]
    bc001, bc004 = bib.obtener_ejemplar("BC001"), bib.obtener_ejemplar("BC004")
    assert (bc001.obra is quijote or bc001.obra.id == quijote.id, bc001.ubicacion) == (True, "N CER don")
    assert bc004.ubicacion == "N SMI mat (sala)"  # Código en mayúsculas; sin el "N " de delante.


def test_volver_a_importar_no_duplica_nada():
    bib = f.biblioteca()
    servicio(bib).importar(muestra(), PERFIL, aplicar=True)
    otra = servicio(bib).importar(muestra(), PERFIL, aplicar=True)
    assert (otra.obras_nuevas, otra.obras_existentes, otra.copias_nuevas, otra.copias_existentes) == (0, 2, 0, 2)
    assert len(bib.obras) == 2


@pytest.mark.parametrize("lote", [1, 2, 4, 200])
def test_el_tamano_del_lote_no_cambia_el_resultado(lote):
    bib = f.biblioteca()
    informe = servicio(bib).importar(muestra(), PERFIL, aplicar=True, lote=lote)
    assert (informe.leidos, informe.obras_nuevas, informe.copias_nuevas, sum(informe.rechazados.values())) == (
        6,
        2,
        2,
        4,
    )
    assert len(bib.obras) == 2


def test_obra_ya_catalogada_por_su_isbn10_solo_suma_copias():
    bib = f.biblioteca()
    quijote = f.libro(isbn=f.ISBN_QUIJOTE)
    bib.agregar_obra(quijote)
    informe = servicio(bib).importar([ficha("x1", "84-376-0494-X", copia("NUEVA-1"))], PERFIL, aplicar=True)
    assert (informe.obras_nuevas, informe.obras_existentes, informe.copias_nuevas) == (0, 1, 1)
    assert [e.codigo_barras for e in bib.ejemplares_de(quijote)] == ["NUEVA-1"]


@pytest.mark.parametrize("aplicar", [False, True])
def test_isbn_repetido_en_el_mismo_fichero_es_una_obra_con_todas_sus_copias(aplicar):
    bib = f.biblioteca()
    fichas = [ficha("a", f.ISBN_QUIJOTE, copia("C-1")), ficha("b", "84-376-0494-X", copia("C-2"), copia("C-1"))]
    informe = servicio(bib).importar(fichas, PERFIL, aplicar=aplicar, lote=1)
    # C-1 aparece dos veces: la segunda cuenta como existente.
    assert (informe.obras_nuevas, informe.obras_existentes, informe.copias_nuevas, informe.copias_existentes) == (
        1,
        1,
        2,
        1,
    )


def test_copia_con_codigo_ya_usado_por_otra_obra_no_se_toca():
    bib = f.biblioteca()
    otra = f.libro()
    bib.agregar_obra(otra)
    bib.agregar_ejemplares(f.ejemplar(otra, "BC001"))
    informe = servicio(bib).importar(muestra(), PERFIL, aplicar=True)
    assert (informe.copias_nuevas, informe.copias_existentes) == (1, 1)
    assert bib.obtener_ejemplar("BC001").obra.titulo == otra.titulo


def test_seccion_por_defecto_y_signatura_propuesta_si_falta_o_es_larga():
    bib = f.biblioteca()
    perfil = PerfilImportacion(campo_copias="949", secciones={"Narrativa adultos": "N"}, seccion_por_defecto="R")
    autor = (("Delibes, Miguel", RolAutoria.AUTOR),)
    fichas = [
        ficha(
            "a",
            f.ISBN_QUIJOTE,
            copia("S-1", "Infantil"),
            copia("S-2", signatura="X" * 25),
            titulo="Los santos inocentes",
            contribuciones=autor,
        )
    ]
    servicio(bib).importar(fichas, perfil, aplicar=True)
    assert bib.obtener_ejemplar("S-1").ubicacion == "R DEL san"
    assert bib.obtener_ejemplar("S-2").ubicacion == "N DEL san"


def test_seccion_del_perfil_que_no_existe_o_esta_retirada():
    bib = f.biblioteca()
    with pytest.raises(NoEncontrado):
        servicio(bib).importar([], PerfilImportacion(secciones={"Infantil": "INF"}))
    bib.agregar_seccion(Seccion("INF", "Infantil", "Baja"))
    bib.retirar_seccion(bib.obtener_seccion("INF"))
    with pytest.raises(NoEncontrado, match="retirada"):
        servicio(bib).importar([], PerfilImportacion(secciones={"Infantil": "INF"}))


def test_parametros_no_validos():
    bib = f.biblioteca()
    with pytest.raises(ValueError):
        servicio(bib).importar([], PERFIL, lote=0)
    with pytest.raises(TypeError):
        servicio(bib).importar([], PERFIL, aplicar="si")


# ------------------------------------------------------------ libro_desde y signatura


@pytest.mark.parametrize(
    ("cambio", "motivo"),
    [
        ({"tipo": "revista"}, "Tipo de obra"),
        ({"isbn": None}, "Sin ISBN"),
        ({"anio": None}, "Sin año"),
        ({"paginas": None}, "Sin número de páginas"),
        ({"idioma": None}, "Idioma no admitido"),
        ({"isbn": "123"}, "ISBN"),
    ],
)
def test_libro_desde_rechaza_lo_que_falta(cambio, motivo):
    datos = {"origen": "x", "titulo": "T", "isbn": f.ISBN_QUIJOTE, "anio": 2000, "paginas": 10, "idioma": "es"} | cambio
    with pytest.raises(ValueError, match=motivo):
        libro_desde(FichaImportada(**datos))


def test_libro_desde_recorta_textos_largos_y_quita_materias_repetidas():
    libro = libro_desde(
        FichaImportada(
            "x", "T" * 400, isbn=f.ISBN_QUIJOTE, anio=2000, paginas=10, idioma="es", materias=("Novela", "Novela", "")
        )
    )
    assert len(libro.titulo) == limites.TITULO and libro.materias == {"Novela"}


@pytest.mark.parametrize(
    ("autores", "titulo", "signatura"),
    [
        (["Cervantes Saavedra, Miguel de"], "El ingenioso hidalgo", "CER ing"),
        (["Miguel Delibes"], "Los santos inocentes", "DEL san"),
        ([], "La colmena", "COL"),
    ],
)
def test_sugerir_signatura(autores, titulo, signatura):
    libro = f.libro(titulo, contribuciones=[Contribucion(a) for a in autores])
    assert sugerir_signatura(libro) == signatura


# ------------------------------------------------------------ consultas por ISBN


class Consulta:
    """Fuente en línea falsa: devuelve lo que se le diga o falla."""

    def __init__(self, nombre: str, ficha: FichaImportada | None = None, falla: bool = False) -> None:
        self.nombre, self._ficha, self._falla, self.pedidos = nombre, ficha, falla, []

    def buscar(self, isbn: str) -> FichaImportada | None:
        self.pedidos.append(isbn)
        if self._falla:
            raise FuenteNoDisponible("no responde")
        return self._ficha


def test_buscar_isbn_pregunta_en_orden_con_isbn13_y_salta_las_caidas():
    encontrada = ficha("ol", f.ISBN_QUIJOTE)
    caida, sin_dato, buena = Consulta("A", falla=True), Consulta("B"), Consulta("C", encontrada)
    assert servicio(f.biblioteca(), [caida, sin_dato, buena]).buscar_isbn("84-376-0494-X") == (encontrada, "C")
    assert caida.pedidos == sin_dato.pedidos == ["9788437604947"]


def test_buscar_isbn_sin_resultado_o_sin_fuentes():
    bib = f.biblioteca()
    assert servicio(bib, [Consulta("A", falla=True), Consulta("B")]).buscar_isbn(f.ISBN_QUIJOTE) is None
    with pytest.raises(FuenteNoDisponible, match="A: no responde; B: no responde"):
        servicio(bib, [Consulta("A", falla=True), Consulta("B", falla=True)]).buscar_isbn(f.ISBN_QUIJOTE)
    with pytest.raises(FuenteNoDisponible, match="configuradas"):
        servicio(bib).buscar_isbn(f.ISBN_QUIJOTE)
    consulta = Consulta("A")
    with pytest.raises(ValueError):
        servicio(bib, [consulta]).buscar_isbn("12345")
    assert consulta.pedidos == []  # Un ISBN mal escrito no sale a internet.
