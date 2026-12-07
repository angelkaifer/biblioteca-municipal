"""Lo que usa el portal del socio: código de acceso, activar, límite de intentos, reservas,
condiciones, contacto y si un préstamo se puede renovar."""

from apoyo import CLAVE, problema

URL = "/api/v1"


def prestar(api, socio_id: int, codigo: str):
    return api.cliente.post(f"{URL}/prestamos", json={"socio_id": socio_id, "codigo_barras": codigo}, headers=api.marta)


def dar_codigo(api, id_socio: int) -> dict:
    respuesta = api.cliente.post(f"{URL}/socios/{id_socio}/codigo-acceso", headers=api.marta)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def activar(api, carnet: str, codigo: str, contrasena: str = "mi contraseña nueva", **extra):
    return api.cliente.post(f"{URL}/auth/activar",
                            json={"numero_carnet": carnet, "codigo": codigo, "contrasena": contrasena} | extra)


# ===================== Código de acceso y activación =====================
def test_eva_activa_su_cuenta_con_el_codigo_del_mostrador(api):
    entregado = dar_codigo(api, api.id_eva)
    assert entregado["numero_carnet"] == "000003" and len(entregado["codigo"]) == 9
    respuesta = activar(api, "3", entregado["codigo"].lower(), email="eva@ejemplo.es")
    assert respuesta.status_code == 200
    sesion = {"Authorization": f"Bearer {respuesta.json()['access_token']}"}
    yo = api.cliente.get(f"{URL}/auth/yo", headers=sesion).json()
    assert yo["email"] == "eva@ejemplo.es" and yo["socio_id"] == api.id_eva and yo["rol"] == "SOCIO"
    api.entrar("eva@ejemplo.es", "mi contraseña nueva")
    problema(activar(api, "3", entregado["codigo"]), 409, "REGLA_INCUMPLIDA")  # Un solo uso.


def test_solo_el_personal_da_codigos(api):
    problema(api.cliente.post(f"{URL}/socios/{api.id_ana}/codigo-acceso", headers=api.ana), 403, "PROHIBIDO")
    problema(api.cliente.post(f"{URL}/socios/{api.id_ana}/codigo-acceso"), 401, "NO_AUTENTICADO")
    problema(api.cliente.post(f"{URL}/socios/99/codigo-acceso", headers=api.marta), 404, "NO_ENCONTRADO")


def test_recuperar_la_contrasena_cierra_la_sesion_vieja(api):
    entregado = dar_codigo(api, api.id_ana)
    assert activar(api, "000001", entregado["codigo"]).status_code == 200
    problema(api.cliente.get(f"{URL}/auth/yo", headers=api.ana), 401, "NO_AUTENTICADO")
    api.entrar("ana@ejemplo.es", "mi contraseña nueva")


def test_activar_con_datos_malos(api):
    entregado = dar_codigo(api, api.id_eva)
    problema(activar(api, "3", entregado["codigo"], "corta"), 422, "DATO_INVALIDO")
    problema(activar(api, "3", entregado["codigo"], email="ana@ejemplo.es"), 409, "DUPLICADO")  # Email de Ana.
    detalle = problema(activar(api, "000099", entregado["codigo"]), 409, "REGLA_INCUMPLIDA")["detail"]
    assert detalle == "El número de carnet o el código de acceso no son válidos"
    assert activar(api, "3", entregado["codigo"], email="eva@ejemplo.es").status_code == 200  # Seguía valiendo.


# ===================== Límite de intentos =====================
def test_cinco_fallos_bloquean_esa_cuenta(api):
    for _ in range(5):
        problema(api.cliente.post(f"{URL}/auth/token", data={"username": "ana@ejemplo.es", "password": "mala"}),
                 401, "NO_AUTENTICADO")
    # Ni con la contraseña buena, y sin decir si el email existe.
    respuesta = api.cliente.post(f"{URL}/auth/token", data={"username": "ana@ejemplo.es", "password": CLAVE})
    problema(respuesta, 429, "DEMASIADOS_INTENTOS")
    assert 1 <= int(respuesta.headers["Retry-After"]) <= 15 * 60
    api.entrar("luis@ejemplo.es")  # Otra cuenta sigue entrando (la IP aún no llega a 20).


