"""Devoluciones: multas, tope por valor de reposición, ejemplar dañado y pagos con recibo."""

from datetime import date
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca import EstadoFisico, Pago


# --- multas calculadas a mano ---
@pytest.mark.parametrize(
    ("copia", "salida", "devolucion", "retraso", "multa"),
    [
        ("qj1", date(2026, 1, 10), date(2026, 2, 5), 5, "2.50"),  # 5 × 0,50
        ("muy1", date(2026, 3, 1), date(2026, 3, 12), 4, "3.00"),  # 4 × 0,75
        ("qj1", date(2026, 1, 10), date(2026, 1, 31), 0, "0.00"),  # en plazo
    ],
)
def test_multas_calculadas_a_mano(esc, copia, salida, devolucion, retraso, multa):
    ejemplar = getattr(esc, copia)
    esc.bib.prestar(esc.ana, ejemplar, salida)
    cerrado = esc.bib.devolver(ejemplar, devolucion)
    assert cerrado.retraso() == retraso
    assert cerrado.multa == Decimal(multa)
    assert esc.ana.multas_pendientes == Decimal(multa)
    assert not esc.bib.esta_prestado(ejemplar)


def test_tope_es_el_valor_de_reposicion_del_ejemplar(esc):
    esc.qj2.valor_reposicion = Decimal("8.50")  # copia de bolsillo
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.prestar(esc.luis, esc.qj2, date(2026, 1, 10))
    # 90 días de retraso × 0,50 = 45 €; cada copia topa en su propio valor.
    assert esc.bib.devolver(esc.qj1, date(2026, 5, 1)).multa == Decimal("20.00")
    assert esc.bib.devolver(esc.qj2, date(2026, 5, 1)).multa == Decimal("8.50")


def test_devuelto_danado_cobra_la_reposicion_y_retira_la_copia(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    cerrado = esc.bib.devolver(esc.qj1, date(2026, 1, 20), EstadoFisico.DANADO)
    assert cerrado.multa == Decimal("20.00")
    assert cerrado.estado_al_devolver is EstadoFisico.DANADO
    assert "dañado: reposición" in str(cerrado)
    assert esc.qj1.estado_fisico is EstadoFisico.DANADO
    assert not esc.qj1.prestable


def test_devuelto_desgastado_actualiza_el_estado(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    cerrado = esc.bib.devolver(esc.qj1, date(2026, 1, 20), EstadoFisico.DESGASTADO)
    assert cerrado.multa == Decimal("0.00")
    assert esc.qj1.estado_fisico is EstadoFisico.DESGASTADO


def test_sin_estado_vuelve_como_salio(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    assert esc.bib.devolver(esc.qj1, date(2026, 1, 20)).estado_al_devolver is EstadoFisico.BUENO


# --- errores que no deben cambiar nada ---
def test_un_ejemplar_no_mejora_al_devolverlo(esc, estado):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    antes = estado(esc.bib)
    with pytest.raises(ValueError, match="salió bueno y no puede volver nuevo"):
        esc.bib.devolver(esc.qj1, date(2026, 1, 20), EstadoFisico.NUEVO)
    assert estado(esc.bib) == antes


@pytest.mark.parametrize(
    ("fecha", "estado_fisico", "error", "mensaje"),
    [
        (date(2026, 1, 9), None, ValueError, "anterior a la salida"),
        (date(2026, 1, 20), "Dañado", TypeError, "EstadoFisico"),
    ],
)
def test_devolucion_invalida(esc, estado, fecha, estado_fisico, error, mensaje):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    antes = estado(esc.bib)
    with pytest.raises(error, match=mensaje):
        esc.bib.devolver(esc.qj1, fecha, estado_fisico)
    assert estado(esc.bib) == antes


def test_devolver_algo_no_prestado_o_dos_veces(esc, estado):
    antes = estado(esc.bib)
    with pytest.raises(ValueError, match="no estaba prestado"):
        esc.bib.devolver(esc.qj1, date(2026, 1, 1))
    assert estado(esc.bib) == antes
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.devolver(esc.qj1, date(2026, 2, 5))
    with pytest.raises(ValueError, match="no estaba prestado"):
        esc.bib.devolver(esc.qj1, date(2026, 2, 6))


# --- pagos con recibo ---
def test_pagar_deja_recibo_y_permite_volver_a_pedir(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.devolver(esc.qj1, date(2026, 2, 5))  # 2,50 €
    pago = esc.bib.pagar_multa(esc.ana, Decimal("2.5"), date(2026, 2, 5))
    assert isinstance(pago, Pago)
    assert pago.importe == Decimal("2.50") and pago.concepto == "Multas por retraso"
    assert esc.bib.pagos == (pago,) and esc.bib.pagos_de(esc.ana) == (pago,)
    assert str(pago) == "05/02/2026 · Ana García López · 2,50 € · Multas por retraso"
    assert esc.bib.prestar(esc.ana, esc.qj2, date(2026, 2, 6)).socio is esc.ana


def test_pago_parcial(esc):
    esc.ana.cargar_multa(Decimal("3.00"))
    esc.bib.pagar_multa(esc.ana, Decimal("1.00"), date(2026, 1, 1), "Pago a cuenta")
    assert esc.ana.multas_pendientes == Decimal("2.00")


@pytest.mark.parametrize(
    ("importe", "concepto", "error"),
    [
        (Decimal("9"), "Multas", ValueError),
        (Decimal("0"), "Multas", ValueError),
        (2.5, "Multas", TypeError),
        (Decimal("1"), " ", ValueError),
    ],
)
def test_pago_invalido_no_deja_recibo_ni_cambia_la_deuda(esc, estado, importe, concepto, error):
    esc.ana.cargar_multa(Decimal("2.50"))
    antes = estado(esc.bib)
    with pytest.raises(error):
        esc.bib.pagar_multa(esc.ana, importe, date(2026, 1, 1), concepto)
    assert estado(esc.bib) == antes


def test_el_total_acumulado_no_baja_al_pagar(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.devolver(esc.qj1, date(2026, 2, 5))
    esc.bib.pagar_multa(esc.ana, Decimal("2.50"), date(2026, 2, 5))
    assert esc.bib.multa_total_acumulada() == Decimal("2.50")
    assert esc.bib.informe_multa_total() == "Cargos acumulados: 2,50 € · cobrado: 2,50 €"


def test_recibo_inmutable():
    pago = Pago(f.socio(), Decimal("1"), date(2026, 1, 1), "Multas")
    with pytest.raises(AttributeError):
        pago.importe = Decimal("0")
