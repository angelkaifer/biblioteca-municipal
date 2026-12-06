"""Cuentas de acceso: alta, autenticación, contraseñas y repositorio (memoria y SQLite)."""

import pytest

import fabricas as f
from biblioteca.aplicacion.cuentas import ServicioCuentas, validar_contrasena
from biblioteca.dominio.cuentas import Cuenta, Rol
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


def test_inscribir_socio_es_atomico(esc, cuentas):
    cuentas.crear_bibliotecario("ocupado@ejemplo.es", CLAVE)
    nuevo = f.socio("Pablo", "Ruiz Gil")
    with pytest.raises(Duplicado):
        cuentas.inscribir_socio(esc.bib, nuevo, CLAVE, "ocupado@ejemplo.es")
    assert nuevo.id is None and len(esc.bib.socios) == 3  # Ni socio ni cuenta.
    cuenta = cuentas.inscribir_socio(esc.bib, nuevo, CLAVE, "pablo@ejemplo.es")
    # Postgres no devuelve los números de una secuencia al deshacer: el id puede saltarse uno.
    assert cuenta.socio is nuevo and nuevo.id >= 4 and len(esc.bib.socios) == 4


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
