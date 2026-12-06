"""Condiciones del socio: la política que las decide y cómo las aplica la Biblioteca.

Incluye lo que el portal del socio necesita: por qué no se puede renovar, sus listas de
espera con su puesto y el cambio de contacto.
"""

from dataclasses import dataclass
from datetime import date, timedelta

import pytest

import fabricas as f
from biblioteca.dominio.condiciones import Condiciones, PoliticaPorTipo, PoliticaSocio
from biblioteca.dominio.errores import NoEncontrado, ReglaIncumplida

HOY = date(2026, 3, 10)


@dataclass
class PoliticaFija:
    """Política de prueba: las mismas condiciones para todos (como hará un plan de membresía)."""

    limite: int = 1
    renovaciones: int = 0
    dias: int = 5

    def condiciones(self, socio, fecha):
        return Condiciones(self.limite, self.renovaciones, self.dias, "plan de prueba")


def _con_politica(esc, politica):
    """La biblioteca del escenario, con otra política sobre el mismo almacén."""
    return f.Biblioteca("Biblioteca del barrio", "Madrid", uow=esc.bib._uow, politica=politica)


# ===================== Condiciones =====================
def test_condiciones_validas():
    c = Condiciones(5, 1, 3, " socio adulto ")
    assert (c.limite_prestamos, c.renovaciones, c.dias_para_recoger, c.motivo) == (5, 1, 3, "socio adulto")


@pytest.mark.parametrize("datos, error", [
    ((-1, 1, 3, "x"), ValueError), ((5, 2, 3, "x"), ValueError), ((5, 1, 0, "x"), ValueError),
    ((5, 1, 3, " "), ValueError), ((True, 1, 3, "x"), TypeError), ((5, 1, 3, None), TypeError),
])
def test_condiciones_no_validas(datos, error):
    with pytest.raises(error):
        Condiciones(*datos)


def test_las_condiciones_son_inmutables():
    with pytest.raises(AttributeError):
        Condiciones(5, 1, 3, "x").limite_prestamos = 9


@pytest.mark.parametrize("nacimiento, limite, motivo", [
    (date(2016, 1, 1), 3, "socio infantil"), (date(1990, 1, 1), 5, "socio adulto"), (date(1950, 1, 1), 5, "socio mayor"),
])
def test_politica_por_tipo_es_la_regla_de_siempre(nacimiento, limite, motivo):
    condiciones = PoliticaPorTipo().condiciones(f.socio(nacimiento=nacimiento), HOY)
    assert condiciones == Condiciones(limite, 1, 3, motivo)


def test_la_biblioteca_exige_una_politica():
    assert isinstance(PoliticaFija(), PoliticaSocio)
    with pytest.raises(TypeError, match="La política"):
        f.Biblioteca("B", "M", uow=f.UnidadDeTrabajoEnMemoria(), politica="todo gratis")


def test_por_defecto_las_condiciones_salen_del_tipo(esc):
    assert esc.bib.condiciones(esc.ana, HOY) == Condiciones(5, 1, 3, "socio adulto")


# ===================== La política manda =====================
def test_el_limite_de_prestamos_lo_pone_la_politica(esc):
    bib = _con_politica(esc, PoliticaFija(limite=1))
    bib.prestar(esc.ana, esc.qj1, HOY)
    with pytest.raises(ReglaIncumplida, match=r"ya tiene 1 préstamos activos \(límite de plan de prueba\)"):
        bib.prestar(esc.ana, esc.muy1, HOY)


def test_sin_renovaciones_en_sus_condiciones_no_renueva(esc):
    bib = _con_politica(esc, PoliticaFija(limite=5, renovaciones=0))
    prestamo = bib.prestar(esc.ana, esc.qj1, HOY)
    assert bib.motivo_para_no_renovar(prestamo, HOY) == "Las condiciones de Ana García López no permiten renovar"
    with pytest.raises(ReglaIncumplida, match="no permiten renovar"):
        bib.renovar(esc.qj1, HOY)


def test_los_dias_para_recoger_los_pone_la_politica(esc):
    bib = _con_politica(esc, PoliticaFija(limite=5, dias=5))
    bib.prestar(esc.ana, esc.qj1, HOY)
    bib.prestar(esc.eva, esc.qj2, HOY)
    bib.reservar(esc.luis, esc.quijote, HOY)
    bib.suspender_socio(esc.luis, HOY + timedelta(days=30), HOY)  # No puede llevársela: se le aparta.
    bib.devolver(esc.qj1, HOY + timedelta(days=1))
    # Devuelta el 11/03 + 5 días de su política = 16/03 (con la de siempre serían 3: 14/03).
    assert bib.avisos_de(esc.luis)[0].fecha_limite == date(2026, 3, 16)


