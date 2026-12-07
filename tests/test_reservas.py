"""Lista de espera por obra y turno: copia apartada, aceptar, recoger, renunciar o caducar."""

from datetime import date
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca import AvisoReserva, EstadoFisico
from biblioteca.dominio.reservas import AjustesReservas


@pytest.fixture
def agotado(esc):
    """Las dos copias del Quijote prestadas (Ana: QJ-0001, Luis: QJ-0002)."""
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.prestar(esc.luis, esc.qj2, date(2026, 1, 12))
    return esc


def test_solo_se_reserva_si_no_hay_copias_libres(esc):
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    with pytest.raises(ValueError, match="tiene copias disponibles"):
        esc.bib.reservar(esc.eva, esc.quijote)
    esc.bib.prestar(esc.luis, esc.qj2, date(2026, 1, 10))
    assert esc.bib.reservar(esc.eva, esc.quijote) == 1


def test_cualquier_copia_que_vuelva_sirve_y_nunca_se_presta_sola(agotado):
    esc = agotado
    esc.bib.reservar(esc.eva, esc.quijote)
    esc.bib.devolver(esc.qj2, date(2026, 1, 20))  # vuelve la copia de Luis, no la de Ana
    assert esc.bib.prestamo_activo(esc.qj2) is None  # Eva puede llevársela, pero no se le presta sola.
    (aviso,) = esc.bib.avisos_de(esc.eva)
    assert aviso.ejemplar is esc.qj2 and not aviso.aceptado
    assert esc.bib.lista_espera(esc.quijote) == ()


def test_reservas_invalidas(agotado, estado):
    esc = agotado
    esc.bib.reservar(esc.eva, esc.quijote)
    antes = estado(esc.bib)
    with pytest.raises(ValueError, match="ya tiene una copia"):
        esc.bib.reservar(esc.ana, esc.quijote)
    with pytest.raises(ValueError, match="ya está en la lista"):
        esc.bib.reservar(esc.eva, esc.quijote)
    with pytest.raises(ValueError, match="no está registrado"):
        esc.bib.reservar(f.socio("Intruso", "X"), esc.quijote)
    with pytest.raises(TypeError):
        esc.bib.reservar(esc.eva, esc.qj1)  # se reserva la obra, no la copia
    assert estado(esc.bib) == antes


def test_no_se_reserva_una_obra_sin_copias_para_prestamo(esc):
    esc.muy1.solo_sala = True
    with pytest.raises(ValueError, match="no tiene ejemplares para préstamo"):
        esc.bib.reservar(esc.ana, esc.muy)


def test_no_se_reserva_sin_la_edad_minima(esc):
    joven = f.socio("Leo", "Pérez Gil", nacimiento=date(2015, 1, 1))
    esc.bib.registrar_socio(joven)
    esc.bib.prestar(esc.ana, esc.alien1, date(2026, 1, 10))
    with pytest.raises(ValueError, match="tiene 11 años"):
        esc.bib.reservar(joven, esc.alien, date(2026, 1, 11))


def test_cancelar_reserva(agotado):
    esc = agotado
    esc.bib.reservar(esc.eva, esc.quijote)
    esc.bib.cancelar_reserva(esc.eva, esc.quijote)
    assert esc.bib.lista_espera(esc.quijote) == ()
    with pytest.raises(ValueError, match="no está en la lista"):
        esc.bib.cancelar_reserva(esc.eva, esc.quijote)


def test_copia_nueva_se_ofrece_a_la_cola(agotado):
    esc = agotado
    esc.bib.reservar(esc.eva, esc.quijote)
    nueva = f.ejemplar(esc.quijote, "QJ-0003", fecha_alta=date(2026, 1, 15))
    esc.bib.agregar_ejemplar(nueva)
    assert esc.bib.prestamo_activo(nueva) is None
    assert esc.bib.aviso_de_ejemplar(nueva).socio is esc.eva


