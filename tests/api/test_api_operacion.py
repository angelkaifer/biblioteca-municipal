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
        "codigo_barras": "QJ-0001",
        "obra_id": api.id_quijote,
        "titulo": "Don Quijote de la Mancha",
        "socio_id": api.id_ana,
        "fecha_salida": "2026-03-10",
        "fecha_limite": "2026-03-31",
        "renovaciones": 0,
        "desde_lista": False,
        "fecha_devolucion": None,
        "estado_al_devolver": None,
        "cargo": None,
        "motivo_no_renovar": None,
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
    assert renovado["renovaciones"] == 1 and renovado["fecha_limite"] == "2026-04-21"  # 31/03 + 21 días.
    assert (
        "ya se renovó"
        in problema(api.cliente.post(f"{URL}/prestamos/QJ-0001/renovar", headers=api.ana), 409, "REGLA_INCUMPLIDA")[
            "detail"
        ]
    )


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


def test_turno_aceptado_desde_casa_y_recogido_en_el_mostrador(api):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_eva, "QJ-0002")
    reserva = api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.luis)
    assert reserva.status_code == 201 and reserva.json() == {
        "obra_id": api.id_quijote,
        "socio_id": api.id_luis,
        "posicion": 1,
    }
    cola = api.cliente.get(f"{URL}/obras/{api.id_quijote}/lista-espera", headers=api.marta).json()
    assert cola == [{"id": api.id_luis, "nombre_completo": "Luis Martín Ruiz"}]
    # Luis está suspendido hasta mañana cuando vuelve la copia: le toca igual y se le aparta.
    hasta = (HOY + timedelta(days=1)).isoformat()
    api.cliente.post(f"{URL}/socios/{api.id_luis}/suspension", json={"hasta": hasta}, headers=api.marta)
    api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.marta)
    (aviso,) = api.cliente.get(f"{URL}/socios/{api.id_luis}/avisos", headers=api.luis).json()
    # A mano: le toca el 10/03; 3 días contando ese -> hasta el 12/03.
    assert (aviso["codigo_barras"], aviso["estado"], aviso["fecha_limite"], aviso["dias_restantes"]) == (
        "QJ-0001",
        "POR_DECIDIR",
        "2026-03-12",
        3,
    )
    assert "suspendido" in aviso["impedimento"]
    publico = api.cliente.get(f"{URL}/obras/{api.id_quijote}/ejemplares").json()
    assert publico[0]["situacion"] == "APARTADO" and "Luis" not in str(publico)  # Sin decir para quién.
    # Aceptar lo hace el propio socio desde casa (no otro socio) y no es un préstamo.
    problema(api.cliente.post(f"{URL}/avisos/QJ-0001/aceptar", headers=api.ana), 403, "PROHIBIDO")
    aceptado = api.cliente.post(f"{URL}/avisos/QJ-0001/aceptar", headers=api.luis)
    assert aceptado.status_code == 200
    assert (aceptado.json()["estado"], aceptado.json()["aceptado_el"], aceptado.json()["fecha_limite"]) == (
        "ACEPTADO",
        "2026-03-10",
        "2026-03-13",
    )  # 3 días más para recogerla.
    problema(api.cliente.post(f"{URL}/avisos/QJ-0001/aceptar", headers=api.luis), 409, "REGLA_INCUMPLIDA")
    assert api.cliente.get(f"{URL}/socios/{api.id_luis}/prestamos", headers=api.luis).json() == []
    # Recoger es prestar en el mostrador: otro socio no puede; Luis, cuando no esté suspendido.
    datos = {"socio_id": api.id_luis, "codigo_barras": "QJ-0001"}
    problema(
        api.cliente.post(
            f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}, headers=api.marta
        ),
        409,
        "REGLA_INCUMPLIDA",
    )
    problema(api.cliente.post(f"{URL}/prestamos", json=datos, headers=api.marta), 409, "REGLA_INCUMPLIDA")
    api.cliente.delete(f"{URL}/socios/{api.id_luis}/suspension", headers=api.marta)
    recogido = api.cliente.post(f"{URL}/prestamos", json=datos, headers=api.marta)
    assert recogido.status_code == 201
    assert (recogido.json()["socio_id"], recogido.json()["desde_lista"], recogido.json()["fecha_limite"]) == (
        api.id_luis,
        True,
        "2026-03-31",
    )  # Sale hoy, 10/03 + 21 días.
    assert api.cliente.get(f"{URL}/avisos", headers=api.marta).json() == []


