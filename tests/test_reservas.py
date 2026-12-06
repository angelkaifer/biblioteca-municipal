"""Lista de espera por obra y avisos de reserva."""

from datetime import date
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca import AvisoReserva, EstadoFisico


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


def test_cualquier_copia_que_vuelva_sirve(agotado):
    esc = agotado
    esc.bib.reservar(esc.eva, esc.quijote)
    esc.bib.devolver(esc.qj2, date(2026, 1, 20))  # vuelve la copia de Luis, no la de Ana
    nuevo = esc.bib.prestamo_activo(esc.qj2)
    assert nuevo.socio is esc.eva and nuevo.fecha_salida == date(2026, 1, 20)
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
    assert esc.bib.prestamo_activo(nueva).socio is esc.eva


def test_copia_devuelta_danada_no_se_ofrece(agotado):
    esc = agotado
    esc.bib.reservar(esc.eva, esc.quijote)
    esc.bib.devolver(esc.qj1, date(2026, 1, 20), EstadoFisico.DANADO)
    assert esc.bib.prestamo_activo(esc.qj1) is None
    assert esc.bib.lista_espera(esc.quijote) == (esc.eva,)


# --- avisos: el primero de la cola no puede llevárselo ---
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


def test_recibe_un_aviso_y_la_copia_queda_apartada(con_aviso):
    esc = con_aviso
    (aviso,) = esc.bib.avisos_de(esc.eva)
    assert isinstance(aviso, AvisoReserva)
    assert aviso.ejemplar is esc.qj1 and aviso.socio is esc.eva
    assert aviso.fecha_limite == date(2026, 1, 23)  # 20-ene + 3 días
    assert "multas pendientes de 1,00 €" in aviso.motivo
    assert "Aviso para Eva Sánchez Gil" in str(aviso)
    assert esc.bib.esta_apartado(esc.qj1) and not esc.bib.esta_prestado(esc.qj1)
    assert esc.bib.lista_espera(esc.quijote) == (esc.leo,)
    with pytest.raises(ValueError, match="apartado para Eva"):
        esc.bib.prestar(esc.leo, esc.qj1, date(2026, 1, 21))


def test_aceptar_sin_resolver_falla_y_el_aviso_sigue(con_aviso):
    esc = con_aviso
    with pytest.raises(ValueError, match="Resuélvelo antes de aceptar"):
        esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 21))
    assert esc.bib.esta_apartado(esc.qj1)


def test_paga_y_acepta(con_aviso):
    esc = con_aviso
    esc.bib.pagar_multa(esc.eva, Decimal("1.00"), date(2026, 1, 21))
    prestamo = esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 22))
    assert prestamo.fecha_limite == date(2026, 2, 12)
    assert not esc.bib.esta_apartado(esc.qj1)


def test_renunciar_pasa_al_siguiente(con_aviso):
    esc = con_aviso
    esc.bib.renunciar_reserva(esc.eva, esc.qj1, date(2026, 1, 21))
    assert esc.bib.prestamo_activo(esc.qj1).socio is esc.leo
    assert esc.bib.avisos == ()


def test_caducidad_del_aviso(con_aviso):
    esc = con_aviso
    esc.bib.pagar_multa(esc.eva, Decimal("1.00"), date(2026, 1, 24))
    with pytest.raises(ValueError, match="caducó el 23/01/2026"):
        esc.bib.aceptar_reserva(esc.eva, esc.qj1, date(2026, 1, 24))
    assert esc.bib.liberar_avisos_caducados(date(2026, 1, 23)) == ()
    (retirado,) = esc.bib.liberar_avisos_caducados(date(2026, 1, 24))
    assert retirado.socio is esc.eva
    assert esc.bib.prestamo_activo(esc.qj1).socio is esc.leo


def test_solo_decide_quien_tiene_el_aviso(con_aviso):
    esc = con_aviso
    with pytest.raises(ValueError, match="no tiene .* apartado"):
        esc.bib.aceptar_reserva(esc.leo, esc.qj1, date(2026, 1, 21))
    with pytest.raises(ValueError, match="anterior al aviso"):
        esc.bib.renunciar_reserva(esc.eva, esc.qj1, date(2026, 1, 19))
    with pytest.raises(ValueError, match="ya tiene una copia de 'Don Quijote de la Mancha' apartada"):
        esc.bib.reservar(esc.eva, esc.quijote)
    assert esc.bib.esta_apartado(esc.qj1)


def test_motivo_por_limite_de_prestamos(esc):
    """El aviso sirve para cualquier motivo: aquí, el límite de un socio infantil."""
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
    assert "límite de socio infantil" in esc.bib.avisos_de(nino)[0].motivo
    esc.bib.devolver(copias[0], date(2026, 1, 16))  # devuelve un cuento y acepta
    assert esc.bib.aceptar_reserva(nino, esc.qj1, date(2026, 1, 16)).socio is nino


def test_aviso_inmutable(con_aviso):
    aviso = con_aviso.bib.avisos[0]
    with pytest.raises(AttributeError):
        aviso.motivo = "otro"
