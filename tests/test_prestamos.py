"""Préstamos: plazos por tipo y todas las reglas para poder llevarse algo."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca import EstadoFisico
from biblioteca.dominio.utilidades import hoy


# --- fecha límite = salida + plazo del tipo ---
@pytest.mark.parametrize(
    ("copia", "salida", "limite"),
    [
        ("qj1", date(2026, 1, 10), date(2026, 1, 31)),  # Libro: 21 días
        ("muy1", date(2026, 3, 1), date(2026, 3, 8)),  # Revista: 7 días
    ],
)
def test_fecha_limite(esc, copia, salida, limite):
    prestamo = esc.bib.prestar(esc.ana, getattr(esc, copia), salida)
    assert prestamo.fecha_limite == limite
    assert prestamo.ejemplar is getattr(esc, copia)
    assert prestamo.obra is getattr(esc, copia).obra


def test_audiovisual_tres_dias():
    bib, peli, ana = f.biblioteca(), f.audiovisual(), f.socio()
    copia = f.ejemplar(peli)
    bib.agregar_obra(peli)
    bib.agregar_ejemplar(copia)
    bib.registrar_socio(ana)
    assert bib.prestar(ana, copia, date(2026, 3, 5)).fecha_limite == date(2026, 3, 8)


def test_fecha_por_defecto_es_hoy_en_madrid(esc):
    prestamo = esc.bib.prestar(esc.ana, esc.qj1)
    assert prestamo.fecha_salida == hoy()
    assert prestamo.fecha_limite == hoy() + timedelta(days=21)


def test_otra_copia_de_la_misma_obra_si_se_puede_prestar(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    assert esc.bib.prestar(esc.luis, esc.qj2, date(2026, 1, 10)).socio is esc.luis
    assert esc.bib.disponibles(esc.quijote) == ()


# --- reglas que deben fallar sin cambiar nada ---
def _falla(esc, estado, mensaje, socio, ejemplar, fecha=date(2026, 1, 10), error=ValueError):
    antes = estado(esc.bib)
    with pytest.raises(error, match=mensaje):
        esc.bib.prestar(socio, ejemplar, fecha)
    assert estado(esc.bib) == antes


def test_copia_ya_prestada(esc, estado):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    _falla(esc, estado, "ya está prestado: usa reservar", esc.luis, esc.qj1)


def test_no_se_presta_con_un_dia_anterior_a_su_ultima_devolucion(esc, estado):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 2))
    esc.bib.devolver(esc.qj1, date(2026, 1, 12))
    _falla(esc, estado, "se devolvió el 12/01/2026", esc.luis, esc.qj1, date(2026, 1, 11))
    assert esc.bib.prestar(esc.luis, esc.qj1, date(2026, 1, 12)).fecha_salida == date(2026, 1, 12)


def test_misma_obra_dos_veces(esc, estado):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    _falla(esc, estado, "ya tiene una copia de 'Don Quijote", esc.ana, esc.qj2)


def test_limite_del_socio_adulto_es_5(esc, estado):
    obras = [f.libro(f"Libro {i}") for i in range(6)]
    copias = [f.ejemplar(o) for o in obras]
    esc.bib.agregar_obras(*obras)
    esc.bib.agregar_ejemplares(*copias)
    for copia in copias[:5]:
        esc.bib.prestar(esc.ana, copia, date(2026, 1, 10))
    _falla(esc, estado, "5 préstamos activos \\(límite de socio adulto\\)", esc.ana, copias[5])


def test_limite_del_socio_infantil_es_3(esc, estado):
    nino = f.socio("Leo", "Pérez Gil", nacimiento=date(2016, 6, 1))
    esc.bib.registrar_socio(nino)
    obras = [f.libro(f"Cuento {i}") for i in range(4)]
    copias = [f.ejemplar(o) for o in obras]
    esc.bib.agregar_obras(*obras)
    esc.bib.agregar_ejemplares(*copias)
    for copia in copias[:3]:
        esc.bib.prestar(nino, copia, date(2026, 1, 10))
    _falla(esc, estado, "3 préstamos activos \\(límite de socio infantil\\)", nino, copias[3])


def test_edad_minima_del_audiovisual(esc, estado):
    joven = f.socio("Leo", "Pérez Gil", nacimiento=date(2010, 6, 1))  # 15 años en 2026
    esc.bib.registrar_socio(joven)
    _falla(esc, estado, "tiene 15 años y 'Alien' es para mayores de 16", joven, esc.alien1)
    # El día que cumple 16 ya puede.
    assert esc.bib.prestar(joven, esc.alien1, date(2026, 6, 1)).socio is joven


def test_socio_con_multas(esc, estado):
    esc.ana.cargar_multa(Decimal("2.50"))
    _falla(esc, estado, "multas pendientes de 2,50 €", esc.ana, esc.qj1)


def test_socio_suspendido(esc, estado):
    esc.ana.suspender(date(2026, 1, 31))
    _falla(esc, estado, "suspendido hasta el 31/01/2026", esc.ana, esc.qj1)


def test_carnet_caducado(esc, estado):
    esc.ana.caducidad_carnet = esc.ana.fecha_alta
    _falla(esc, estado, "caducó", esc.ana, esc.qj1, fecha=esc.ana.fecha_alta + timedelta(days=1))


def test_socio_de_baja(esc, estado):
    esc.ana.dar_de_baja()
    _falla(esc, estado, "de baja", esc.ana, esc.qj1)


@pytest.mark.parametrize(
    ("ajuste", "mensaje"),
    [
        (lambda e: e.dar_de_baja(), "dado de baja"),
        (lambda e: setattr(e, "solo_sala", True), "consulta en sala"),
        (lambda e: setattr(e, "estado_fisico", EstadoFisico.DANADO), "dañado"),
    ],
)
def test_ejemplar_no_prestable(esc, estado, ajuste, mensaje):
    ajuste(esc.qj1)
    _falla(esc, estado, mensaje, esc.ana, esc.qj1)


def test_socio_no_registrado_y_ejemplar_ajeno(esc, estado):
    _falla(esc, estado, "no está registrado", f.socio("Intruso", "X"), esc.qj1)
    _falla(esc, estado, "no pertenece al catálogo", esc.ana, f.ejemplar(esc.quijote))


def test_argumentos_de_tipo_incorrecto(esc, estado):
    _falla(esc, estado, "El socio debe ser Socio", "Ana", esc.qj1, error=TypeError)
    _falla(esc, estado, "El ejemplar debe ser Ejemplar", esc.ana, esc.quijote, error=TypeError)
    _falla(esc, estado, "La fecha", esc.ana, esc.qj1, fecha="2026-01-10", error=TypeError)


# --- alta de catálogo y socios ---
def test_alta_de_ejemplares_es_atomica(esc, estado):
    antes = estado(esc.bib)
    nueva = f.ejemplar(esc.quijote, "QJ-0003")
    ajena = f.ejemplar(f.libro("Fuera del catálogo"))
    with pytest.raises(ValueError, match="no pertenece al catálogo"):
        esc.bib.agregar_ejemplares(nueva, ajena)
    with pytest.raises(ValueError, match="ya está en el catálogo"):
        esc.bib.agregar_ejemplares(nueva, f.ejemplar(esc.quijote, "qj-0001"))
    assert estado(esc.bib) == antes


def test_alta_de_obras_es_atomica(esc, estado):
    antes = estado(esc.bib)
    with pytest.raises(ValueError):
        esc.bib.agregar_obras(f.libro("Nueva"), esc.quijote)
    with pytest.raises(ValueError, match="ninguna obra"):
        esc.bib.agregar_obras()
    assert estado(esc.bib) == antes


def test_no_hay_dos_socios_con_el_mismo_documento(esc):
    with pytest.raises(ValueError, match="mismo documento|con el documento"):
        esc.bib.registrar_socio(f.socio("Otra", "Ana", documento=esc.ana.documento))
    with pytest.raises(ValueError, match="ya está registrado"):
        esc.bib.registrar_socio(esc.ana)


def test_consultas_del_catalogo(esc):
    assert esc.bib.ejemplares_de(esc.quijote) == (esc.qj1, esc.qj2)
    assert esc.bib.obtener_ejemplar("qj-0002") is esc.qj2
    assert esc.bib.obtener_obra(esc.quijote.id) is esc.quijote
    assert esc.bib.buscar_por_titulo("quijote") == (esc.quijote,)
    assert esc.bib.buscar_por_autor("cervantes") == (esc.quijote,)
    assert esc.bib.buscar_por_materia("clásicos") == (esc.quijote,)
    assert esc.bib.buscar_por_titulo("zzz") == ()
    with pytest.raises(ValueError, match="No existe el ejemplar"):
        esc.bib.obtener_ejemplar("NADA")
    with pytest.raises(ValueError, match="vacío"):
        esc.bib.buscar_por_autor(" ")
    assert isinstance(esc.bib.obras, tuple) and isinstance(esc.bib.socios, tuple)


def test_str_de_la_biblioteca(esc):
    assert str(esc.bib) == "Biblioteca del barrio: 3 obras, 4 ejemplares, 3 socios, 0 préstamos activos"
