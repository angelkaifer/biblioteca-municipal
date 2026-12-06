"""Operación diaria: prestar, renovar, devolver, reservar, avisos e informes."""

from datetime import timedelta

from apoyo import HOY, fijar_hoy, problema

URL = "/api/v1"


def prestar(api, socio_id: int, codigo: str):
    """Préstamo en el mostrador hecho por la bibliotecaria."""
    return api.cliente.post(f"{URL}/prestamos", json={"socio_id": socio_id, "codigo_barras": codigo}, headers=api.marta)


def test_prestar_con_fechas_del_servidor(api):
    respuesta = prestar(api, api.id_ana, "qj-0001")
    assert respuesta.status_code == 201
    # Hoy 10/03/2026 + 21 días de plazo de un libro = 31/03/2026.
    assert respuesta.json() == {
        "codigo_barras": "QJ-0001", "obra_id": api.id_quijote, "titulo": "Don Quijote de la Mancha",
        "socio_id": api.id_ana, "fecha_salida": "2026-03-10", "fecha_limite": "2026-03-31", "renovado": False, "desde_lista": False,
        "fecha_devolucion": None, "estado_al_devolver": None, "cargo": None, "motivo_no_renovar": None,
    }


def test_el_cliente_no_puede_mandar_la_fecha(api):
    datos = {"socio_id": api.id_ana, "codigo_barras": "QJ-0001", "fecha_salida": "2020-01-01"}
    problema(api.cliente.post(f"{URL}/prestamos", json=datos, headers=api.marta), 422, "DATO_INVALIDO")


def test_copia_ya_prestada_y_socio_que_no_existe(api):
    prestar(api, api.id_ana, "QJ-0001")
    assert "usa reservar" in problema(prestar(api, api.id_luis, "QJ-0001"), 409, "REGLA_INCUMPLIDA")["detail"]
    problema(prestar(api, 99, "QJ-0002"), 404, "NO_ENCONTRADO")


def test_solo_el_personal_presta_y_devuelve(api):
    datos = {"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}
    problema(api.cliente.post(f"{URL}/prestamos", json=datos, headers=api.ana), 403, "PROHIBIDO")
    prestar(api, api.id_ana, "QJ-0001")
    problema(api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.ana), 403, "PROHIBIDO")


def test_renovar_solo_lo_propio(api):
    prestar(api, api.id_ana, "QJ-0001")
    problema(api.cliente.post(f"{URL}/prestamos/QJ-0001/renovar", headers=api.luis), 403, "PROHIBIDO")
    problema(api.cliente.post(f"{URL}/prestamos/QJ-0002/renovar", headers=api.luis), 403, "PROHIBIDO")
    renovado = api.cliente.post(f"{URL}/prestamos/QJ-0001/renovar", headers=api.ana).json()
    assert renovado["renovado"] is True and renovado["fecha_limite"] == "2026-04-21"  # 31/03 + 21 días.
    assert "ya se renovó" in problema(api.cliente.post(f"{URL}/prestamos/QJ-0001/renovar", headers=api.ana),
                                      409, "REGLA_INCUMPLIDA")["detail"]


def test_devolver_danado_cobra_la_reposicion(api, monkeypatch):
    prestar(api, api.id_ana, "QJ-0001")
    fijar_hoy(monkeypatch, HOY + timedelta(days=3))
    devuelto = api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", json={"estado": "DANADO"}, headers=api.marta)
    cuerpo = devuelto.json()
    assert cuerpo["cargo"] == "20.00" and cuerpo["estado_al_devolver"] == "DANADO"
    assert cuerpo["fecha_devolucion"] == "2026-03-13"
    copia = api.cliente.get(f"{URL}/ejemplares/QJ-0001", headers=api.marta).json()
    assert copia["situacion"] == "EN_REPARACION"


def test_listado_de_prestamos_activos(api, monkeypatch):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_luis, "QJ-0002")
    api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.marta)
    todos = api.cliente.get(f"{URL}/prestamos", headers=api.marta).json()
    activos = api.cliente.get(f"{URL}/prestamos", params={"activos": True}, headers=api.marta).json()
    assert todos["total"] == 2 and [p["socio_id"] for p in activos["elementos"]] == [api.id_luis]
    propios = api.cliente.get(f"{URL}/socios/{api.id_ana}/prestamos", params={"activos": True}, headers=api.ana)
    assert propios.json() == []


