"""API del personal: solo administradores, contraseña provisional y bloqueo hasta cambiarla."""

from apoyo import CLAVE

URL = "/api/v1"


def test_solo_un_administrador_ve_y_gestiona_al_personal(api):
    assert api.cliente.get(f"{URL}/personal").status_code == 401
    assert api.cliente.get(f"{URL}/personal", headers=api.ana).status_code == 403
    assert api.cliente.get(f"{URL}/personal", headers=api.marta).status_code == 403  # Bibliotecaria.

    respuesta = api.cliente.get(f"{URL}/personal", headers=api.rosa)

    assert respuesta.status_code == 200
    assert [(p["nombre"], p["rol"], p["activa"]) for p in respuesta.json()] == [
        ("marta", "BIBLIOTECARIO", True), ("Rosa Prieto", "ADMINISTRADOR", True)]


def test_alta_con_provisional_que_obliga_a_cambiarla_antes_de_nada(api):
    respuesta = api.cliente.post(f"{URL}/personal", headers=api.rosa,
                                 json={"nombre": "Eva Sanz", "email": "eva@biblioteca.es"})
    assert respuesta.status_code == 201, respuesta.text
    provisional = respuesta.json()["contrasena"]
    assert respuesta.json()["cuenta"] == {"id": 5, "nombre": "Eva Sanz", "email": "eva@biblioteca.es",
                                          "rol": "BIBLIOTECARIO", "activa": True, "debe_cambiar_contrasena": True}

    eva = api.entrar("eva@biblioteca.es", provisional)
    assert api.cliente.get(f"{URL}/auth/yo", headers=eva).json()["debe_cambiar_contrasena"] is True
    bloqueada = api.cliente.get(f"{URL}/socios", headers=eva)
    assert bloqueada.status_code == 403 and bloqueada.json()["codigo"] == "CAMBIAR_CONTRASENA"

    cambio = api.cliente.post(f"{URL}/auth/contrasena", headers=eva,
                              json={"actual": provisional, "nueva": "la de eva 2026"})
    assert cambio.status_code == 200
    eva = {"Authorization": f"Bearer {cambio.json()['access_token']}"}
    assert api.cliente.get(f"{URL}/socios", headers=eva).status_code == 200


def test_cambiar_rol_desactivar_y_restablecer(api):
    (marta,) = [p for p in api.cliente.get(f"{URL}/personal", headers=api.rosa).json() if p["nombre"] == "marta"]

    cambio = api.cliente.patch(f"{URL}/personal/{marta['id']}", headers=api.rosa,
                               json={"nombre": "Marta Gil", "rol": "ADMINISTRADOR"})
    assert cambio.status_code == 200 and cambio.json()["rol"] == "ADMINISTRADOR"
    assert api.cliente.get(f"{URL}/personal", headers=api.marta).status_code == 200  # Ya es administradora.

    baja = api.cliente.post(f"{URL}/personal/{marta['id']}/desactivar", headers=api.rosa)
    assert baja.status_code == 200 and baja.json()["activa"] is False
    assert api.cliente.get(f"{URL}/socios", headers=api.marta).status_code == 401  # Sesión cerrada.

    alta = api.cliente.post(f"{URL}/personal/{marta['id']}/reactivar", headers=api.rosa)
    assert alta.status_code == 200 and alta.json()["cuenta"]["debe_cambiar_contrasena"] is True
    olvido = api.cliente.post(f"{URL}/personal/{marta['id']}/contrasena-provisional", headers=api.rosa)
    assert olvido.status_code == 200 and olvido.json()["contrasena"] != alta.json()["contrasena"]
    assert api.cliente.post(f"{URL}/auth/token", data={"username": "marta@biblioteca.es",
                                                       "password": CLAVE}).status_code == 401


def test_nadie_se_desactiva_ni_cambia_su_propio_rol(api):
    (rosa,) = [p for p in api.cliente.get(f"{URL}/personal", headers=api.rosa).json() if p["rol"] == "ADMINISTRADOR"]
    assert api.cliente.post(f"{URL}/personal/{rosa['id']}/desactivar", headers=api.rosa).status_code == 409
    respuesta = api.cliente.patch(f"{URL}/personal/{rosa['id']}", headers=api.rosa, json={"rol": "BIBLIOTECARIO"})
    assert respuesta.status_code == 409
    # Una cuenta de socio no es del personal, y el rol SOCIO no se puede dar aquí.
    assert api.cliente.post(f"{URL}/personal/2/desactivar", headers=api.rosa).status_code == 404
    assert api.cliente.post(f"{URL}/personal", headers=api.rosa,
                            json={"nombre": "Ana", "email": "a@b.es", "rol": "SOCIO"}).status_code == 422
    assert api.cliente.post(f"{URL}/personal", headers=api.rosa,
                            json={"nombre": "Otra", "email": "ana@ejemplo.es"}).status_code == 409
