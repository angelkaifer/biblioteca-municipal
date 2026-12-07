"""Sesión: token, cuenta, contraseña y protección de rutas."""

from datetime import datetime, timedelta, timezone

from apoyo import CLAVE, SECRETO, problema
from biblioteca.api.seguridad import crear_token, leer_token
from biblioteca.dominio.cuentas import Cuenta, Rol

URL = "/api/v1"


def test_entrar_y_ver_quien_soy(api):
    respuesta = api.cliente.get(f"{URL}/auth/yo", headers=api.ana)
    assert respuesta.json() == {
        "id": 2,
        "email": "ana@ejemplo.es",
        "rol": "SOCIO",
        "socio_id": api.id_ana,
        "nombre": None,
        "debe_cambiar_contrasena": False,
    }


def test_token_con_formato_oauth2(api):
    cuerpo = api.cliente.post(f"{URL}/auth/token", data={"username": "marta@biblioteca.es", "password": CLAVE}).json()
    assert cuerpo["token_type"] == "bearer" and cuerpo["expira_en"] == 30 * 60


def test_email_o_contrasena_incorrectos_dan_el_mismo_mensaje(api):
    mala = api.cliente.post(f"{URL}/auth/token", data={"username": "marta@biblioteca.es", "password": "mal"})
    nadie = api.cliente.post(f"{URL}/auth/token", data={"username": "nadie@biblioteca.es", "password": CLAVE})
    assert problema(mala, 401, "NO_AUTENTICADO")["detail"] == problema(nadie, 401, "NO_AUTENTICADO")["detail"]
    assert mala.headers["www-authenticate"] == "Bearer"


def test_sin_token_401_y_rol_equivocado_403(api):
    problema(api.cliente.get(f"{URL}/socios"), 401, "NO_AUTENTICADO")
    problema(api.cliente.get(f"{URL}/socios", headers=api.ana), 403, "PROHIBIDO")
    assert api.cliente.get(f"{URL}/socios", headers=api.marta).status_code == 200


def test_token_alterado_o_caducado(api):
    cabecera = api.ana["Authorization"]
    alterado = {"Authorization": cabecera[:-2] + ("AA" if not cabecera.endswith("AA") else "BB")}
    problema(api.cliente.get(f"{URL}/auth/yo", headers=alterado), 401, "NO_AUTENTICADO")
    cuenta = Cuenta("ana@ejemplo.es", "hash", Rol.BIBLIOTECARIO)
    cuenta.asignar_id(1)
    viejo = crear_token(cuenta, SECRETO, 30, ahora=datetime.now(timezone.utc) - timedelta(minutes=31))
    problema(api.cliente.get(f"{URL}/auth/yo", headers={"Authorization": f"Bearer {viejo}"}), 401, "NO_AUTENTICADO")


def test_token_firmado_con_otro_secreto():
    cuenta = Cuenta("marta@biblioteca.es", "hash", Rol.BIBLIOTECARIO)
    cuenta.asignar_id(7)
    token = crear_token(cuenta, "otro-secreto-de-mas-de-32-caracteres!!", 30)
    assert leer_token(token, SECRETO) is None
    assert leer_token(crear_token(cuenta, SECRETO, 30), SECRETO) == (7, 1)  # Cuenta 7, versión de sesión 1.


def test_cambiar_contrasena(api):
    datos = {"actual": CLAVE, "nueva": "otra contraseña larga"}
    respuesta = api.cliente.post(f"{URL}/auth/contrasena", json=datos, headers=api.ana)
    assert respuesta.status_code == 200
    # Cambiar la contraseña cierra las demás sesiones; la respuesta trae una nueva para seguir.
    problema(api.cliente.get(f"{URL}/auth/yo", headers=api.ana), 401, "NO_AUTENTICADO")
    nueva = {"Authorization": f"Bearer {respuesta.json()['access_token']}"}
    assert api.cliente.get(f"{URL}/auth/yo", headers=nueva).json()["email"] == "ana@ejemplo.es"
    api.entrar("ana@ejemplo.es", "otra contraseña larga")
    problema(api.cliente.post(f"{URL}/auth/contrasena", json=datos, headers=nueva), 409, "REGLA_INCUMPLIDA")


def test_contrasena_nueva_corta(api):
    datos = {"actual": CLAVE, "nueva": "corta"}
    problema(api.cliente.post(f"{URL}/auth/contrasena", json=datos, headers=api.ana), 422, "DATO_INVALIDO")


def test_la_contrasena_se_guarda_con_argon2(api):
    from sqlalchemy import text

    with api.motor.connect() as conexion:
        hashes = conexion.execute(text("SELECT hash_contrasena FROM cuentas")).scalars().all()
    assert all(h.startswith("$argon2id$") for h in hashes) and CLAVE not in "".join(hashes)


def test_salud(api):
    assert api.cliente.get(f"{URL}/salud").json() == {"estado": "ok", "base_de_datos": "ok"}


def test_documentacion_openapi(api):
    esquema = api.cliente.get("/openapi.json").json()
    assert "/api/v1/prestamos" in esquema["paths"] and esquema["info"]["title"] == "API de Biblioteca del barrio"
