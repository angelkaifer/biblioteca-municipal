"""Cuentas de acceso: alta, autenticación, contraseñas y repositorio (memoria y SQLite)."""

from datetime import datetime, timedelta, timezone

import pytest

import fabricas as f
from biblioteca.aplicacion.cuentas import (
    ALFABETO_CODIGO,
    ServicioCuentas,
    normalizar_codigo,
    nuevo_codigo,
    validar_contrasena,
)
from biblioteca.dominio.cuentas import CodigoAcceso, Cuenta, Rol
from biblioteca.dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida

CLAVE = "contraseña segura"


@pytest.fixture
def cuentas(esc):
    """Servicio de cuentas sobre el almacén del escenario, con un cifrador instantáneo."""
    return ServicioCuentas(esc.bib._uow, f.CifradorFalso())


def test_crear_bibliotecario_y_autenticar(cuentas):
    marta = cuentas.crear_bibliotecario("Marta@Biblioteca.es", CLAVE)
    assert marta.id == 1 and marta.email == "marta@biblioteca.es" and marta.rol is Rol.BIBLIOTECARIO
    assert marta.hash_contrasena != CLAVE  # Nunca se guarda la contraseña.
    assert cuentas.autenticar(" MARTA@biblioteca.es ", CLAVE) is marta


@pytest.mark.parametrize("email, clave", [("marta@biblioteca.es", "otra contraseña"),
                                          ("nadie@biblioteca.es", CLAVE), (None, CLAVE)])
def test_autenticar_falla_sin_decir_por_que(cuentas, email, clave):
    cuentas.crear_bibliotecario("marta@biblioteca.es", CLAVE)
    assert cuentas.autenticar(email, clave) is None


def test_cuenta_desactivada_no_entra(cuentas):
    marta = cuentas.crear_bibliotecario("marta@biblioteca.es", CLAVE)
    with cuentas._uow:
        marta.desactivar()
    assert cuentas.autenticar("marta@biblioteca.es", CLAVE) is None


@pytest.mark.parametrize("clave", ["corta", "x" * 129])
def test_longitud_de_contrasena(clave):
    with pytest.raises(ValueError, match="entre 10 y 128"):
        validar_contrasena(clave)


def test_los_espacios_cuentan_en_la_contrasena():
    assert validar_contrasena("  diez letras  ") == "  diez letras  "


def test_email_repetido(cuentas):
    cuentas.crear_bibliotecario("marta@biblioteca.es", CLAVE)
    with pytest.raises(Duplicado, match="Ya hay una cuenta con el email"):
        cuentas.crear_bibliotecario("MARTA@biblioteca.es", CLAVE)


def test_cuenta_de_socio(esc, cuentas):
    cuenta = cuentas.crear_cuenta_socio(esc.ana, CLAVE, "ana@ejemplo.es")
    assert cuenta.socio is esc.ana and cuenta.es_de(esc.ana) and not cuenta.es_de(esc.luis)
    with pytest.raises(Duplicado, match="ya tiene cuenta"):
        cuentas.crear_cuenta_socio(esc.ana, CLAVE, "ana2@ejemplo.es")


def test_por_defecto_usa_el_email_de_contacto(esc, cuentas):
    assert cuentas.crear_cuenta_socio(esc.ana, CLAVE).email == esc.ana.contacto.email


def test_cuenta_de_socio_no_registrado(cuentas):
    with pytest.raises(NoEncontrado):
        cuentas.crear_cuenta_socio(f.socio(), CLAVE, "nuevo@ejemplo.es")


def test_cambiar_contrasena(cuentas):
    marta = cuentas.crear_bibliotecario("marta@biblioteca.es", CLAVE)
    with pytest.raises(ReglaIncumplida, match="actual no es correcta"):
        cuentas.cambiar_contrasena(marta, "mal", "nueva contraseña")
    cuentas.cambiar_contrasena(marta, CLAVE, "nueva contraseña")
    assert cuentas.autenticar("marta@biblioteca.es", "nueva contraseña") is marta
    assert cuentas.autenticar("marta@biblioteca.es", CLAVE) is None