def test_plazos_de_la_lista_de_espera(api):
    assert api.cliente.get(f"{URL}/avisos/plazos", headers=api.ana).json() == {
        "dias_para_aceptar": 3,
        "dias_para_recoger": 3,
    }
    problema(api.cliente.get(f"{URL}/avisos/plazos"), 401, "NO_AUTENTICADO")
    problema(
        api.cliente.patch(f"{URL}/avisos/plazos", json={"dias_para_aceptar": 5}, headers=api.ana), 403, "PROHIBIDO"
    )
    cambiados = api.cliente.patch(f"{URL}/avisos/plazos", json={"dias_para_aceptar": 5}, headers=api.marta)
    assert cambiados.json() == {"dias_para_aceptar": 5, "dias_para_recoger": 3}
    problema(
        api.cliente.patch(f"{URL}/avisos/plazos", json={"dias_para_recoger": 15}, headers=api.marta),
        422,
        "DATO_INVALIDO",
    )
    problema(api.cliente.patch(f"{URL}/avisos/plazos", json={}, headers=api.marta), 422, "DATO_INVALIDO")
    condiciones = api.cliente.get(f"{URL}/socios/{api.id_ana}/condiciones", headers=api.ana).json()
    assert condiciones["dias_para_aceptar"] == 5


def test_renunciar_y_cancelar_reserva(api):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_eva, "QJ-0002")
    api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.luis)
    assert api.cliente.delete(f"{URL}/reservas/{api.id_quijote}", headers=api.luis).status_code == 204
    problema(api.cliente.delete(f"{URL}/reservas/{api.id_quijote}", headers=api.luis), 409, "REGLA_INCUMPLIDA")


def test_el_personal_reserva_indicando_el_socio(api):
    prestar(api, api.id_ana, "QJ-0001")
    prestar(api, api.id_luis, "QJ-0002")
    problema(
        api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.marta), 422, "DATO_INVALIDO"
    )
    datos = {"obra_id": api.id_quijote, "socio_id": api.id_eva}
    assert api.cliente.post(f"{URL}/reservas", json=datos, headers=api.marta).json()["posicion"] == 1
    problema(
        api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote, "socio_id": api.id_eva}, headers=api.ana),
        403,
        "PROHIBIDO",
    )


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
        ("QJ-0001", "Ana García López", 0)
    ]
    assert api.cliente.get(f"{URL}/informes/deudores", headers=api.marta).json() == [
        {"socio_id": api.id_luis, "nombre_completo": "Luis Martín Ruiz", "multas_pendientes": "1.50"}
    ]
    assert api.cliente.get(f"{URL}/informes/resumen", headers=api.marta).json() == {
        "cargos": "2.00",
        "cobrado": "0.50",
        "pendiente": "1.50",
    }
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


def test_prestamo_hecho_sin_conexion_cuenta_desde_su_dia(api):
    datos = {"socio_id": api.id_ana, "codigo_barras": "QJ-0001", "fecha": "2026-03-05"}
    cuerpo = api.cliente.post(f"{URL}/prestamos", json=datos, headers=api.marta).json()
    # Salió el 05/03 (hoy es 10/03): 05/03 + 21 días = 26/03.
    assert cuerpo["fecha_salida"] == "2026-03-05" and cuerpo["fecha_limite"] == "2026-03-26"


def test_devolucion_sin_conexion_multa_hasta_su_dia(api, monkeypatch):
    prestar(api, api.id_ana, "QJ-0001")  # Vence el 31/03.
    fijar_hoy(monkeypatch, HOY + timedelta(days=29))  # 08/04: hoy serían 8 días × 0,50 = 4,00 €.
    devuelto = api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", json={"fecha": "2026-04-03"}, headers=api.marta)
    # Se devolvió el 03/04 sin conexión: 3 días de retraso × 0,50 € = 1,50 €.
    assert devuelto.json()["fecha_devolucion"] == "2026-04-03" and devuelto.json()["cargo"] == "1.50"


def test_fecha_sin_conexion_ni_futura_ni_de_hace_mas_de_una_semana(api):
    def con_fecha(dia: str):
        datos = {"socio_id": api.id_ana, "codigo_barras": "QJ-0001", "fecha": dia}
        return api.cliente.post(f"{URL}/prestamos", json=datos, headers=api.marta)

    assert "futura" in problema(con_fecha("2026-03-11"), 422, "DATO_INVALIDO")["detail"]
    assert "7 días" in problema(con_fecha("2026-03-02"), 422, "DATO_INVALIDO")["detail"]  # 8 días.
    assert con_fecha("2026-03-03").status_code == 201  # Justo 7 días: se admite.


def test_no_se_presta_con_un_dia_anterior_a_su_ultima_devolucion(api):
    api.cliente.post(
        f"{URL}/prestamos",
        json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001", "fecha": "2026-03-06"},
        headers=api.marta,
    )
    api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", json={"fecha": "2026-03-08"}, headers=api.marta)
    datos = {"socio_id": api.id_luis, "codigo_barras": "QJ-0001", "fecha": "2026-03-07"}
    detalle = problema(api.cliente.post(f"{URL}/prestamos", json=datos, headers=api.marta), 409, "REGLA_INCUMPLIDA")[
        "detail"
    ]
    assert "se devolvió el 08/03/2026" in detalle
    datos["fecha"] = "2026-03-08"  # El mismo día de la devolución sí.
    assert api.cliente.post(f"{URL}/prestamos", json=datos, headers=api.marta).status_code == 201