# ===================== Lo que muestra el portal =====================
def test_motivo_para_no_renovar(esc):
    prestamo = esc.bib.prestar(esc.ana, esc.qj1, HOY)
    assert esc.bib.motivo_para_no_renovar(prestamo, HOY) is None
    esc.bib.prestar(esc.eva, esc.alien1, HOY)
    esc.bib.reservar(esc.luis, esc.alien, HOY)  # Alguien espera otra obra: no le afecta.
    assert esc.bib.motivo_para_no_renovar(prestamo, HOY) is None
    esc.bib.renovar(esc.qj1, HOY)
    assert "ya se renovó" in esc.bib.motivo_para_no_renovar(prestamo, HOY)


def test_no_renueva_si_alguien_espera_o_si_vencio(esc):
    prestamo = esc.bib.prestar(esc.ana, esc.qj1, HOY)
    esc.bib.prestar(esc.eva, esc.qj2, HOY)
    esc.bib.reservar(esc.luis, esc.quijote, HOY)
    assert esc.bib.motivo_para_no_renovar(prestamo, HOY) == "'Don Quijote de la Mancha' tiene socios en lista de espera"
    esc.bib.cancelar_reserva(esc.luis, esc.quijote)
    # Plazo de 21 días: el 31/03 aún se puede; el 01/04 ya venció.
    assert esc.bib.motivo_para_no_renovar(prestamo, date(2026, 3, 31)) is None
    assert "venció el 31/03/2026" in esc.bib.motivo_para_no_renovar(prestamo, date(2026, 4, 1))


def test_no_renueva_con_multas(esc):
    prestamo = esc.bib.prestar(esc.ana, esc.qj1, HOY)
    esc.bib.prestar(esc.ana, esc.alien1, HOY)
    esc.bib.devolver(esc.alien1, HOY + timedelta(days=5))  # 3 días de plazo: 2 de retraso a 1 € = 2 €.
    assert esc.ana.multas_pendientes == 2
    assert "multas" in esc.bib.motivo_para_no_renovar(prestamo, HOY + timedelta(days=5))


def test_reservas_del_socio_con_su_puesto(esc):
    for socio, copia in ((esc.ana, esc.qj1), (esc.eva, esc.qj2), (esc.ana, esc.alien1)):
        esc.bib.prestar(socio, copia, HOY)
    esc.bib.reservar(esc.eva, esc.alien, HOY)
    esc.bib.reservar(esc.luis, esc.alien, HOY)
    esc.bib.reservar(esc.luis, esc.quijote, HOY)
    reservas = esc.bib.reservas_de(esc.luis)
    # Por título: Alien (2.º de 2) y Don Quijote (1.º de 1).
    assert [(r.obra.titulo, r.posicion, r.en_cola) for r in reservas] == [("Alien", 2, 2), ("Don Quijote de la Mancha", 1, 1)]
    assert esc.bib.reservas_de(esc.ana) == ()


def test_reservas_de_un_socio_no_registrado(esc):
    with pytest.raises(NoEncontrado):
        esc.bib.reservas_de(f.socio())


def test_cambiar_contacto_conserva_la_direccion(esc):
    direccion = esc.ana.contacto.direccion
    esc.bib.cambiar_contacto(esc.ana, "Ana.Nueva@Ejemplo.es", "+34 611 222 333")
    assert (esc.ana.contacto.email, esc.ana.contacto.telefono) == ("ana.nueva@ejemplo.es", "611222333")
    assert esc.ana.contacto.direccion == direccion
    esc.bib.cambiar_contacto(esc.ana, "ana.nueva@ejemplo.es", None)
    assert esc.ana.contacto.telefono is None


@pytest.mark.parametrize("email, telefono", [("no es un email", None), ("ana@ejemplo.es", "12345")])
def test_cambiar_contacto_con_datos_malos_no_cambia_nada(esc, email, telefono):
    antes = esc.ana.contacto
    with pytest.raises(ValueError):
        esc.bib.cambiar_contacto(esc.ana, email, telefono)
    assert esc.ana.contacto == antes