def test_la_cuenta_se_guarda_y_se_vuelve_a_leer():
    uow = f.uow_sql()
    bib = f.Biblioteca("B", "M", uow=uow)
    ana = f.socio()
    bib.registrar_socio(ana)
    ServicioCuentas(uow, f.CifradorFalso()).crear_cuenta_socio(ana, CLAVE, "ana@ejemplo.es")
    otra = f.UnidadDeTrabajoSql(uow._motor)  # Otra conexión: lee de la base de datos.
    cuenta = otra.cuentas.por_email("ana@ejemplo.es")
    assert isinstance(cuenta, Cuenta) and cuenta.rol is Rol.SOCIO and cuenta.socio.id == ana.id
    assert otra.cuentas.de_socio(ana.id) is cuenta and otra.cuentas.obtener(cuenta.id) is cuenta


# ===================== Códigos de acceso =====================
AHORA = datetime(2026, 3, 10, 9, 0, tzinfo=timezone.utc)


def test_formato_del_codigo():
    codigo = nuevo_codigo()
    assert len(codigo) == 9 and codigo[4] == "-"
    assert set(codigo.replace("-", "")) <= set(ALFABETO_CODIGO)
    assert not set("01OI") & set(ALFABETO_CODIGO)  # Nada que se confunda al leerlo en papel.
    assert len({nuevo_codigo() for _ in range(200)}) == 200


@pytest.mark.parametrize("tecleado, limpio", [
    ("k7m2-q9xd", "K7M2Q9XD"), (" K7M2 Q9XD ", "K7M2Q9XD"), ("K7M2Q9XD", "K7M2Q9XD"),
    ("K7M2-Q9X", None), ("K7M2-Q9X0", None), (None, None), ("K7M2-Q9XDA", None),
])
def test_normalizar_codigo(tecleado, limpio):
    assert normalizar_codigo(tecleado) == limpio


def test_activar_crea_la_cuenta_del_socio(esc, cuentas):
    claro, codigo = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    assert codigo.caduca == AHORA + timedelta(hours=72) and codigo.hash_codigo != claro
    cuenta = cuentas.activar_con_codigo(esc.ana.numero_carnet, claro.lower(), CLAVE, ahora=AHORA)
    assert cuenta.socio is esc.ana and cuenta.email == esc.ana.contacto.email and cuenta.rol is Rol.SOCIO
    assert codigo.usado == AHORA and cuentas.autenticar(esc.ana.contacto.email, CLAVE) is cuenta


def test_el_carnet_admite_sin_ceros_y_otro_email(esc, cuentas):
    claro, _ = cuentas.dar_codigo_acceso(esc.luis, ahora=AHORA)
    cuenta = cuentas.activar_con_codigo(str(esc.luis.id), claro, CLAVE, "Luis@Casa.es", ahora=AHORA)
    assert cuenta.email == "luis@casa.es"


def test_el_codigo_sirve_una_sola_vez(esc, cuentas):
    claro, _ = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    cuentas.activar_con_codigo(esc.ana.numero_carnet, claro, CLAVE, ahora=AHORA)
    with pytest.raises(ReglaIncumplida, match="no son válidos"):
        cuentas.activar_con_codigo(esc.ana.numero_carnet, claro, "otra contraseña", ahora=AHORA)


def test_el_codigo_caduca_a_las_72_horas(esc, cuentas):
    claro, _ = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    with pytest.raises(ReglaIncumplida, match="no son válidos"):
        cuentas.activar_con_codigo(esc.ana.numero_carnet, claro, CLAVE, ahora=AHORA + timedelta(hours=72))
    cuenta = cuentas.activar_con_codigo(esc.ana.numero_carnet, claro, CLAVE,
                                        ahora=AHORA + timedelta(hours=71, minutes=59))
    assert cuenta.socio is esc.ana


def test_dar_otro_codigo_anula_el_anterior(esc, cuentas):
    primero, codigo1 = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    segundo, _ = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA + timedelta(minutes=5))
    assert codigo1.anulado
    with pytest.raises(ReglaIncumplida):
        cuentas.activar_con_codigo(esc.ana.numero_carnet, primero, CLAVE, ahora=AHORA + timedelta(minutes=6))
    cuentas.activar_con_codigo(esc.ana.numero_carnet, segundo, CLAVE, ahora=AHORA + timedelta(minutes=6))


