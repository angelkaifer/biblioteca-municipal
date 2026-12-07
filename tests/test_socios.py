"""Socios: datos, edad y tipo, carnet, suspensión, baja y multas."""

from datetime import date
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca import Documento, EstadoSocio, TipoSocio


def test_socio_completo():
    ana = f.socio(documento="12345678Z", fecha_alta=date(2024, 1, 15))
    assert ana.nombre_completo == "Ana García López"
    assert ana.documento == Documento("12345678Z")
    assert ana.id is None and ana.numero_carnet is None  # Sin carnet hasta inscribirse.
    assert ana.caducidad_carnet == date(2029, 1, 15)  # alta + 5 años
    assert ana.estado is EstadoSocio.ACTIVO
    assert ana.multas_pendientes == Decimal("0.00")
    assert str(ana) == "Ana García López"


def test_al_inscribirse_recibe_numero_de_carnet():
    bib = f.biblioteca()
    ana, luis = f.socio(), f.socio("Luis")
    bib.registrar_socio(ana)
    bib.registrar_socio(luis)
    assert (ana.id, ana.numero_carnet, str(luis)) == (1, "000001", "[000002] Luis García López")


def test_caducidad_desde_un_29_de_febrero():
    assert f.socio(fecha_alta=date(2024, 2, 29)).caducidad_carnet == date(2029, 2, 28)


@pytest.mark.parametrize(
    ("fecha", "edad", "tipo"),
    [
        (date(2026, 5, 13), 13, TipoSocio.INFANTIL),  # la víspera del cumpleaños
        (date(2026, 5, 14), 14, TipoSocio.ADULTO),  # el día que cumple 14
        (date(2077, 5, 14), 65, TipoSocio.MAYOR),
    ],
)
def test_edad_y_tipo_se_calculan_a_una_fecha(fecha, edad, tipo):
    socio = f.socio(nacimiento=date(2012, 5, 14))
    assert socio.edad(fecha) == edad
    assert socio.tipo(fecha) is tipo


def test_limites_por_tipo():
    assert [t.limite_prestamos for t in TipoSocio] == [3, 5, 5]


@pytest.mark.parametrize(
    ("datos", "error"),
    [
        ({"documento": "12345678A"}, ValueError),
        ({"nacimiento": date(2100, 1, 1)}, ValueError),
        ({"nacimiento": date(1850, 1, 1)}, ValueError),
        ({"contacto": "ana@ejemplo.es"}, TypeError),
        ({"apellidos": ""}, ValueError),
        ({"caducidad_carnet": date(2000, 1, 1), "fecha_alta": date(2024, 1, 1)}, ValueError),
    ],
)
def test_socio_datos_invalidos(datos, error):
    with pytest.raises(error):
        f.socio(**datos)


def test_cambiar_contacto_es_sustituirlo():
    ana = f.socio()
    ana.contacto = f.contacto("nueva@ejemplo.es")
    assert ana.contacto.email == "nueva@ejemplo.es"


def test_carnet_vigente_hasta_el_ultimo_dia():
    socio = f.socio(fecha_alta=date(2024, 1, 1), caducidad_carnet=date(2026, 6, 30))
    assert socio.carnet_vigente(date(2026, 6, 30))
    assert not socio.carnet_vigente(date(2026, 7, 1))
    assert "caducó el 30/06/2026" in socio.motivo_para_no_prestar(date(2026, 7, 1))


def test_suspension_vence_sola():
    socio = f.socio()
    socio.suspender(date(2026, 2, 10))
    assert socio.estado is EstadoSocio.SUSPENDIDO
    assert socio.esta_suspendido(date(2026, 2, 10))
    assert "suspendido hasta el 10/02/2026" in socio.motivo_para_no_prestar(date(2026, 2, 1))
    assert not socio.esta_suspendido(date(2026, 2, 11))
    assert socio.motivo_para_no_prestar(date(2026, 2, 11)) is None


def test_reactivar():
    socio = f.socio()
    socio.suspender(date(2026, 2, 10))
    socio.reactivar()
    assert socio.estado is EstadoSocio.ACTIVO and socio.suspendido_hasta is None


def test_baja_es_irreversible():
    socio = f.socio()
    socio.dar_de_baja()
    assert "de baja" in socio.motivo_para_no_prestar(date(2026, 1, 1))
    with pytest.raises(ValueError, match="de baja"):
        socio.reactivar()
    with pytest.raises(ValueError, match="de baja"):
        socio.suspender(date(2026, 2, 1))


def test_multas_y_abono():
    socio = f.socio()
    socio.cargar_multa(Decimal("2.50"))
    socio.cargar_multa(Decimal("3.00"))
    assert "multas pendientes de 5,50 €" in socio.motivo_para_no_prestar(date(2026, 1, 1))
    assert socio.abonar(Decimal("5.00")) == Decimal("0.50")
    assert socio.abonar(Decimal("0.50")) == Decimal("0.00")
    assert socio.motivo_para_no_prestar(date(2026, 1, 1)) is None


@pytest.mark.parametrize(
    ("importe", "error", "mensaje"),
    [
        (Decimal("0"), ValueError, "mayor que 0"),
        (Decimal("9"), ValueError, "supera la deuda"),
        (Decimal("-1"), ValueError, "menor que 0"),
        (1, TypeError, "Decimal"),
    ],
)
def test_abono_invalido_no_cambia_la_deuda(importe, error, mensaje):
    socio = f.socio()
    socio.cargar_multa(Decimal("2.50"))
    with pytest.raises(error, match=mensaje):
        socio.abonar(importe)
    assert socio.multas_pendientes == Decimal("2.50")


def test_orden_de_los_motivos():
    # Si hay varios problemas, se informa del más grave: baja > suspensión > carnet > multas.
    socio = f.socio(fecha_alta=date(2024, 1, 1), caducidad_carnet=date(2025, 1, 1))
    socio.cargar_multa(Decimal("1"))
    assert "caducó" in socio.motivo_para_no_prestar(date(2026, 1, 1))
    socio.suspender(date(2026, 12, 31))
    assert "suspendido" in socio.motivo_para_no_prestar(date(2026, 1, 1))
