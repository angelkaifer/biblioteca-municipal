"""Renovaciones, histórico inmutable e informes de texto."""

from datetime import date
from decimal import Decimal

import pytest

from biblioteca import Historico, informes


# ===================== Renovar =====================
def test_renovar_suma_otro_plazo(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))  # límite 31-ene
    prestamo = esc.bib.renovar(esc.qj1, date(2026, 1, 20))
    assert prestamo.fecha_limite == date(2026, 2, 21)
    assert prestamo.renovaciones == 1 and "(renovado)" in str(prestamo)


def test_renovado_no_genera_multa_en_el_nuevo_plazo(esc):
    esc.bib.prestar(esc.ana, esc.muy1, date(2026, 3, 1))  # límite 8-mar
    esc.bib.renovar(esc.muy1, date(2026, 3, 8))  # el último día también vale
    assert esc.bib.devolver(esc.muy1, date(2026, 3, 12)).multa == Decimal("0.00")


@pytest.mark.parametrize(
    ("preparar", "fecha", "mensaje"),
    [
        (lambda e: e.bib.renovar(e.qj1, date(2026, 1, 20)), date(2026, 1, 25), "ya se renovó"),
        (lambda e: None, date(2026, 2, 1), "venció el 31/01/2026"),
        (lambda e: None, date(2026, 1, 9), "anterior a la salida"),
        (lambda e: (e.bib.prestar(e.luis, e.qj2, date(2026, 1, 10)), e.bib.reservar(e.eva, e.quijote)),
         date(2026, 1, 20), "lista de espera"),
        (lambda e: e.ana.cargar_multa(Decimal("1")), date(2026, 1, 20), "multas pendientes"),
        (lambda e: e.ana.suspender(date(2026, 1, 31)), date(2026, 1, 20), "suspendido"),
    ],
)
def test_renovacion_rechazada(esc, estado, preparar, fecha, mensaje):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    preparar(esc)
    antes = estado(esc.bib)
    with pytest.raises(ValueError, match=mensaje):
        esc.bib.renovar(esc.qj1, fecha)
    assert estado(esc.bib) == antes


def test_no_se_renueva_lo_que_no_esta_prestado(esc):
    with pytest.raises(ValueError, match="no está prestado"):
        esc.bib.renovar(esc.qj1, date(2026, 1, 10))


# ===================== Histórico =====================
@pytest.fixture
def con_historico(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))  # límite 31-ene
    esc.bib.prestar(esc.luis, esc.muy1, date(2026, 3, 1))  # límite 8-mar
    esc.bib.prestar(esc.eva, esc.alien1, date(2026, 3, 5))  # límite 8-mar
    esc.bib.devolver(esc.qj1, date(2026, 2, 5))  # 5 días
    esc.bib.devolver(esc.muy1, date(2026, 3, 12))  # 4 días
    return esc


def test_historico_iterable_y_ordenable(con_historico):
    esc = con_historico
    historico = esc.bib.historico
    assert isinstance(historico, Historico) and len(historico) == 3
    assert [p.ejemplar for p in historico] == [esc.qj1, esc.muy1, esc.alien1]
    orden = historico.ordenado_por_retraso(date(2026, 3, 20))  # Alien abierto: 12 días
    assert [p.ejemplar for p in orden] == [esc.alien1, esc.qj1, esc.muy1]
    assert [p.ejemplar for p in historico.con_retraso(date(2026, 3, 8))] == [esc.qj1, esc.muy1]


def test_historico_inmutable_y_foto(con_historico):
    esc = con_historico
    historico = esc.bib.historico
    with pytest.raises(AttributeError):
        historico._prestamos = ()
    with pytest.raises(TypeError):
        historico[0] = None
    esc.bib.prestar(esc.eva, esc.qj2, date(2026, 4, 1))  # Eva no tiene deudas
    assert len(historico) == 3
    assert esc.bib.historico == tuple(esc.bib.historico)
    with pytest.raises(TypeError):
        Historico(["no es un préstamo"])


# ===================== Informes =====================
def test_informe_completo(con_historico):
    esc = con_historico
    texto = esc.bib.informe_completo()
    assert texto.startswith("=== Biblioteca del barrio (Madrid) ===")
    assert "Alien [AL-0001] -> Eva Sánchez Gil (límite 08/03/2026)" in texto
    assert "Socios con deuda:\n  - Luis Martín Ruiz: 3,00 €\n  - Ana García López: 2,50 €" in texto
    assert "No hay avisos pendientes." in texto
    assert "Cargos acumulados: 5,50 € · cobrado: 0,00 €" in texto


def test_informes_son_funciones_puras_y_no_imprimen(capsys):
    assert informes.informe_prestados(()) == "No hay ejemplares prestados."
    assert informes.informe_deudores(()) == "No hay socios con deuda."
    assert informes.informe_avisos(()) == "No hay avisos pendientes."
    assert informes.multa_total(()) == Decimal("0.00")
    assert capsys.readouterr().out == ""


def test_demo_se_ejecuta(capsys):
    import main

    main.main()
    salida = capsys.readouterr().out
    assert "Error esperado" in salida
    assert "apartado para Eva" in salida and "Eva la recoge" in salida
    assert "=== Biblioteca del barrio (Madrid) ===" in salida
