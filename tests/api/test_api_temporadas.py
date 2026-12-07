"""Temporadas en la API: programarlas, verlas en público y el progreso de cada socio.

"Hoy" es el martes 10/03/2026. La temporada de primavera va del 01/03 al 31/05/2026 con 3 retos
(un clásico, una película, algo de la sección DVD), premios en 1 (sin puntos) y 2 (+10), y 40
puntos al completar.
"""

from apoyo import problema

URL = "/api/v1"
PRIMAVERA = {
    "nombre": "Ruta de primavera 2026",
    "inicio": "2026-03-01",
    "fin": "2026-05-31",
    "puntos_final": 40,
    "rutas": [
        {
            "nombre": "Ruta general",
            "edad_minima": 12,
            "retos": [
                {"titulo": "Un clásico", "tipo": "OBRA_ANTERIOR", "parametro": "1950"},
                {"titulo": "Prueba otro formato", "tipo": "TIPO_OBRA", "parametro": "audiovisual"},
                {"titulo": "Pasa por el cine", "tipo": "SECCION", "parametro": "dvd"},
            ],
        }
    ],
    "premios": [
        {"retos": 1, "descripcion": "Sello «Primer paso»"},
        {"retos": 2, "descripcion": "Diez puntos", "puntos": 10},
    ],
}


def crear(api, **cambios) -> dict:
    respuesta = api.cliente.post(f"{URL}/temporadas", json=PRIMAVERA | cambios, headers=api.marta)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def prestar(api, codigo):
    respuesta = api.cliente.post(
        f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": codigo}, headers=api.marta
    )
    assert respuesta.status_code == 201, respuesta.text


def test_programar_y_ver_en_publico(api):
    assert api.cliente.get(f"{URL}/temporadas/actual").json() is None
    problema(api.cliente.post(f"{URL}/temporadas", json=PRIMAVERA, headers=api.ana), 403, "PROHIBIDO")
    tipos = api.cliente.get(f"{URL}/temporadas/tipos-reto", headers=api.marta).json()
    assert len(tipos["tipos"]) == 7 and tipos["tipos_obra"] == ["libro", "revista", "audiovisual"]
    problema(api.cliente.get(f"{URL}/temporadas/tipos-reto", headers=api.ana), 403, "PROHIBIDO")
    sin_seccion = PRIMAVERA["rutas"][0] | {"retos": [{"titulo": "X", "tipo": "SECCION", "parametro": "ZZ"}]}
    problema(
        api.cliente.post(f"{URL}/temporadas", json=PRIMAVERA | {"rutas": [sin_seccion]}, headers=api.marta),
        404,
        "NO_ENCONTRADO",
    )
    problema(
        api.cliente.post(f"{URL}/temporadas", json=PRIMAVERA | {"fin": "2026-02-01"}, headers=api.marta),
        422,
        "DATO_INVALIDO",
    )
    creada = crear(api)
    assert (creada["empezada"], creada["terminada"]) == (True, False)
    retos = creada["rutas"][0]["retos"]
    assert [r["parametro"] for r in retos] == ["1950", "audiovisual", "DVD"]
    assert [r["explicacion"] for r in retos] == [
        "Llévate 1 obra publicada antes de 1950",
        "Llévate 1 película o audiovisual",
        "Llévate 1 obra de la sección Cine",
    ]
    assert api.cliente.get(f"{URL}/temporadas/actual").json() == creada  # Sin sesión: portal y quiosco.
    problema(
        api.cliente.post(
            f"{URL}/temporadas", json=PRIMAVERA | {"inicio": "2026-05-31", "fin": "2026-06-30"}, headers=api.marta
        ),
        409,
        "REGLA_INCUMPLIDA",
    )
    verano = crear(api, nombre="Verano 2026", inicio="2026-06-01", fin="2026-08-31", premios=None)
    assert [p["retos"] for p in verano["premios"]] == [1, 2, 3, 4, 5]  # Sin premios: los de fábrica.
    lista = api.cliente.get(f"{URL}/temporadas", headers=api.marta).json()
    assert [t["nombre"] for t in lista] == ["Verano 2026", "Ruta de primavera 2026"]
    cambio = f"{URL}/temporadas/{creada['id']}"
    problema(api.cliente.patch(cambio, json={"puntos_final": 60}, headers=api.marta), 409, "REGLA_INCUMPLIDA")
    assert api.cliente.patch(cambio, json={"nombre": "Primavera"}, headers=api.marta).json()["nombre"] == "Primavera"
    otra = api.cliente.patch(f"{URL}/temporadas/{verano['id']}", json={"puntos_final": 60}, headers=api.marta)
    assert otra.json()["puntos_final"] == 60  # Aún no ha empezado.
    problema(api.cliente.get(f"{URL}/temporadas/999", headers=api.marta), 404, "NO_ENCONTRADO")


def test_progreso_premios_y_sello_del_socio(api):
    crear(api)
    mia = f"{URL}/socios/{api.id_ana}/temporada"
    inicial = api.cliente.get(mia, headers=api.ana).json()
    assert inicial["sellos"] == [] and inicial["progreso"]["cumplidos"] == 0
    problema(api.cliente.get(mia, headers=api.luis), 403, "PROHIBIDO")
    prestar(api, "QJ-0001")  # Un clásico: 1 reto, premio sin puntos.
    prestar(api, "AL-0001")  # Película de la sección DVD: 2 retos más -> +10 y, completada, +40 y sello.
    progreso = api.cliente.get(mia, headers=api.ana).json()["progreso"]
    assert [(r["hecho"], r["cumplido"]) for r in progreso["retos"]] == [(1, True), (1, True), (1, True)]
    assert [p["alcanzado"] for p in progreso["premios"]] == [True, True]
    assert (progreso["cumplidos"], progreso["completada"], progreso["ruta"]) == (3, True, "Ruta general")
    assert progreso["sello"]["fecha"] == "2026-03-10"
    assert api.cliente.get(mia, headers=api.marta).json()["sellos"] == [progreso["sello"]]
    puntos = api.cliente.get(f"{URL}/socios/{api.id_ana}/fidelidad", headers=api.ana).json()
    assert [(m["motivo"], m["detalle"], m["puntos"]) for m in puntos["movimientos"]] == [
        ("RUTA", "Ruta de primavera 2026: 3 retos cumplidos", 40),
        ("RUTA", "Ruta de primavera 2026: 2 retos cumplidos", 10),
    ]