def test_copia_devuelta_danada_no_se_ofrece(agotado):
    esc = agotado
    esc.bib.reservar(esc.eva, esc.quijote)
    esc.bib.devolver(esc.qj1, date(2026, 1, 20), EstadoFisico.DANADO)
    assert esc.bib.prestamo_activo(esc.qj1) is None
    assert esc.bib.lista_espera(esc.quijote) == (esc.eva,)


# --- turno: Eva es la primera (con 1,00 € de multa) y detrás va Leo; Ana devuelve el 20-ene ---
@pytest.fixture
def con_aviso(agotado):
    """Eva tiene 1,00 € de multa y es la primera; detrás va Leo. Ana devuelve el 20-ene."""
    esc = agotado
    esc.eva.cargar_multa(Decimal("1.00"))
    leo = f.socio("Leo", "Pérez Gil")
    esc.bib.registrar_socio(leo)
    esc.bib.reservar(esc.eva, esc.quijote)
    esc.bib.reservar(leo, esc.quijote)
    esc.bib.devolver(esc.qj1, date(2026, 1, 20))
    esc.leo = leo
    return esc


def test_le_toca_y_la_copia_queda_apartada_tres_dias_contando_hoy(con_aviso):
    esc = con_aviso
    (aviso,) = esc.bib.avisos_de(esc.eva)
    assert isinstance(aviso, AvisoReserva)
    assert aviso.ejemplar is esc.qj1 and aviso.socio is esc.eva and aviso.fecha == date(2026, 1, 20)
    # A mano: 3 días contando el 20 -> 20, 21 y 22; el 23 ya caducó.
    assert aviso.fecha_limite == date(2026, 1, 22) and not aviso.aceptado
    assert [aviso.dias_restantes(date(2026, 1, d)) for d in (20, 21, 22, 23)] == [3, 2, 1, 0]
    assert "tiene hasta el 22/01/2026 para aceptarlo" in str(aviso)
    assert "multas pendientes de 1,00 €" in esc.bib.impedimento_para_recoger(aviso, date(2026, 1, 21))
    assert esc.bib.esta_apartado(esc.qj1) and not esc.bib.esta_prestado(esc.qj1)
    assert esc.bib.lista_espera(esc.quijote) == (esc.leo,)
    with pytest.raises(ValueError, match="apartado para Eva"):
        esc.bib.prestar(esc.leo, esc.qj1, date(2026, 1, 21))


def test_aceptar_aunque_tenga_impedimentos_no_es_un_prestamo(con_aviso):
    esc = con_aviso
    aceptado = esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 21))
    # A mano: acepta el 21 y tiene 3 días más para recogerla -> hasta el 24.
    assert aceptado.aceptado and aceptado.aceptado_el == date(2026, 1, 21)
    assert aceptado.fecha_limite == date(2026, 1, 24)
    assert esc.bib.aviso_de_ejemplar(esc.qj1) is aceptado
    assert esc.bib.prestamo_activo(esc.qj1) is None
    assert "aceptado el 21/01/2026, puede recogerlo hasta el 24/01/2026" in str(aceptado)
    with pytest.raises(ValueError, match="Ya aceptó"):
        esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 22))


def test_no_se_lo_lleva_sin_resolver_el_impedimento(con_aviso):
    esc = con_aviso
    esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 21))
    with pytest.raises(ValueError, match="multas pendientes"):
        esc.bib.prestar(esc.eva, esc.qj1, date(2026, 1, 22))
    assert esc.bib.esta_apartado(esc.qj1)


