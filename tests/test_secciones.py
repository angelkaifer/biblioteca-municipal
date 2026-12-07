"""Secciones configurables: datos de cada biblioteca, y copias colocadas en ellas."""

import pytest

import fabricas as f
from biblioteca import Seccion
from biblioteca.dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida


# ===================== La sección =====================
def test_seccion_con_codigo_en_mayusculas_y_lugar_opcional():
    seccion = Seccion(" dvd ", "Cine", "1")
    assert (seccion.codigo, seccion.nombre, seccion.planta, seccion.lugar, seccion.orden) == (
        "DVD",
        "Cine",
        "1",
        None,
        0,
    )
    assert seccion.activa
    assert str(seccion) == "DVD · Cine"


@pytest.mark.parametrize(
    ("datos", "error"),
    [
        ({"codigo": "NARRAT"}, ValueError),  # 6 caracteres: no cabe en el tejuelo.
        ({"codigo": "N 1"}, ValueError),
        ({"codigo": "Ñ"}, ValueError),
        ({"codigo": 5}, TypeError),
        ({"nombre": ""}, ValueError),
        ({"nombre": "x" * 61}, ValueError),
        ({"planta": ""}, ValueError),
        ({"lugar": ""}, ValueError),
        ({"orden": -1}, ValueError),
        ({"orden": True}, TypeError),
    ],
)
def test_seccion_datos_invalidos(datos, error):
    valores = {"codigo": "N", "nombre": "Narrativa", "planta": "Baja"} | datos
    with pytest.raises(error):
        Seccion(**valores)


def test_el_codigo_no_cambia_y_el_resto_se_edita_de_una_vez():
    seccion = Seccion("N", "Narrativa", "Baja")
    with pytest.raises(AttributeError):
        seccion.codigo = "M"
    seccion.editar(planta="1", lugar="Ala norte")
    assert (seccion.planta, seccion.lugar) == ("1", "Ala norte")
    with pytest.raises(ValueError):
        seccion.editar(nombre="Narrativa adultos", orden=-1)  # Atómico: el nombre tampoco cambia.
    assert seccion.nombre == "Narrativa"
    with pytest.raises(ValueError, match="No se puede cambiar: codigo"):
        seccion.editar(codigo="M")


def test_retirar_y_reactivar_no_se_repiten():
    seccion = Seccion("N", "Narrativa", "Baja")
    seccion.retirar()
    with pytest.raises(ReglaIncumplida, match="ya está retirada"):
        seccion.retirar()
    seccion.reactivar()
    with pytest.raises(ReglaIncumplida, match="ya está activa"):
        seccion.reactivar()


# ===================== En la biblioteca =====================
def test_alta_en_lote_atomica_y_sin_codigos_repetidos():
    bib = f.biblioteca()  # Ya tiene N, R y DVD.
    with pytest.raises(Duplicado, match="Ya existe la sección N"):
        bib.agregar_secciones(Seccion("I", "Infantil", "Baja"), Seccion("n", "Otra", "2"))
    with pytest.raises(Duplicado, match="Ya existe la sección J"):
        bib.agregar_secciones(Seccion("J", "Juvenil", "1"), Seccion("J", "Juvenil", "1"))
    assert [s.codigo for s in bib.secciones()] == ["N", "R", "DVD"]  # Ninguna entró.
    with pytest.raises(ValueError, match="ninguna sección"):
        bib.agregar_secciones()


def test_buscar_secciones_y_listar_las_retiradas_solo_si_se_piden():
    bib = f.biblioteca()
    revistas = bib.obtener_seccion("r")
    bib.retirar_seccion(revistas)
    assert [s.codigo for s in bib.secciones()] == ["N", "DVD"]
    assert [s.codigo for s in bib.secciones(incluir_retiradas=True)] == ["N", "R", "DVD"]
    with pytest.raises(NoEncontrado, match="No existe la sección X"):
        bib.obtener_seccion("x")


def test_una_mudanza_se_cambia_una_vez_y_la_ven_todas_las_copias(esc):
    narrativa = esc.bib.obtener_seccion("N")
    esc.bib.modificar_seccion(narrativa, planta="1", lugar="Ala norte")
    assert {c.seccion.planta for c in esc.bib.ejemplares_de(esc.quijote)} == {"1"}
    assert esc.qj1.ubicacion == "N CER qui"  # El tejuelo no cambia.


def test_no_se_retira_una_seccion_con_copias(esc):
    narrativa = esc.bib.obtener_seccion("N")
    # Escenario: QJ-0001, QJ-0002, MI-0001 y AL-0001, todas en N.
    with pytest.raises(ReglaIncumplida, match="tiene 4 copias: muévelas"):
        esc.bib.retirar_seccion(narrativa)
    cine = esc.bib.obtener_seccion("DVD")
    esc.bib.modificar_ejemplar(esc.alien1, seccion=cine, signatura="SCO ali")
    esc.bib.modificar_ejemplar(esc.muy1, seccion=esc.bib.obtener_seccion("R"), signatura="MUY 412")
    esc.bib.dar_de_baja_ejemplar(esc.qj2)  # Las copias de baja no cuentan.
    assert esc.bib.copias_por_seccion() == {"N": 1, "R": 1, "DVD": 1}
    esc.bib.modificar_ejemplar(esc.qj1, seccion=cine)
    esc.bib.retirar_seccion(narrativa)
    assert not narrativa.activa
    assert esc.qj2.seccion is narrativa  # La copia de baja conserva su historia.


def test_una_copia_solo_entra_o_se_mueve_a_una_seccion_activa_de_esta_biblioteca(esc, estado):
    revistas = esc.bib.obtener_seccion("R")
    esc.bib.retirar_seccion(revistas)
    antes = estado(esc.bib)
    with pytest.raises(ReglaIncumplida, match="La sección R · Revistas está retirada"):
        esc.bib.agregar_ejemplares(f.ejemplar(esc.muy, "MI-0002"), f.ejemplar(esc.muy, "MI-0003", seccion=revistas))
    with pytest.raises(ReglaIncumplida, match="está retirada"):
        esc.bib.modificar_ejemplar(esc.muy1, seccion=revistas, signatura="MUY 412")
    assert esc.muy1.ubicacion == "N XXX xxx"  # Ni sección ni signatura cambiaron.
    ajena = Seccion("I", "Infantil", "Baja")
    with pytest.raises(NoEncontrado, match="La sección I no existe en esta biblioteca"):
        esc.bib.agregar_ejemplar(f.ejemplar(esc.muy, "MI-0004", seccion=ajena))
    assert estado(esc.bib) == antes


def test_la_signatura_sola_se_cambia_sin_mirar_la_seccion(esc):
    esc.bib.retirar_seccion(esc.bib.obtener_seccion("R"))
    esc.bib.modificar_ejemplar(esc.qj1, signatura="CER qui 2")  # Sigue en N: no hace falta que N cambie.
    assert esc.qj1.ubicacion == "N CER qui 2"
