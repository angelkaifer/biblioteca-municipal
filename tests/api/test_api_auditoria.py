"""Registro de auditoría por la API: se apunta solo, sin el cuerpo, y solo lo ve un administrador."""

from apoyo import CLAVE

URL = "/api/v1"


def _apuntes(api, **consulta):
    respuesta = api.cliente.get(f"{URL}/auditoria", headers=api.rosa, params=consulta)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()


def test_cada_cambio_queda_apuntado_con_quien_ruta_objeto_y_resultado(api):
    c = api.cliente
    assert (
        c.post(f"{URL}/socios/{api.id_luis}/suspension", headers=api.marta, json={"hasta": "2026-03-20"}).status_code
        == 200
    )
    assert (
        c.post(f"{URL}/personal", headers=api.marta, json={"nombre": "Eva", "email": "eva@biblioteca.es"}).status_code
        == 403
    )  # No es administradora.
    assert c.post(f"{URL}/auth/token", data={"username": "rosa@biblioteca.es", "password": "mala"}).status_code == 401
    c.get(f"{URL}/socios", headers=api.marta)  # Consultar no se apunta.

    pagina = _apuntes(api, limite=3)

    assert pagina["total"] >= 3
    login, prohibido, suspension = pagina["elementos"]
    assert (
        suspension["metodo"],
        suspension["ruta"],
        suspension["objeto"],
        suspension["estado"],
        suspension["hecho"],
        suspension["quien"],
        suspension["rol"],
    ) == (
        "POST",
        "/api/v1/socios/{id_socio}/suspension",
        f"id_socio={api.id_luis}",
        200,
        True,
        "marta",
        "BIBLIOTECARIO",
    )
    assert (prohibido["ruta"], prohibido["estado"], prohibido["hecho"], prohibido["quien"]) == (
        "/api/v1/personal",
        403,
        False,
        "marta",
    )
    assert (login["ruta"], login["estado"], login["cuenta_id"], login["quien"]) == (
        "/api/v1/auth/token",
        401,
        None,
        None,
    )
    assert login["ip"]


def test_nunca_guarda_lo_enviado(api):
    api.cliente.post(f"{URL}/auth/contrasena", headers=api.luis, json={"actual": CLAVE, "nueva": "secreto de luis 1"})
    (cambio,) = _apuntes(api, ruta="contrasena")["elementos"]
    assert cambio["quien"].startswith("Socio nº") and cambio["estado"] == 200
    assert "secreto" not in str(_apuntes(api, limite=100))


def test_filtros_y_solo_administradores(api):
    api.cliente.post(f"{URL}/auth/token", data={"username": "marta@biblioteca.es", "password": CLAVE})
    api.cliente.post(f"{URL}/auth/token", data={"username": "marta@biblioteca.es", "password": "mala"})
    entradas = _apuntes(api, ruta="/auth/token")
    assert [a["estado"] for a in entradas["elementos"]][:2] == [401, 200]
    assert all(a["hecho"] for a in _apuntes(api, solo_hechos=True)["elementos"])
    marta = entradas["elementos"][1]["cuenta_id"]
    assert {a["quien"] for a in _apuntes(api, cuenta=marta)["elementos"]} == {"marta"}
    assert _apuntes(api, desde_dia="2099-01-01")["total"] == 0
    assert api.cliente.get(f"{URL}/auditoria", headers=api.marta).status_code == 403
    assert api.cliente.get(f"{URL}/auditoria", headers=api.ana).status_code == 403