def test_paga_y_la_recoge_el_prestamo_empieza_ese_dia(con_aviso):
    esc = con_aviso
    esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 21))
    esc.bib.pagar_multa(esc.eva, Decimal("1.00"), date(2026, 1, 24))
    prestamo = esc.bib.prestar(esc.eva, esc.qj1, date(2026, 1, 24))
    # A mano: sale el 24-ene, libro de 21 días -> 14-feb (no desde el 20, cuando quedó libre).
    assert prestamo.fecha_salida == date(2026, 1, 24) and prestamo.fecha_limite == date(2026, 2, 14)
    assert prestamo.desde_lista
    assert not esc.bib.esta_apartado(esc.qj1)


def test_ir_al_mostrador_sin_aceptar_es_aceptar_y_recoger(con_aviso):
    esc = con_aviso
    esc.bib.pagar_multa(esc.eva, Decimal("1.00"), date(2026, 1, 21))
    prestamo = esc.bib.prestar(esc.eva, esc.qj1, date(2026, 1, 21))
    assert prestamo.socio is esc.eva and prestamo.desde_lista and esc.bib.avisos == ()


def test_renunciar_pasa_al_siguiente(con_aviso):
    esc = con_aviso
    esc.bib.renunciar_reserva(esc.eva, esc.qj1, date(2026, 1, 21))
    assert esc.bib.prestamo_activo(esc.qj1) is None
    (aviso,) = esc.bib.avisos
    assert aviso.socio is esc.leo and aviso.fecha == date(2026, 1, 21)


def test_caduca_si_no_acepta_y_pasa_al_siguiente(con_aviso):
    esc = con_aviso
    with pytest.raises(ValueError, match="acabó el 22/01/2026"):
        esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 23))
    assert esc.bib.liberar_avisos_caducados(date(2026, 1, 22)) == ()
    (retirado,) = esc.bib.liberar_avisos_caducados(date(2026, 1, 23))
    assert retirado.socio is esc.eva
    assert esc.bib.aviso_de_ejemplar(esc.qj1).socio is esc.leo
    assert esc.eva not in esc.bib.lista_espera(esc.quijote)  # Pierde el turno: no vuelve a la cola.


def test_caduca_si_acepta_pero_no_la_recoge(con_aviso):
    esc = con_aviso
    esc.bib.pagar_multa(esc.eva, Decimal("1.00"), date(2026, 1, 20))
    esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 22))  # último día para aceptar
    assert esc.bib.liberar_avisos_caducados(date(2026, 1, 25)) == ()  # 22 + 3 = 25, aún vale
    with pytest.raises(ValueError, match="acabó el 25/01/2026"):
        esc.bib.prestar(esc.eva, esc.qj1, date(2026, 1, 26))
    (retirado,) = esc.bib.liberar_avisos_caducados(date(2026, 1, 26))
    assert retirado.aceptado and esc.bib.aviso_de_ejemplar(esc.qj1).socio is esc.leo


def test_solo_decide_quien_tiene_el_aviso(con_aviso):
    esc = con_aviso
    with pytest.raises(ValueError, match="no tiene .* apartado"):
        esc.bib.aceptar_reserva(esc.leo, esc.qj1, date(2026, 1, 21))
    with pytest.raises(ValueError, match="anterior al aviso"):
        esc.bib.renunciar_reserva(esc.eva, esc.qj1, date(2026, 1, 19))
    with pytest.raises(ValueError, match="anterior al aviso"):
        esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 19))
    with pytest.raises(ValueError, match="ya tiene una copia de 'Don Quijote de la Mancha' apartada"):
        esc.bib.reservar(esc.eva, esc.quijote)
    assert esc.bib.esta_apartado(esc.qj1)


