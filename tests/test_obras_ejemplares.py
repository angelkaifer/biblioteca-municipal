"""Catálogo: obras (qué es) y ejemplares (cada copia física)."""

from datetime import date
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca import (
    Audiovisual,
    Contribucion,
    Ejemplar,
    EstadoFisico,
    FormatoAudiovisual,
    Isbn,
    Libro,
    Obra,
    Revista,
    RolAutoria,
    Seccion,
    UnidadDeTrabajoEnMemoria,
)


# ===================== Obras =====================
def test_obra_es_abstracta():
    with pytest.raises(TypeError):
        Obra("X", 2000)


def test_libro_completo():
    libro = f.libro(subtitulo="Primera parte", edicion=35, isbn=f.ISBN_QUIJOTE)
    assert libro.isbn == Isbn("9788437604947")
    assert libro.identificador is libro.isbn
    assert libro.autores == ("Miguel de Cervantes",)
    assert libro.editorial == "Cátedra"
    assert libro.materias == frozenset({"Novela", "Clásicos"})
    assert libro.idioma == "es"
    assert libro.subtitulo == "Primera parte"
    assert libro.edicion == 35
    assert str(libro) == "Libro: Don Quijote de la Mancha, Miguel de Cervantes (1605)"
    libro.asignar_id(7)
    assert str(libro) == "[7] Libro: Don Quijote de la Mancha, Miguel de Cervantes (1605)"


def test_autores_solo_cuenta_el_rol_autor():
    libro = f.libro(contribuciones=[Contribucion("Cervantes"), Contribucion("Gustave Doré", RolAutoria.ILUSTRADOR)])
    assert libro.autores == ("Cervantes",)
    assert len(libro.contribuciones) == 2


@pytest.mark.parametrize(
    ("tipo", "plazo", "multa", "reposicion"),
    [(Libro, 21, "0.50", "20.00"), (Revista, 7, "0.75", "6.00"), (Audiovisual, 3, "1.00", "15.00")],
)
def test_reglas_por_tipo(tipo, plazo, multa, reposicion):
    obra = {Libro: f.libro, Revista: f.revista, Audiovisual: f.audiovisual}[tipo]()
    assert obra.plazo_prestamo == plazo
    assert obra.multa_diaria == Decimal(multa)
    assert obra.valor_reposicion_por_defecto == Decimal(reposicion)


def test_obra_nueva_no_tiene_id_hasta_guardarse():
    assert f.libro().id is None


def test_el_repositorio_numera_las_obras_sin_repetir_entre_tipos():
    repo = UnidadDeTrabajoEnMemoria().obras
    obras = [f.libro(), f.revista(), f.audiovisual()]
    for obra in obras:
        repo.agregar(obra)
    assert [o.id for o in obras] == [1, 2, 3]


@pytest.mark.parametrize(("valor", "error"), [(0, ValueError), ("1", TypeError)])
def test_id_invalido(valor, error):
    with pytest.raises(error):
        f.libro().asignar_id(valor)


def test_id_guardado_exige_que_la_entidad_este_guardada():
    libro = f.libro()
    with pytest.raises(ValueError, match="aún no se ha guardado"):
        libro.id_guardado
    libro.asignar_id(7)
    assert libro.id_guardado == 7


def test_id_solo_se_asigna_una_vez():
    libro = f.libro()
    libro.asignar_id(1)
    with pytest.raises(ValueError, match="ya tiene el id 1"):
        libro.asignar_id(2)
    assert libro.id == 1


def test_id_de_solo_lectura():
    with pytest.raises(AttributeError):
        f.libro().id = 99


def test_materias_sin_duplicados_e_idioma_normalizado():
    libro = f.libro(materias=["Novela", " Novela ", "Humor"], idioma="ES")
    assert libro.materias == frozenset({"Novela", "Humor"})
    assert libro.idioma == "es"


@pytest.mark.parametrize(
    ("datos", "error"),
    [
        ({"idioma": "esp"}, ValueError),
        ({"idioma": "xx"}, ValueError),  # Dos letras, pero no es un idioma admitido.
        ({"idioma": 34}, TypeError),
        ({"paginas": 0}, ValueError),
        ({"paginas": "100"}, TypeError),
        ({"edicion": 0}, ValueError),
        ({"isbn": "9788437604948"}, ValueError),
        ({"contribuciones": ["Cervantes"]}, TypeError),
        ({"contribuciones": "Cervantes"}, TypeError),
        ({"materias": "Novela"}, TypeError),
        ({"editorial": "  "}, ValueError),
        ({"subtitulo": 3}, TypeError),
    ],
)
def test_libro_datos_invalidos(datos, error):
    with pytest.raises(error):
        f.libro(**datos)


@pytest.mark.parametrize(
    ("titulo", "anio", "error"), [("", 2000, ValueError), ("X", 1200, ValueError), ("X", True, TypeError)]
)
def test_titulo_y_anio(titulo, anio, error):
    with pytest.raises(error):
        f.libro(titulo, anio)


def test_validacion_tambien_al_modificar():
    libro = f.libro()
    with pytest.raises(ValueError):
        libro.paginas = -1
    libro.isbn = "979-10-90636-07-1"
    assert libro.isbn.valor == "9791090636071"


def test_revista_saca_el_anio_de_la_fecha():
    revista = f.revista(fecha=date(2025, 11, 1))
    assert revista.anio == 2025
    assert str(revista) == "Revista: Muy Interesante nº 412 (11/2025)"
    with pytest.raises(AttributeError):
        revista.fecha_publicacion = date(2024, 1, 1)