@pytest.mark.parametrize("carnet, codigo", [("000099", "K7M2-Q9XD"), ("abc", "K7M2-Q9XD"), ("-1", "K7M2-Q9XD"),
                                            (None, "K7M2-Q9XD"), ("000001", "nada")])
def test_mismo_error_sin_dar_pistas(esc, cuentas, carnet, codigo):
    cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    with pytest.raises(ReglaIncumplida, match="^El número de carnet o el código de acceso no son válidos$"):
        cuentas.activar_con_codigo(carnet, codigo, CLAVE, ahora=AHORA)


def test_el_codigo_de_otro_socio_no_vale(esc, cuentas):
    claro, _ = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    with pytest.raises(ReglaIncumplida):
        cuentas.activar_con_codigo(esc.luis.numero_carnet, claro, CLAVE, ahora=AHORA)


def test_recuperar_la_contrasena_cierra_las_sesiones(esc, cuentas):
    cuenta = cuentas.crear_cuenta_socio(esc.ana, "contraseña olvidada", "ana@ejemplo.es")
    with cuentas._uow:
        cuenta.desactivar()  # Aunque estuviera desactivada (p. ej. por error), vuelve a entrar.
    claro, _ = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    assert cuentas.activar_con_codigo(esc.ana.numero_carnet, claro, CLAVE, ahora=AHORA) is cuenta
    assert cuenta.version_sesion == 2 and cuenta.activa and cuenta.email == "ana@ejemplo.es"
    assert cuentas.autenticar("ana@ejemplo.es", CLAVE) is cuenta
    assert cuentas.autenticar("ana@ejemplo.es", "contraseña olvidada") is None


def test_activar_con_un_email_ajeno_no_gasta_el_codigo(esc, cuentas):
    cuentas.crear_bibliotecario("marta@biblioteca.es", CLAVE)
    claro, codigo = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    with pytest.raises(Duplicado):
        cuentas.activar_con_codigo(esc.ana.numero_carnet, claro, CLAVE, "marta@biblioteca.es", ahora=AHORA)
    assert codigo.usado is None and cuentas._uow.cuentas.de_socio(esc.ana.id) is None


def test_contrasena_corta_no_gasta_el_codigo(esc, cuentas):
    claro, codigo = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    with pytest.raises(ValueError, match="entre 10 y 128"):
        cuentas.activar_con_codigo(esc.ana.numero_carnet, claro, "corta", ahora=AHORA)
    assert codigo.usado is None


def test_socio_de_baja_ni_recibe_ni_usa_codigos(esc, cuentas):
    claro, _ = cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)
    esc.bib.dar_de_baja_socio(esc.ana)
    with pytest.raises(ReglaIncumplida):
        cuentas.activar_con_codigo(esc.ana.numero_carnet, claro, CLAVE, ahora=AHORA)
    with pytest.raises(ReglaIncumplida, match="de baja"):
        cuentas.dar_codigo_acceso(esc.ana, ahora=AHORA)


def test_cambiar_la_contrasena_cierra_las_sesiones(esc, cuentas):
    cuenta = cuentas.crear_cuenta_socio(esc.ana, CLAVE, "ana@ejemplo.es")
    cuentas.cambiar_contrasena(cuenta, CLAVE, "otra contraseña")
    assert cuenta.version_sesion == 2


@pytest.mark.parametrize("creado, horas, error", [
    (datetime(2026, 3, 10, 9, 0), 72, ValueError),  # Sin zona horaria: ambiguo.
    (AHORA, 0, ValueError), ("2026-03-10", 72, TypeError),
])
def test_codigo_de_acceso_no_valido(creado, horas, error):
    with pytest.raises(error):
        CodigoAcceso(f.socio(), "hash", creado, horas)


def test_anular_un_codigo_usado_no_lo_cambia():
    codigo = CodigoAcceso(f.socio(), "hash", AHORA)
    codigo.usar(AHORA)
    codigo.anular()
    assert not codigo.anulado and not codigo.vigente(AHORA)
    with pytest.raises(ReglaIncumplida):
        codigo.usar(AHORA)


def test_el_codigo_se_guarda_en_utc():
    madrid = timezone(timedelta(hours=1))
    codigo = CodigoAcceso(f.socio(), "hash", datetime(2026, 3, 10, 10, 0, tzinfo=madrid))
    assert codigo.creado == AHORA and codigo.creado.tzinfo is timezone.utc
