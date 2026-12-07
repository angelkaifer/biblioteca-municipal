"""Gestión del personal: roles, altas, bajas, contraseñas provisionales y el último administrador."""

import pytest

import fabricas as f
from biblioteca.aplicacion.cuentas import ALFABETO_CODIGO, ServicioCuentas
from biblioteca.aplicacion.personal import ServicioPersonal, contrasena_provisional
from biblioteca.dominio.cuentas import Cuenta, Rol, nombre_desde_email
from biblioteca.dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida
from biblioteca.infraestructura.memoria import UnidadDeTrabajoEnMemoria

CLAVE = "contraseña segura"


@pytest.fixture
def personal(esc):
    """Servicio del personal con una administradora (Rosa) y un bibliotecario (Luis)."""
    cifrador = f.CifradorFalso()
    cuentas = ServicioCuentas(esc.bib._uow, cifrador)
    servicio = ServicioPersonal(esc.bib._uow, cifrador)
    servicio.rosa = cuentas.crear_personal("rosa@biblioteca.es", CLAVE, Rol.ADMINISTRADOR, "Rosa Prieto")
    servicio.luis = cuentas.crear_personal("luis@biblioteca.es", CLAVE)
    servicio.cuentas = cuentas
    return servicio


# --- Dominio ---------------------------------------------------------------------------------
def test_roles_del_personal():
    assert Rol.BIBLIOTECARIO.es_personal and Rol.ADMINISTRADOR.es_personal and not Rol.SOCIO.es_personal


def test_el_nombre_por_defecto_es_lo_que_va_antes_de_la_arroba():
    assert nombre_desde_email("marta.gil@biblioteca.es") == "marta.gil"
    assert Cuenta("Marta@Biblioteca.es", "hash", Rol.BIBLIOTECARIO).nombre == "marta"
    assert Cuenta("marta@biblioteca.es", "hash", Rol.ADMINISTRADOR, nombre="Marta Gil").nombre == "Marta Gil"


def test_una_cuenta_de_socio_no_lleva_nombre_ni_cambia_de_rol():
    ana = f.socio("Ana")
    ana.asignar_id(1)
    cuenta = Cuenta("ana@ejemplo.es", "hash", Rol.SOCIO, ana)
    assert cuenta.nombre is None and not cuenta.es_personal
    with pytest.raises(ValueError, match="no lleva nombre"):
        Cuenta("ana@ejemplo.es", "hash", Rol.SOCIO, ana, nombre="Ana")
    with pytest.raises(ValueError, match="no lleva nombre"):
        cuenta.nombre = "Ana"
    with pytest.raises(ReglaIncumplida):
        cuenta.cambiar_rol(Rol.BIBLIOTECARIO)
    personal = Cuenta("luis@biblioteca.es", "hash", Rol.BIBLIOTECARIO)
    with pytest.raises(ReglaIncumplida):
        personal.cambiar_rol(Rol.SOCIO)


def test_poner_contrasena_cierra_sesiones_y_marca_la_provisional():
    cuenta = Cuenta("luis@biblioteca.es", "hash", Rol.BIBLIOTECARIO)
    cuenta.poner_contrasena("otro hash", provisional=True)
    assert (cuenta.hash_contrasena, cuenta.version_sesion, cuenta.debe_cambiar_contrasena) == ("otro hash", 2, True)
    cuenta.poner_contrasena("el suyo")
    assert (cuenta.version_sesion, cuenta.debe_cambiar_contrasena) == (3, False)


def test_contrasena_provisional_tres_grupos_de_cuatro_sin_simbolos_confusos():
    provisional = contrasena_provisional()
    grupos = provisional.split("-")
    assert len(provisional) == 14 and [len(g) for g in grupos] == [4, 4, 4]
    assert all(c in ALFABETO_CODIGO for c in "".join(grupos))
    assert len({contrasena_provisional() for _ in range(50)}) == 50


# --- Servicio --------------------------------------------------------------------------------
def test_alta_con_contrasena_provisional_que_hay_que_cambiar(personal):
    provisional, eva = personal.dar_de_alta(personal.rosa, "Eva Sanz", "Eva@Biblioteca.es")

    assert (eva.nombre, eva.email, eva.rol, eva.debe_cambiar_contrasena) == (
        "Eva Sanz",
        "eva@biblioteca.es",
        Rol.BIBLIOTECARIO,
        True,
    )
    assert personal.cuentas.autenticar("eva@biblioteca.es", provisional) is eva
    personal.cuentas.cambiar_contrasena(eva, provisional, "la de eva 2026")
    assert not eva.debe_cambiar_contrasena
    assert [c.nombre for c in personal.listar()] == ["Eva Sanz", "luis", "Rosa Prieto"]


def test_solo_un_administrador_gestiona_al_personal(personal):
    with pytest.raises(ReglaIncumplida, match="Solo un administrador"):
        personal.dar_de_alta(personal.luis, "Eva Sanz", "eva@biblioteca.es")
    with pytest.raises(ReglaIncumplida, match="Solo un administrador"):
        personal.restablecer_contrasena(personal.luis, personal.rosa.id)


def test_alta_con_email_repetido_o_rol_de_socio(personal):
    with pytest.raises(Duplicado):
        personal.dar_de_alta(personal.rosa, "Otro Luis", "LUIS@biblioteca.es")
    with pytest.raises(ValueError, match="cuentas de socio"):
        personal.dar_de_alta(personal.rosa, "Ana", "ana@biblioteca.es", Rol.SOCIO)


