"""Socios y pagos: inscripción, consulta de lo propio, suspensiones, bajas y cobros."""

from datetime import timedelta
from decimal import Decimal

from apoyo import HOY, problema

URL = "/api/v1"
NUEVO = {"nombre": "Pablo", "apellidos": "Ruiz Gil", "documento": "11111111H", "fecha_nacimiento": "1985-02-01",
         "contacto": {"email": "pablo@ejemplo.es", "telefono": "+34 600 123 456"}}


def test_inscribir_con_cuenta_y_entrar(api):
    respuesta = api.cliente.post(f"{URL}/socios", json=NUEVO | {"contrasena_inicial": "clave inicial 1"},
                                 headers=api.marta)
    assert respuesta.status_code == 201
    socio = respuesta.json()
    assert socio["numero_carnet"] == "000004" and socio["tipo"] == "ADULTO" and socio["limite_prestamos"] == 5
    assert socio["contacto"]["telefono"] == "600123456" and socio["multas_pendientes"] == "0.00"
    assert "contrasena" not in respuesta.text and "hash" not in respuesta.text
    pablo = api.entrar("pablo@ejemplo.es", "clave inicial 1")
    assert api.cliente.get(f"{URL}/socios/{socio['id']}", headers=pablo).status_code == 200


def test_inscribir_sin_cuenta(api):
    respuesta = api.cliente.post(f"{URL}/socios", json=NUEVO, headers=api.marta)
    assert respuesta.status_code == 201
    problema(api.cliente.post(f"{URL}/auth/token", data={"username": "pablo@ejemplo.es", "password": "x"}),
             401, "NO_AUTENTICADO")


def test_documento_repetido_o_mal_escrito(api):
    api.cliente.post(f"{URL}/socios", json=NUEVO, headers=api.marta)
    problema(api.cliente.post(f"{URL}/socios", json=NUEVO, headers=api.marta), 409, "DUPLICADO")
    problema(api.cliente.post(f"{URL}/socios", json=NUEVO | {"documento": "11111111A"}, headers=api.marta),
             422, "DATO_INVALIDO")


def test_email_de_cuenta_ocupado_no_deja_socio_a_medias(api):
    datos = NUEVO | {"contrasena_inicial": "clave inicial 1", "email_acceso": "ana@ejemplo.es"}
    problema(api.cliente.post(f"{URL}/socios", json=datos, headers=api.marta), 409, "DUPLICADO")
    assert api.cliente.get(f"{URL}/socios", headers=api.marta).json()["total"] == 3


def test_un_socio_solo_ve_lo_suyo(api):
    assert api.cliente.get(f"{URL}/socios/{api.id_ana}", headers=api.ana).json()["nombre"] == "Ana"
    for ruta in ("", "/prestamos", "/avisos", "/pagos"):
        problema(api.cliente.get(f"{URL}/socios/{api.id_luis}{ruta}", headers=api.ana), 403, "PROHIBIDO")


def test_listado_de_socios_paginado(api):
    cuerpo = api.cliente.get(f"{URL}/socios", params={"limite": 2, "desde": 1}, headers=api.marta).json()
    assert [s["nombre"] for s in cuerpo["elementos"]] == ["Luis", "Eva"] and cuerpo["total"] == 3


def test_renovar_carnet_y_cambiar_contacto(api):
    datos = {"caducidad_carnet": "2035-01-01", "contacto": {"email": "ana.nueva@ejemplo.es"}}
    socio = api.cliente.patch(f"{URL}/socios/{api.id_ana}", json=datos, headers=api.marta).json()
    assert socio["caducidad_carnet"] == "2035-01-01" and socio["contacto"]["email"] == "ana.nueva@ejemplo.es"


def test_no_se_cambian_las_multas_a_mano(api):
    problema(api.cliente.patch(f"{URL}/socios/{api.id_ana}", json={"multas_pendientes": "0"}, headers=api.marta),
             422, "DATO_INVALIDO")


def test_suspender_y_levantar(api):
    hasta = (HOY + timedelta(days=7)).isoformat()
    socio = api.cliente.post(f"{URL}/socios/{api.id_eva}/suspension", json={"hasta": hasta}, headers=api.marta).json()
    assert socio["estado"] == "SUSPENDIDO" and socio["suspendido_hasta"] == hasta
    prestamo = {"socio_id": api.id_eva, "codigo_barras": "QJ-0001"}
    assert "suspendido" in problema(api.cliente.post(f"{URL}/prestamos", json=prestamo, headers=api.marta),
                                    409, "REGLA_INCUMPLIDA")["detail"]
    assert api.cliente.delete(f"{URL}/socios/{api.id_eva}/suspension", headers=api.marta).json()["estado"] == "ACTIVO"


def test_baja_de_socio_desactiva_su_sesion(api):
    socio = api.cliente.post(f"{URL}/socios/{api.id_luis}/baja", headers=api.marta).json()
    assert socio["estado"] == "BAJA"
    problema(api.cliente.get(f"{URL}/auth/yo", headers=api.luis), 401, "NO_AUTENTICADO")
    problema(api.cliente.post(f"{URL}/socios/{api.id_luis}/baja", headers=api.marta), 409, "REGLA_INCUMPLIDA")


def test_cobrar_parte_de_la_deuda(api, monkeypatch):
    from apoyo import fijar_hoy

    api.cliente.post(f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}, headers=api.marta)
    fijar_hoy(monkeypatch, HOY + timedelta(days=26))  # 21 días de plazo + 5 de retraso x 0,50 € = 2,50 €.
    assert api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.marta).json()["cargo"] == "2.50"
    recibo = api.cliente.post(f"{URL}/socios/{api.id_ana}/pagos", json={"importe": "1.00"}, headers=api.marta)
    assert recibo.status_code == 201 and recibo.json()["importe"] == "1.00"
    assert Decimal(api.cliente.get(f"{URL}/socios/{api.id_ana}", headers=api.ana).json()["multas_pendientes"]) == Decimal("1.50")
    assert len(api.cliente.get(f"{URL}/socios/{api.id_ana}/pagos", headers=api.ana).json()) == 1
    assert "supera la deuda" in problema(
        api.cliente.post(f"{URL}/socios/{api.id_ana}/pagos", json={"importe": "5.00"}, headers=api.marta),
        409, "REGLA_INCUMPLIDA")["detail"]


def test_importe_cero_o_negativo(api):
    problema(api.cliente.post(f"{URL}/socios/{api.id_ana}/pagos", json={"importe": "0"}, headers=api.marta),
             422, "DATO_INVALIDO")