def test_audiovisual():
    peli = f.audiovisual(formato=FormatoAudiovisual.BLURAY, edad_minima=12)
    assert peli.formato is FormatoAudiovisual.BLURAY
    assert peli.edad_minima == 12
    assert f.libro().edad_minima == 0  # Las demás obras no tienen restricción.


@pytest.mark.parametrize(
    ("datos", "error"),
    [({"edad_minima": 10}, ValueError), ({"formato": "DVD"}, TypeError), ({"duracion_min": 0}, ValueError)],
)
def test_audiovisual_invalido(datos, error):
    with pytest.raises(error):
        f.audiovisual(**datos)


def test_contribucion_inmutable_y_validada():
    with pytest.raises(ValueError):
        Contribucion(" ")
    with pytest.raises(TypeError):
        Contribucion("Cervantes", "autor")
    assert str(Contribucion("Gustave Doré", RolAutoria.ILUSTRADOR)) == "Gustave Doré (ilustrador)"


# ===================== Ejemplares =====================
def test_ejemplar_por_defecto():
    obra = f.libro()
    narrativa = Seccion("n", "Narrativa", "Baja")
    ejemplar = Ejemplar(" qj-0001 ", obra, narrativa, " CER qui ")
    assert ejemplar.codigo_barras == "QJ-0001"
    assert ejemplar.seccion is narrativa and ejemplar.signatura == "CER qui"
    assert ejemplar.ubicacion == "N CER qui"  # Se calcula: código de la sección + signatura.
    assert ejemplar.obra is obra
    assert ejemplar.estado_fisico is EstadoFisico.BUENO
    assert ejemplar.valor_reposicion == Decimal("20.00")  # el del tipo de obra
    assert ejemplar.prestable and not ejemplar.solo_sala and not ejemplar.de_baja
    assert str(ejemplar) == "Don Quijote de la Mancha [QJ-0001]"


def test_codigo_y_obra_de_solo_lectura():
    ejemplar = f.ejemplar(f.libro())
    with pytest.raises(AttributeError):
        ejemplar.codigo_barras = "OTRO"
    with pytest.raises(AttributeError):
        ejemplar.obra = f.libro()


def test_misma_obra_copias_con_distinto_valor():
    obra = f.libro()
    vieja = f.ejemplar(obra, estado_fisico=EstadoFisico.DESGASTADO)
    ilustrada = f.ejemplar(obra, valor_reposicion=Decimal("45"))
    # Misma tarifa (0,50 €/día, la del tipo); distinto tope.
    assert vieja.calcular_multa(60) == Decimal("20.00")  # 30 € → tope 20 €
    assert ilustrada.calcular_multa(60) == Decimal("30.00")  # 30 € < 45 €
    assert ilustrada.calcular_multa(5) == Decimal("2.50")


@pytest.mark.parametrize(
    ("ajuste", "motivo"),
    [
        (lambda e: e.dar_de_baja(), "dado de baja"),
        (lambda e: setattr(e, "solo_sala", True), "consulta en sala"),
        (lambda e: setattr(e, "estado_fisico", EstadoFisico.DANADO), "dañado"),
    ],
)
def test_motivos_para_no_prestar_un_ejemplar(ajuste, motivo):
    ejemplar = f.ejemplar(f.libro())
    ajuste(ejemplar)
    assert not ejemplar.prestable
    assert motivo in ejemplar.motivo_no_prestable()


@pytest.mark.parametrize(
    ("datos", "error"),
    [
        ({"estado_fisico": "Bueno"}, TypeError),
        ({"solo_sala": 1}, TypeError),
        ({"valor_reposicion": Decimal("0")}, ValueError),
        ({"valor_reposicion": 20.0}, TypeError),
        ({"signatura": ""}, ValueError),
        ({"signatura": "x" * 25}, ValueError),
        ({"seccion": "N"}, TypeError),
        ({"fecha_alta": "2026-01-01"}, TypeError),
    ],
)
def test_ejemplar_datos_invalidos(datos, error):
    with pytest.raises(error):
        f.ejemplar(f.libro(), **datos)


def test_ejemplar_necesita_una_obra():
    with pytest.raises(TypeError, match="La obra debe ser Obra"):
        Ejemplar("X-1", "Don Quijote", Seccion("N", "Narrativa", "Baja"), "CER qui")


def test_estados_ordenados_de_mejor_a_peor():
    orden = sorted(EstadoFisico, key=lambda e: e.value, reverse=True)
    assert [e.etiqueta for e in orden] == ["Nuevo", "Bueno", "Desgastado", "Dañado"]


# ===================== Catálogo sin fichas repetidas =====================
def test_mismo_isbn_es_la_misma_obra():
    bib = f.biblioteca()
    bib.agregar_obra(f.libro(isbn=f.ISBN_QUIJOTE))
    with pytest.raises(ValueError, match="Ya hay una obra con el identificador 9788437604947"):
        bib.agregar_obra(f.libro("Otra edición", isbn=f.ISBN_QUIJOTE))
    with pytest.raises(ValueError, match="identificador"):
        f.biblioteca().agregar_obras(f.libro(isbn=f.ISBN_QUIJOTE), f.libro(isbn=f.ISBN_QUIJOTE))


def test_numeros_distintos_de_una_revista_son_obras_distintas():
    bib = f.biblioteca()
    bib.agregar_obras(f.revista(numero=412), f.revista(numero=413))
    with pytest.raises(ValueError, match="identificador"):
        bib.agregar_obra(f.revista(numero=412))
