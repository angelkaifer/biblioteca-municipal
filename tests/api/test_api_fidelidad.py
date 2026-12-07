"""Plan de fidelidad en la API: reglas, nivel del socio y condiciones con beneficios."""

from apoyo import problema

URL = "/api/v1"


def test_las_reglas_las_ve_cualquier_cuenta_y_las_cambia_el_personal(api):
    reglas = api.cliente.get(f"{URL}/fidelidad", headers=api.ana).json()
    assert (reglas["puntos_por_anio"], reglas["tope_semanal"], reglas["meses_uso"]) == (25, 100, 12)
    assert [(n["nombre"], n["desde"]) for n in reglas["niveles"]] == [
        ("Lector", 0),
        ("Lector habitual", 150),
        ("Gran lector", 400),
        ("Lector de honor", 700),
    ]
    assert reglas["niveles"][1]["beneficios"] == [
        "1 préstamo más a la vez",
        "1 renovación más por préstamo",
        "2 días más para recoger una reserva",
    ]
    problema(api.cliente.patch(f"{URL}/fidelidad", json={"puntos_por_anio": 30}, headers=api.ana), 403, "PROHIBIDO")
    problema(api.cliente.get(f"{URL}/fidelidad"), 401, "NO_AUTENTICADO")
    cambiadas = api.cliente.patch(f"{URL}/fidelidad", json={"puntos_por_anio": 30}, headers=api.marta).json()
    assert cambiadas["puntos_por_anio"] == 30 and len(cambiadas["niveles"]) == 4


def test_reglas_no_validas(api):
    problema(api.cliente.patch(f"{URL}/fidelidad", json={"tope_semanal": 0}, headers=api.marta), 422, "DATO_INVALIDO")
    sin_cero = {"niveles": [{"nombre": "Socio", "desde": 10}]}
    assert (
        "empezar en 0"
        in problema(api.cliente.patch(f"{URL}/fidelidad", json=sin_cero, headers=api.marta), 422, "DATO_INVALIDO")[
            "detail"
        ]
    )
    assert api.cliente.get(f"{URL}/fidelidad", headers=api.marta).json()["niveles"][0]["nombre"] == "Lector"


def test_nivel_del_socio_con_sus_puntos(api):
    api.cliente.post(f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}, headers=api.marta)
    api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.marta)  # El mismo día: a tiempo, +10.
    nivel = api.cliente.get(f"{URL}/socios/{api.id_ana}/fidelidad", headers=api.ana).json()
    # Alta hoy (10/03/2026): 0 años; cuenta el uso desde el 11/03/2025.
    assert {
        k: nivel[k]
        for k in ("fecha", "anios", "puntos_antiguedad", "puntos_uso", "total", "uso_desde", "faltan", "sellos")
    } == {
        "fecha": "2026-03-10",
        "anios": 0,
        "puntos_antiguedad": 0,
        "puntos_uso": 10,
        "total": 10,
        "uso_desde": "2025-03-11",
        "faltan": 140,
        "sellos": [],
    }
    assert (nivel["nivel"]["nombre"], nivel["siguiente"]["nombre"]) == ("Lector", "Lector habitual")
    assert nivel["movimientos"] == [
        {
            "fecha": "2026-03-10",
            "motivo": "DEVOLUCION",
            "puntos": 10,
            "detalle": "Devolución a tiempo: «Don Quijote de la Mancha»",
        }
    ]
    problema(api.cliente.get(f"{URL}/socios/{api.id_ana}/fidelidad", headers=api.luis), 403, "PROHIBIDO")
    assert api.cliente.get(f"{URL}/socios/{api.id_ana}/fidelidad", headers=api.marta).status_code == 200


def test_las_condiciones_llevan_los_beneficios_del_nivel(api):
    niveles = [
        {"nombre": "Socio", "desde": 0},
        {"nombre": "Constante", "desde": 10, "prestamos_extra": 1, "renovaciones_extra": 1, "dias_extra_recoger": 2},
    ]
    api.cliente.patch(f"{URL}/fidelidad", json={"niveles": niveles}, headers=api.marta)
    api.cliente.post(f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}, headers=api.marta)
    api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.marta)
    condiciones = api.cliente.get(f"{URL}/socios/{api.id_ana}/condiciones", headers=api.ana).json()
    assert (
        condiciones["limite_prestamos"],
        condiciones["renovaciones"],
        condiciones["dias_para_recoger"],
        condiciones["motivo"],
    ) == (6, 2, 5, "socio adulto, nivel Constante")
