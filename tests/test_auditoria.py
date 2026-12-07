"""Registro de auditoría: apuntes, filtros y plazo de conservación."""

from datetime import date, datetime, timedelta, timezone

import pytest

from biblioteca.aplicacion.auditoria import ServicioAuditoria
from biblioteca.dominio.auditoria import ApunteAuditoria, FiltroAuditoria
from biblioteca.dominio.cuentas import Rol
from biblioteca.dominio.privacidad import AjustesPrivacidad

UTC = timezone.utc
T0 = datetime(2026, 3, 10, 9, 0, tzinfo=UTC)


def apunte(minutos=0, ruta="/api/v1/socios", estado=201, cuenta_id=1, rol=Rol.BIBLIOTECARIO, objeto=""):
    return ApunteAuditoria(T0 + timedelta(minutes=minutos), "POST", ruta, objeto, estado, cuenta_id, rol, "10.0.0.5")


# --- Dominio ---------------------------------------------------------------------------------
def test_el_apunte_valida_y_guarda_el_instante_en_utc():
    madrid = timezone(timedelta(hours=1))
    a = ApunteAuditoria(
        datetime(2026, 3, 10, 10, 0, tzinfo=madrid),
        "PATCH",
        "/api/v1/socios/{id_socio}",
        "id_socio=5",
        200,
        1,
        Rol.ADMINISTRADOR,
    )
    assert a.instante == T0 and a.hecho
    assert not apunte(estado=403).hecho
    with pytest.raises(ValueError, match="método"):
        ApunteAuditoria(T0, "GET", "/api/v1/socios", "", 200)
    with pytest.raises(ValueError, match="zona horaria"):
        ApunteAuditoria(datetime(2026, 3, 10), "POST", "/api/v1/socios", "", 200)
    with pytest.raises(ValueError, match="van juntos"):
        ApunteAuditoria(T0, "POST", "/api/v1/socios", "", 200, cuenta_id=1)
    with pytest.raises(ValueError):
        ApunteAuditoria(T0, "POST", "/api/v1/socios", "", 99)


def test_plazo_del_registro_calculado_a_mano():
    ajustes = AjustesPrivacidad()
    assert ajustes.meses_auditoria == 24
    assert ajustes.auditoria_anterior_a(date(2026, 12, 7)) == date(2024, 12, 7)
    ajustes.meses_auditoria = 6
    assert ajustes.auditoria_anterior_a(date(2026, 8, 31)) == date(2026, 2, 28)  # Fin de mes: el último día.
    with pytest.raises(ValueError):
        ajustes.meses_auditoria = 5


# --- Repositorio y servicio (memoria, SQLite y Postgres) -------------------------------------
@pytest.fixture
def registro(esc):
    uow = esc.bib._uow
    with uow:
        for a in (
            apunte(0, objeto="id_socio=1"),
            apunte(1, "/api/v1/personal", 409, 2, Rol.ADMINISTRADOR),
            apunte(2, "/api/v1/auth/token", 401, None, None),
            apunte(60 * 24, "/api/v1/socios/{id_socio}/anonimizar"),
        ):
            uow.auditoria.agregar(a)
    return ServicioAuditoria(uow)


def test_pagina_el_mas_reciente_primero_y_filtros(registro):
    pagina = registro.pagina(limite=2)
    assert pagina.total == 4 and [a.ruta for a in pagina.elementos] == [
        "/api/v1/socios/{id_socio}/anonimizar",
        "/api/v1/auth/token",
    ]
    assert registro.pagina(FiltroAuditoria(cuenta_id=2)).total == 1
    assert registro.pagina(FiltroAuditoria(ruta="SOCIOS")).total == 2  # Sin distinguir mayúsculas.
    assert registro.pagina(FiltroAuditoria(solo_hechos=True)).total == 2
    del_dia_10 = FiltroAuditoria(desde=T0, hasta=T0 + timedelta(hours=1))
    assert [a.estado for a in registro.pagina(del_dia_10).elementos] == [401, 409, 201]
    (primero,) = registro.pagina(FiltroAuditoria(ruta="/api/v1/socios", hasta=T0 + timedelta(minutes=1))).elementos
    assert (primero.objeto, primero.ip, primero.rol, primero.instante) == (
        "id_socio=1",
        "10.0.0.5",
        Rol.BIBLIOTECARIO,
        T0,
    )


def test_nombres_de_quien_hizo_cada_cosa(registro, esc):
    import fabricas as f
    from biblioteca.aplicacion.cuentas import ServicioCuentas

    cuentas = ServicioCuentas(esc.bib._uow, f.CifradorFalso())
    marta = cuentas.crear_personal("marta@biblioteca.es", "contraseña segura", nombre="Marta Gil")
    ana = cuentas.crear_cuenta_socio(esc.ana, "contraseña segura")
    nombres = registro.nombres(registro.pagina().elementos)
    assert nombres == {marta.id: "Marta Gil", ana.id: f"Socio nº {esc.ana.numero_carnet}"}


def test_los_apuntes_viejos_se_borran_con_los_plazos(registro, esc):
    from biblioteca.aplicacion.privacidad import ServicioPrivacidad

    uow = esc.bib._uow
    with uow:
        uow.auditoria.agregar(apunte(-60 * 24 * 800))  # Hace unos 26 meses: pasa de los 24.
    resultado = ServicioPrivacidad(uow, esc.bib).aplicar_plazos(date(2026, 3, 10), forzar=True)
    assert resultado.apuntes_borrados == 1
    assert registro.pagina().total == 4
