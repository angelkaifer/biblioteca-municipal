"""Gestión del catálogo y de socios: edición atómica, bajas, suspensiones, situación y páginas."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

import fabricas as f
from biblioteca import EstadoFisico
from biblioteca.aplicacion.paginacion import LIMITE_MAXIMO
from biblioteca.aplicacion.puertos import CampoBusqueda, FiltroObras
from biblioteca.aplicacion.servicio import SituacionEjemplar
from biblioteca.dominio.cuentas import Rol
from biblioteca.dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida
from biblioteca.dominio.socios import EstadoSocio

HOY = date(2026, 3, 10)


# --- errores con significado ---
def test_los_errores_nuevos_siguen_siendo_value_error(esc):
    with pytest.raises(ValueError):
        esc.bib.obtener_obra(999)
    with pytest.raises(NoEncontrado, match="No existe la obra con id 999"):
        esc.bib.obtener_obra(999)


def test_duplicado_y_regla_incumplida(esc):
    with pytest.raises(Duplicado):
        esc.bib.agregar_obra(f.libro(isbn=f.ISBN_QUIJOTE))
    esc.bib.prestar(esc.ana, esc.qj1, HOY)
    with pytest.raises(ReglaIncumplida, match="ya está prestado"):
        esc.bib.prestar(esc.luis, esc.qj1, HOY)


def test_obtener_socio(esc):
    assert esc.bib.obtener_socio(esc.ana.id) is esc.ana
    with pytest.raises(NoEncontrado):
        esc.bib.obtener_socio(999)


# --- edición atómica ---
def test_modificar_obra_cambia_varios_campos(esc):
    esc.bib.modificar_obra(esc.quijote, titulo="El ingenioso hidalgo", materias=["Novela"])
    assert esc.bib.obtener_obra(esc.quijote.id).titulo == "El ingenioso hidalgo"
    assert esc.quijote.materias == frozenset({"Novela"})


def test_modificar_obra_es_atomica(esc):
    titulo = esc.quijote.titulo
    with pytest.raises(ValueError):
        esc.bib.modificar_obra(esc.quijote, titulo="Otro", anio=1200)  # El año falla: el título no cambia.
    assert esc.quijote.titulo == titulo


@pytest.mark.parametrize("campo", ["isbn", "id", "edad_minima_inventada"])
def test_no_se_edita_la_identidad(esc, campo):
    with pytest.raises(ValueError, match="No se puede cambiar"):
        esc.bib.modificar_obra(esc.quijote, **{campo: "x"})


def test_revista_no_cambia_el_anio(esc):
    with pytest.raises(ValueError, match="anio"):
        esc.bib.modificar_obra(esc.muy, anio=2020)


def test_sin_cambios_es_error(esc):
    with pytest.raises(ValueError, match="ningún cambio"):
        esc.bib.modificar_socio(esc.ana)


def test_renovar_carnet_con_modificar_socio(esc):
    esc.bib.modificar_socio(esc.ana, caducidad_carnet=date(2035, 1, 1))
    assert esc.bib.obtener_socio(esc.ana.id).caducidad_carnet == date(2035, 1, 1)


# --- ejemplares ---
def test_situacion_de_cada_copia(esc):
    esc.bib.prestar(esc.ana, esc.qj1, HOY)
    esc.bib.modificar_ejemplar(esc.muy1, solo_sala=True)
    esc.bib.modificar_ejemplar(esc.alien1, estado_fisico=EstadoFisico.DANADO)
    assert esc.bib.situacion(esc.qj1) is SituacionEjemplar.PRESTADO
    assert esc.bib.situacion(esc.qj2) is SituacionEjemplar.DISPONIBLE
    assert esc.bib.situacion(esc.muy1) is SituacionEjemplar.SOLO_SALA
    assert esc.bib.situacion(esc.alien1) is SituacionEjemplar.EN_REPARACION


def test_reparar_una_copia_la_ofrece_a_la_cola(esc):
    esc.bib.prestar(esc.ana, esc.alien1, HOY)
    esc.bib.reservar(esc.luis, esc.alien, HOY)
    esc.bib.devolver(esc.alien1, HOY, estado=EstadoFisico.DANADO)  # Dañada: no pasa a Luis.
    assert esc.bib.prestamo_activo(esc.alien1) is None
    esc.bib.modificar_ejemplar(esc.alien1, estado_fisico=EstadoFisico.BUENO)  # Reparada.
    prestamo = esc.bib.prestamo_activo(esc.alien1)
    assert prestamo is not None and prestamo.socio is esc.luis


def test_baja_de_ejemplar(esc):
    esc.bib.dar_de_baja_ejemplar(esc.qj2)
    assert esc.bib.situacion(esc.qj2) is SituacionEjemplar.BAJA
    with pytest.raises(ReglaIncumplida, match="ya está dado de baja"):
        esc.bib.dar_de_baja_ejemplar(esc.qj2)


def test_no_se_da_de_baja_una_copia_prestada(esc):
    esc.bib.prestar(esc.ana, esc.qj1, HOY)
    with pytest.raises(ReglaIncumplida, match="está prestado"):
        esc.bib.dar_de_baja_ejemplar(esc.qj1)
    assert not esc.qj1.de_baja


# --- socios ---
def test_suspender_y_reactivar(esc):
    hasta = date.today() + timedelta(days=10)
    esc.bib.suspender_socio(esc.ana, hasta)
    assert esc.ana.estado is EstadoSocio.SUSPENDIDO
    esc.bib.reactivar_socio(esc.ana)
    assert esc.ana.estado is EstadoSocio.ACTIVO


def test_no_se_suspende_hacia_el_pasado(esc):
    with pytest.raises(ValueError, match="pasado"):
        esc.bib.suspender_socio(esc.ana, date(2000, 1, 1))


def test_baja_de_socio_lo_saca_de_colas_y_pasa_sus_avisos(esc):
    # Luis espera la película; Eva también, detrás.
    esc.bib.prestar(esc.ana, esc.alien1, HOY)
    esc.bib.reservar(esc.luis, esc.alien, HOY)
    esc.bib.reservar(esc.eva, esc.alien, HOY)
    esc.bib.suspender_socio(esc.luis, date.today() + timedelta(days=30))
    esc.bib.devolver(esc.alien1, HOY)  # Luis no puede llevársela: se le aparta con aviso.
    assert [a.socio for a in esc.bib.avisos] == [esc.luis]
    esc.bib.dar_de_baja_socio(esc.luis, HOY)
    assert esc.luis.estado is EstadoSocio.BAJA
    assert esc.bib.prestamo_activo(esc.alien1).socio is esc.eva  # Su aviso pasa a Eva.


def test_baja_de_socio_con_prestamos_no_se_permite(esc):
    esc.bib.prestar(esc.ana, esc.qj1, HOY)
    with pytest.raises(ReglaIncumplida, match="1 préstamos sin devolver"):
        esc.bib.dar_de_baja_socio(esc.ana, HOY)
    assert esc.ana.estado is EstadoSocio.ACTIVO


def test_baja_de_socio_desactiva_su_cuenta(esc):
    from biblioteca.aplicacion.cuentas import ServicioCuentas

    cuentas = ServicioCuentas(esc.bib._uow, f.CifradorFalso())
    cuenta = cuentas.crear_cuenta_socio(esc.ana, "una contraseña larga", "ana@ejemplo.es")
    esc.bib.dar_de_baja_socio(esc.ana)
    assert not cuenta.activa
    assert cuentas.autenticar("ana@ejemplo.es", "una contraseña larga") is None


# --- páginas ---
def test_paginas_de_obras(esc):
    pagina = esc.bib.pagina_obras(desde=1, limite=1)
    assert [o.titulo for o in pagina.elementos] == ["Muy Interesante"]
    assert (pagina.total, pagina.desde, pagina.limite) == (3, 1, 1)


def test_pagina_de_busqueda_cuenta_todos_los_resultados(esc):
    pagina = esc.bib.filtrar_obras(FiltroObras("i", CampoBusqueda.TITULO), limite=1)
    assert len(pagina.elementos) == 1 and pagina.total == 3  # Quijote, Muy Interesante, Alien.


@pytest.mark.parametrize("desde, limite", [(-1, 10), (0, 0), (0, LIMITE_MAXIMO + 1)])
def test_pagina_fuera_de_rango(esc, desde, limite):
    with pytest.raises(ValueError):
        esc.bib.pagina_socios(desde, limite)


def test_paginas_de_prestamos_activos_y_de_un_socio(esc):
    esc.bib.prestar(esc.ana, esc.qj1, HOY)
    esc.bib.prestar(esc.luis, esc.qj2, HOY)
    esc.bib.devolver(esc.qj1, HOY + timedelta(days=1))
    assert esc.bib.pagina_prestamos().total == 2
    assert [p.socio for p in esc.bib.pagina_prestamos(solo_activos=True).elementos] == [esc.luis]
    assert len(esc.bib.prestamos_de(esc.ana)) == 1


# --- informes en datos ---
def test_deudores_y_resumen_calculados_a_mano(esc):
    esc.bib.prestar(esc.ana, esc.qj1, HOY)
    esc.bib.prestar(esc.luis, esc.muy1, HOY)
    # Libro: 21 días de plazo, 0,50 €/día. Devuelto 4 días tarde = 2,00 €.
    esc.bib.devolver(esc.qj1, HOY + timedelta(days=25))
    # Revista: 7 días de plazo, 0,75 €/día. Devuelta 2 días tarde = 1,50 €.
    esc.bib.devolver(esc.muy1, HOY + timedelta(days=9))
    esc.bib.pagar_multa(esc.luis, Decimal("1.00"), HOY + timedelta(days=9))
    assert esc.bib.deudores() == (esc.ana, esc.luis)  # 2,00 € y 0,50 €.
    assert esc.bib.resumen_cargos() == (Decimal("3.50"), Decimal("1.00"))


def test_la_cuenta_de_bibliotecario_no_lleva_socio(esc):
    from biblioteca.dominio.cuentas import Cuenta

    with pytest.raises(ValueError, match="bibliotecario no lleva"):
        Cuenta("marta@biblioteca.es", "hash", Rol.BIBLIOTECARIO, esc.ana)