def test_impedimento_por_limite_de_prestamos(esc):
    """Cualquier impedimento sirve: aquí, el límite de un socio infantil."""
    nino = f.socio("Leo", "Pérez Gil", nacimiento=date(2016, 6, 1))
    esc.bib.registrar_socio(nino)
    cuentos = [f.libro(f"Cuento {i}") for i in range(3)]
    esc.bib.agregar_obras(*cuentos)
    copias = [f.ejemplar(c) for c in cuentos]
    esc.bib.agregar_ejemplares(*copias)
    esc.bib.prestar(esc.ana, esc.qj1, date(2026, 1, 10))
    esc.bib.prestar(esc.luis, esc.qj2, date(2026, 1, 10))
    esc.bib.reservar(nino, esc.quijote)
    for copia in copias:
        esc.bib.prestar(nino, copia, date(2026, 1, 10))
    esc.bib.devolver(esc.qj1, date(2026, 1, 15))
    (aviso,) = esc.bib.avisos_de(nino)
    assert "límite de socio infantil" in esc.bib.impedimento_para_recoger(aviso, date(2026, 1, 15))
    esc.bib.devolver(copias[0], date(2026, 1, 16))  # devuelve un cuento y la recoge
    assert esc.bib.impedimento_para_recoger(aviso, date(2026, 1, 16)) is None
    assert esc.bib.prestar(nino, esc.qj1, date(2026, 1, 16)).socio is nino


def test_aviso_inmutable(con_aviso):
    aviso = con_aviso.bib.avisos[0]
    with pytest.raises(AttributeError):
        aviso.fecha_limite = date(2027, 1, 1)


def test_aviso_restaurar_valida_el_orden_de_fechas(con_aviso):
    esc = con_aviso
    restaurado = AvisoReserva.restaurar(esc.qj1, esc.eva, date(2026, 1, 20), fecha_limite=date(2026, 1, 24),
                                        aceptado_el=date(2026, 1, 21))
    assert restaurado.aceptado and restaurado.dias_restantes(date(2026, 1, 24)) == 1
    with pytest.raises(ValueError, match="en orden"):
        AvisoReserva.restaurar(esc.qj1, esc.eva, date(2026, 1, 20), fecha_limite=date(2026, 1, 19))
    with pytest.raises(ValueError, match="en orden"):
        AvisoReserva.restaurar(esc.qj1, esc.eva, date(2026, 1, 20), fecha_limite=date(2026, 1, 22),
                               aceptado_el=date(2026, 1, 23))
    with pytest.raises(ValueError, match="días para aceptar"):
        AvisoReserva(esc.qj1, esc.eva, date(2026, 1, 20), dias_para_aceptar=0)


# --- plazos de la biblioteca ---
def test_plazos_por_defecto_y_validacion():
    ajustes = AjustesReservas()
    assert (ajustes.dias_para_aceptar, ajustes.dias_para_recoger) == (3, 3)
    with pytest.raises(ValueError, match="entre 1 y 14|mayor|menor|al menos|como mucho"):
        AjustesReservas(dias_para_aceptar=15)
    with pytest.raises(ValueError):
        AjustesReservas(dias_para_recoger=0)
    with pytest.raises(TypeError):
        AjustesReservas(dias_para_aceptar="3")


def test_cambiar_plazos_afecta_a_los_turnos_nuevos(agotado):
    esc = agotado
    esc.bib.cambiar_plazos_reserva(dias_para_aceptar=1, dias_para_recoger=5)
    assert (esc.bib.plazos_reserva.dias_para_aceptar, esc.bib.plazos_reserva.dias_para_recoger) == (1, 5)
    esc.bib.reservar(esc.eva, esc.quijote)
    esc.bib.devolver(esc.qj1, date(2026, 1, 20))
    (aviso,) = esc.bib.avisos_de(esc.eva)
    assert aviso.fecha_limite == date(2026, 1, 20)  # 1 día: solo hoy
    assert esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 20)).fecha_limite == date(2026, 1, 25)
    with pytest.raises(ValueError):
        esc.bib.cambiar_plazos_reserva(dias_para_aceptar=0, dias_para_recoger=4)
    assert esc.bib.plazos_reserva.dias_para_recoger == 5  # atómico: no cambió ninguno
    with pytest.raises(ValueError, match="No se puede cambiar"):
        esc.bib.cambiar_plazos_reserva(otro=1)
