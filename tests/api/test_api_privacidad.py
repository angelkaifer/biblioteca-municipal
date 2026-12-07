"""API de protección de datos: información pública, plazos, descarga de datos, anonimizar y tutor."""

import json

from apoyo import HOY, problema

P = "/api/v1"
MENOR = {
    "nombre": "Leo",
    "apellidos": "Pérez Gil",
    "documento": "10000000Z",
    "fecha_nacimiento": "2016-03-01",
    "contacto": {"email": "leo@ejemplo.es"},
}
TUTORA = {
    "nombre": "Marta Gil Romero",
    "documento": "20000000M",
    "relacion": "Madre",
    "email": "madre@ejemplo.es",
    "telefono": "600 777 888",
}


def test_informacion_publica_y_ajustes_del_personal(api):
    c = api.cliente
    info = c.get(f"{P}/privacidad/informacion").json()
    assert info["biblioteca"] == "Biblioteca del barrio" and "Agencia Española de Protección de Datos" in info["texto"]
    assert info["contacto_dpd"] is None
    problema(c.get(f"{P}/privacidad", headers=api.ana), 403, "PROHIBIDO")
    vista = c.get(f"{P}/privacidad", headers=api.marta).json()
    assert vista["ajustes"]["meses_anonimizar_baja"] == 12 and vista["ajustes"]["meses_historial"] == 36
    assert vista["meses_notificaciones"] == 12 and vista["anonimizados_recientes"] == [] and vista["sin_tutor"] == []
    cambio = {
        "contacto_dpd": "dpd@ayuntamiento.es",
        "texto_informativo": "Responsable: Ayuntamiento.",
        "anios_carnet_caducado": 3,
    }
    ajustes = c.patch(f"{P}/privacidad", json=cambio, headers=api.marta).json()
    assert (ajustes["contacto_dpd"], ajustes["anios_carnet_caducado"]) == ("dpd@ayuntamiento.es", 3)
    assert c.get(f"{P}/privacidad/informacion").json()["texto"] == "Responsable: Ayuntamiento."
    # Texto vacío = volver al de por defecto.
    assert (
        c.patch(f"{P}/privacidad", json={"texto_informativo": " "}, headers=api.marta).json()["texto_informativo"]
        is None
    )
    problema(c.patch(f"{P}/privacidad", json={"meses_historial": 6}, headers=api.marta), 422, "DATO_INVALIDO")
    problema(
        c.patch(f"{P}/privacidad", json={"meses_historial": None, "zzz": 1}, headers=api.marta), 422, "DATO_INVALIDO"
    )


def test_un_menor_se_inscribe_con_tutor_y_la_ficha_lo_devuelve(api):
    c = api.cliente
    problema(c.post(f"{P}/socios", json=MENOR, headers=api.marta), 409, "REGLA_INCUMPLIDA")
    leo = c.post(f"{P}/socios", json=MENOR | {"tutor": TUTORA}, headers=api.marta).json()
    assert leo["tutor"] == TUTORA | {"telefono": "600777888"} and not leo["necesita_tutor"]
    problema(c.patch(f"{P}/socios/{leo['id']}", json={"tutor": None}, headers=api.marta), 409, "REGLA_INCUMPLIDA")
    sin_email = TUTORA | {"email": None, "telefono": "600777888"}
    problema(c.patch(f"{P}/socios/{leo['id']}", json={"tutor": sin_email}, headers=api.marta), 422, "DATO_INVALIDO")


def test_descargar_mis_datos(api):
    c = api.cliente
    respuesta = c.get(f"{P}/socios/{api.id_ana}/datos", headers=api.ana)
    assert respuesta.status_code == 200
    assert respuesta.headers["content-disposition"] == f'attachment; filename="datos-socio-{api.id_ana:06d}.json"'
    datos = json.loads(respuesta.content)
    assert datos["socio"]["nombre"] == "Ana" and datos["cuenta"] == {"email": "ana@ejemplo.es", "activa": True}
    assert datos["exportado"].startswith(HOY.isoformat())
    problema(c.get(f"{P}/socios/{api.id_luis}/datos", headers=api.ana), 403, "PROHIBIDO")
    assert c.get(f"{P}/socios/{api.id_luis}/datos", headers=api.marta).status_code == 200


def test_anonimizar_pide_el_carnet_y_es_irreversible(api):
    c = api.cliente
    url = f"{P}/socios/{api.id_ana}/anonimizar"
    problema(c.post(url, json={"numero_carnet": "000999"}, headers=api.marta), 409, "REGLA_INCUMPLIDA")
    problema(c.post(url, json={"numero_carnet": str(api.id_ana)}, headers=api.ana), 403, "PROHIBIDO")
    ficha = c.post(url, json={"numero_carnet": str(api.id_ana)}, headers=api.marta).json()
    assert ficha["nombre"] == "Socio anónimo" and ficha["documento"] is None and ficha["contacto"] is None
    assert (ficha["estado"], ficha["baja_el"], ficha["anonimizado_el"]) == ("BAJA", HOY.isoformat(), HOY.isoformat())
    # Su cuenta ya no existe: el token deja de valer.
    problema(c.get(f"{P}/socios/{api.id_ana}", headers=api.ana), 401, "NO_AUTENTICADO")
    ids = [s["id"] for s in c.get(f"{P}/socios", headers=api.marta).json()["elementos"]]
    assert api.id_ana not in ids
    vista = c.get(f"{P}/privacidad", headers=api.marta).json()
    assert [s["id"] for s in vista["anonimizados_recientes"]] == [api.id_ana]
    problema(c.post(url, json={"numero_carnet": str(api.id_ana)}, headers=api.marta), 409, "REGLA_INCUMPLIDA")


def test_aplicar_plazos_a_mano(api):
    resultado = api.cliente.post(f"{P}/privacidad/aplicar", headers=api.marta).json()
    assert resultado == {
        "fecha": HOY.isoformat(),
        "bajas_por_caducidad": 0,
        "anonimizados": 0,
        "con_deuda": 0,
        "prestamos_desligados": 0,
        "codigos_borrados": 0,
        "apuntes_borrados": 0,
    }
    problema(api.cliente.post(f"{P}/privacidad/aplicar", headers=api.ana), 403, "PROHIBIDO")