def test_reserva_y_aviso_entregado_en_el_mostrador(api, monkeypatch):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_eva, "QJ-0002")
    reserva = api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.luis)
    assert reserva.status_code == 201 and reserva.json() == {"obra_id": api.id_quijote, "socio_id": api.id_luis,
                                                              "posicion": 1}
    cola = api.cliente.get(f"{URL}/obras/{api.id_quijote}/lista-espera", headers=api.marta).json()
    assert cola == [{"id": api.id_luis, "nombre_completo": "Luis Martín Ruiz"}]
    # Luis está suspendido cuando vuelve la copia: no pierde el turno, se le aparta con aviso.
    hasta = (HOY + timedelta(days=1)).isoformat()
    api.cliente.post(f"{URL}/socios/{api.id_luis}/suspension", json={"hasta": hasta}, headers=api.marta)
    api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.marta)
    avisos = api.cliente.get(f"{URL}/socios/{api.id_luis}/avisos", headers=api.luis).json()
    assert [a["codigo_barras"] for a in avisos] == ["QJ-0001"] and avisos[0]["fecha_limite"] == "2026-03-13"
    publico = api.cliente.get(f"{URL}/obras/{api.id_quijote}/ejemplares").json()
    assert publico[0]["situacion"] == "APARTADO" and "Luis" not in str(publico)  # Sin decir para quién.
    # Aceptar es entregar la copia: solo en el mostrador, ni siquiera el propio socio desde casa.
    problema(api.cliente.post(f"{URL}/avisos/QJ-0001/aceptar", headers=api.luis), 403, "PROHIBIDO")
    problema(api.cliente.post(f"{URL}/avisos/QJ-0001/aceptar", headers=api.marta), 409, "REGLA_INCUMPLIDA")
    api.cliente.delete(f"{URL}/socios/{api.id_luis}/suspension", headers=api.marta)
    aceptado = api.cliente.post(f"{URL}/avisos/QJ-0001/aceptar", headers=api.marta)
    assert aceptado.status_code == 201 and aceptado.json()["socio_id"] == api.id_luis


def test_renunciar_y_cancelar_reserva(api):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_eva, "QJ-0002")
    api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.luis)
    assert api.cliente.delete(f"{URL}/reservas/{api.id_quijote}", headers=api.luis).status_code == 204
    problema(api.cliente.delete(f"{URL}/reservas/{api.id_quijote}", headers=api.luis), 409, "REGLA_INCUMPLIDA")


def test_el_personal_reserva_indicando_el_socio(api):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_luis, "QJ-0002")
    problema(api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.marta),
             422, "DATO_INVALIDO")
    datos = {"obra_id": api.id_quijote, "socio_id": api.id_eva}
    assert api.cliente.post(f"{URL}/reservas", json=datos, headers=api.marta).json()["posicion"] == 1
    problema(api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote, "socio_id": api.id_eva},
                              headers=api.ana), 403, "PROHIBIDO")


def test_liberar_avisos_caducados(api, monkeypatch):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_eva, "QJ-0002")
    api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.luis)
    api.cliente.post(f"{URL}/socios/{api.id_luis}/suspension", json={"hasta": "2026-03-31"}, headers=api.marta)
    api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.marta)
    fijar_hoy(monkeypatch, HOY + timedelta(days=4))  # El aviso vencía el 13/03.
    retirados = api.cliente.post(f"{URL}/avisos/liberar-caducados", headers=api.marta).json()
    assert [a["codigo_barras"] for a in retirados] == ["QJ-0001"]
    copia = api.cliente.get(f"{URL}/ejemplares/QJ-0001", headers=api.marta).json()
    assert copia["situacion"] == "DISPONIBLE"


def test_informes_calculados_a_mano(api, monkeypatch):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_luis, "AL-0001")
    fijar_hoy(monkeypatch, HOY + timedelta(days=5))
    # Película: 3 días de plazo, 1,00 €/día. Devuelta el día 5 = 2 días tarde = 2,00 €.
    assert api.cliente.post(f"{URL}/prestamos/AL-0001/devolver", headers=api.marta).json()["cargo"] == "2.00"
    api.cliente.post(f"{URL}/socios/{api.id_luis}/pagos", json={"importe": "0.50"}, headers=api.marta)
    prestados = api.cliente.get(f"{URL}/informes/prestados", headers=api.marta).json()
    assert [(p["codigo_barras"], p["socio_nombre"], p["dias_retraso"]) for p in prestados] == [
        ("QJ-0001", "Ana García López", 0)]
    assert api.cliente.get(f"{URL}/informes/deudores", headers=api.marta).json() == [
        {"socio_id": api.id_luis, "nombre_completo": "Luis Martín Ruiz", "multas_pendientes": "1.50"}]
    assert api.cliente.get(f"{URL}/informes/resumen", headers=api.marta).json() == {
        "cargos": "2.00", "cobrado": "0.50", "pendiente": "1.50"}
    problema(api.cliente.get(f"{URL}/informes/resumen", headers=api.ana), 403, "PROHIBIDO")


def test_error_inesperado_no_filtra_detalles(api):
    from fastapi.testclient import TestClient

    def roto():
        raise RuntimeError("contraseña de la base de datos: 1234")

    api.app.add_api_route("/roto", roto)
    respuesta = TestClient(api.app, raise_server_exceptions=False).get("/roto")
    cuerpo = problema(respuesta, 500, "ERROR_INTERNO")
    assert cuerpo["detail"] == "Error interno" and "1234" not in respuesta.text


def test_ruta_inexistente_tambien_es_problem_details(api):
    problema(api.cliente.get(f"{URL}/nada"), 404, "NO_ENCONTRADO")