def test_cambiar_nombre_email_y_rol(personal):
    luis = personal.cambiar(
        personal.rosa, personal.luis.id, nombre="Luis Mora", email="lmora@biblioteca.es", rol=Rol.ADMINISTRADOR
    )
    assert (luis.nombre, luis.email, luis.rol) == ("Luis Mora", "lmora@biblioteca.es", Rol.ADMINISTRADOR)
    # Su propio email no cuenta como repetido; el de otro, sí.
    personal.cambiar(personal.rosa, luis.id, email="lmora@biblioteca.es")
    with pytest.raises(Duplicado):
        personal.cambiar(personal.rosa, luis.id, email="rosa@biblioteca.es")


def test_nadie_cambia_su_propio_rol_ni_se_desactiva(personal):
    with pytest.raises(ReglaIncumplida, match="tu propio rol"):
        personal.cambiar(personal.rosa, personal.rosa.id, rol=Rol.BIBLIOTECARIO)
    with pytest.raises(ReglaIncumplida, match="tu propia cuenta"):
        personal.desactivar(personal.rosa, personal.rosa.id)
    with pytest.raises(ReglaIncumplida, match="Cambiar contraseña"):
        personal.restablecer_contrasena(personal.rosa, personal.rosa.id)


def test_siempre_queda_un_administrador_activo(personal):
    # Rosa es la única administradora: nadie más puede quitarle el rol ni desactivarla, y ella tampoco.
    with pytest.raises(ReglaIncumplida, match="Solo un administrador"):
        personal.desactivar(personal.luis, personal.rosa.id)
    with pytest.raises(ReglaIncumplida, match="tu propio rol"):
        personal.cambiar(personal.rosa, personal.rosa.id, rol=Rol.BIBLIOTECARIO)
    # Con otra administradora activa (Eva), Eva sí puede: y Eva sigue siéndolo.
    eva = personal.dar_de_alta(personal.rosa, "Eva Sanz", "eva@biblioteca.es", Rol.ADMINISTRADOR)[1]
    personal.desactivar(eva, personal.rosa.id)
    assert [c.nombre for c in personal.listar() if c.rol is Rol.ADMINISTRADOR and c.activa] == ["Eva Sanz"]
    # Una administradora desactivada ya no puede hacer nada.
    with pytest.raises(ReglaIncumplida, match="Solo un administrador"):
        personal.cambiar(personal.rosa, eva.id, rol=Rol.BIBLIOTECARIO)


def test_desactivar_cierra_sesiones_y_reactivar_da_otra_provisional(personal):
    luis, version = personal.luis, personal.luis.version_sesion
    personal.desactivar(personal.rosa, luis.id)
    assert not luis.activa and luis.version_sesion == version + 1
    assert personal.cuentas.autenticar("luis@biblioteca.es", CLAVE) is None
    with pytest.raises(ReglaIncumplida, match="reactívala"):
        personal.restablecer_contrasena(personal.rosa, luis.id)

    provisional, luis = personal.reactivar(personal.rosa, luis.id)
    assert luis.activa and luis.debe_cambiar_contrasena
    assert personal.cuentas.autenticar("luis@biblioteca.es", CLAVE) is None
    assert personal.cuentas.autenticar("luis@biblioteca.es", provisional) is luis
    with pytest.raises(ReglaIncumplida, match="ya está activa"):
        personal.reactivar(personal.rosa, luis.id)


def test_restablecer_contrasena_olvidada(personal):
    provisional, luis = personal.restablecer_contrasena(personal.rosa, personal.luis.id)
    assert luis.debe_cambiar_contrasena
    assert personal.cuentas.autenticar("luis@biblioteca.es", CLAVE) is None
    assert personal.cuentas.autenticar("luis@biblioteca.es", provisional) is luis
    # Desde la consola del servidor (sin administrador que lo pida).
    assert personal.restablecer_contrasena(None, personal.rosa.id)[1].debe_cambiar_contrasena


def test_las_cuentas_de_socio_no_son_del_personal(personal, esc):
    ana = personal.cuentas.crear_cuenta_socio(esc.ana, CLAVE)
    assert ana not in personal.listar()
    with pytest.raises(NoEncontrado):
        personal.desactivar(personal.rosa, ana.id)
    with pytest.raises(NoEncontrado):
        personal.cambiar(personal.rosa, 999, nombre="Nadie")


def test_el_personal_se_guarda_y_se_relee(personal, esc):
    if isinstance(esc.bib._uow, UnidadDeTrabajoEnMemoria):
        pytest.skip("Solo tiene sentido releer en un almacén SQL")
    personal.restablecer_contrasena(personal.rosa, personal.luis.id)
    personal.cambiar(personal.rosa, personal.luis.id, nombre="Luis Mora")
    otra = f.UnidadDeTrabajoSql(esc.bib._uow._motor)  # Otra conexión: lo que de verdad se guardó.
    luis = otra.cuentas.obtener(personal.luis.id)
    assert luis is not personal.luis
    assert (luis.nombre, luis.rol, luis.debe_cambiar_contrasena) == ("Luis Mora", Rol.BIBLIOTECARIO, True)
    assert {c.email for c in otra.cuentas.del_personal()} == {"rosa@biblioteca.es", "luis@biblioteca.es"}
    otra.cerrar()