def test_acertar_olvida_los_fallos_de_la_cuenta(api):
    for _ in range(4):
        api.cliente.post(f"{URL}/auth/token", data={"username": "ana@ejemplo.es", "password": "mala"})
    api.entrar("ana@ejemplo.es")
    for _ in range(4):
        api.cliente.post(f"{URL}/auth/token", data={"username": "ana@ejemplo.es", "password": "mala"})
    api.entrar("ana@ejemplo.es")


def test_tambien_se_limita_activar(api):
    for _ in range(5):
        problema(activar(api, "000001", "AAAA-AAAA"), 409, "REGLA_INCUMPLIDA")
    entregado = dar_codigo(api, api.id_ana)
    problema(activar(api, "1", entregado["codigo"]), 429, "DEMASIADOS_INTENTOS")  # Mismo carnet sin ceros.


# ===================== Lo del socio =====================
def test_reservas_y_condiciones(api):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_eva, "QJ-0002")
    api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.luis)
    reservas = api.cliente.get(f"{URL}/socios/{api.id_luis}/reservas", headers=api.luis).json()
    assert reservas == [{"obra_id": api.id_quijote, "titulo": "Don Quijote de la Mancha", "tipo": "libro",
                         "posicion": 1, "en_cola": 1}]
    condiciones = api.cliente.get(f"{URL}/socios/{api.id_ana}/condiciones", headers=api.ana).json()
    assert condiciones == {"limite_prestamos": 5, "prestamos_abiertos": 1, "renovaciones": 1, "dias_para_aceptar": 3,
                           "dias_para_recoger": 3,
                           "motivo": "socio adulto", "nivel": None, "plazos": {"libro": 21, "revista": 7, "audiovisual": 3}}


def test_prestamos_dicen_si_se_pueden_renovar(api):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_eva, "QJ-0002")
    prestar(api, api.id_ana, "AL-0001")
    api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.luis)
    abiertos = api.cliente.get(f"{URL}/socios/{api.id_ana}/prestamos", params={"activos": True}, headers=api.ana).json()
    motivos = {p["codigo_barras"]: p["motivo_no_renovar"] for p in abiertos}
    assert motivos == {"QJ-0001": "'Don Quijote de la Mancha' tiene socios en lista de espera", "AL-0001": None}
    assert api.cliente.post(f"{URL}/prestamos/AL-0001/renovar", headers=api.ana).status_code == 200
    abiertos = api.cliente.get(f"{URL}/socios/{api.id_ana}/prestamos", params={"activos": True}, headers=api.ana).json()
    assert "ya se renovó" in {p["codigo_barras"]: p["motivo_no_renovar"] for p in abiertos}["AL-0001"]


def test_el_socio_cambia_su_email_y_telefono(api):
    datos = {"email": "ana.casa@ejemplo.es", "telefono": "611 222 333"}
    socio = api.cliente.patch(f"{URL}/socios/{api.id_ana}/contacto", json=datos, headers=api.ana).json()
    assert socio["contacto"]["email"] == "ana.casa@ejemplo.es" and socio["contacto"]["telefono"] == "611222333"
    assert socio["contacto"]["direccion"]["municipio"] == "Madrid"  # La dirección no se toca.
    api.entrar("ana@ejemplo.es")  # El email de acceso es otro y no cambia.
    problema(api.cliente.patch(f"{URL}/socios/{api.id_luis}/contacto", json=datos, headers=api.ana), 403, "PROHIBIDO")
    problema(api.cliente.patch(f"{URL}/socios/{api.id_ana}/contacto", json={"email": "no"}, headers=api.ana),
             422, "DATO_INVALIDO")
    sin_telefono = api.cliente.patch(f"{URL}/socios/{api.id_ana}/contacto", json={"email": "ana.casa@ejemplo.es",
                                                                                 "telefono": ""}, headers=api.ana)
    assert sin_telefono.json()["contacto"]["telefono"] is None
