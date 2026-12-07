"""Actividades en la API: programación, ficha pública, inscripciones, asistencia, valoraciones y calendario.

"Hoy" es el martes 10/03/2026 a mediodía. El club de lectura es el viernes 13/03/2026 de 18:00 a
19:30 (hora de Madrid, UTC+1), con 1 plaza.
"""

from datetime import date

from apoyo import fijar_hoy, problema

URL = "/api/v1"
CLUB = {
    "titulo": "Club de lectura: Nada",
    "categoria": "Club de lectura",
    "inicio": "2026-03-13T18:00",
    "fin": "2026-03-13T19:30",
    "lugar": "Sala polivalente",
    "aforo": 1,
    "descripcion": "Comentamos la novela de Carmen Laforet.",
}


def crear(api, **cambios) -> dict:
    respuesta = api.cliente.post(f"{URL}/actividades", json=CLUB | cambios, headers=api.marta)
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def apuntar(api, actividad, id_socio, cabeceras):
    return api.cliente.post(
        f"{URL}/actividades/{actividad['id']}/inscripciones", json={"socio_id": id_socio}, headers=cabeceras
    )


def test_programar_y_ficha_publica(api):
    problema(api.cliente.post(f"{URL}/actividades", json=CLUB, headers=api.ana), 403, "PROHIBIDO")
    club = crear(api)
    assert (club["inicio"], club["fin"], club["dia"]) == (
        "2026-03-13T18:00:00+01:00",
        "2026-03-13T19:30:00+01:00",
        "2026-03-13",
    )
    assert club["cierre_inscripcion"] == "2026-03-13T16:00:00+01:00" and club["inscripcion_abierta"]
    assert club["plazas"] == {"aforo": 1, "ocupadas": 0, "libres": 1, "en_espera": 0}
    publica = api.cliente.get(f"{URL}/actividades").json()  # Sin sesión: quiosco y web.
    assert [a["titulo"] for a in publica["elementos"]] == ["Club de lectura: Nada"] and publica["total"] == 1
    assert api.cliente.get(f"{URL}/actividades/categorias").json() == ["Club de lectura"]
    problema(api.cliente.get(f"{URL}/actividades/999"), 404, "NO_ENCONTRADO")
    problema(
        api.cliente.post(f"{URL}/actividades", json=CLUB | {"fin": "2026-03-13T17:00"}, headers=api.marta),
        422,
        "DATO_INVALIDO",
    )


def test_inscripcion_espera_y_baja_desde_el_portal(api):
    club = crear(api)
    ana = apuntar(api, club, api.id_ana, api.ana)
    assert ana.status_code == 201 and ana.json()["estado"] == "INSCRITO"
    luis = apuntar(api, club, api.id_luis, api.luis).json()
    assert (luis["estado"], luis["puesto_espera"]) == ("EN_ESPERA", 1)
    problema(apuntar(api, club, api.id_ana, api.luis), 403, "PROHIBIDO")  # No puede apuntar a otro.
    problema(apuntar(api, club, api.id_ana, api.ana), 409, "DUPLICADO")
    baja = api.cliente.delete(f"{URL}/actividades/{club['id']}/inscripciones/{api.id_ana}", headers=api.ana)
    assert baja.json()["estado"] == "BAJA"
    lista = api.cliente.get(f"{URL}/actividades/{club['id']}/inscripciones", headers=api.marta).json()
    assert [(i["socio_nombre"], i["estado"], i["desde_espera"]) for i in lista] == [
        ("Ana García López", "BAJA", False),
        ("Luis Martín Ruiz", "INSCRITO", True),
    ]
    problema(api.cliente.get(f"{URL}/actividades/{club['id']}/inscripciones", headers=api.ana), 403, "PROHIBIDO")
    mias = api.cliente.get(f"{URL}/socios/{api.id_luis}/actividades", headers=api.luis).json()
    assert [(m["actividad"]["titulo"], m["estado"]) for m in mias] == [("Club de lectura: Nada", "INSCRITO")]
    assert api.cliente.get(f"{URL}/socios/{api.id_ana}/actividades", headers=api.ana).json() == []  # Sin las bajas.


def test_asistencia_valoracion_y_puntos(api, monkeypatch):
    club = crear(api)
    apuntar(api, club, api.id_ana, api.ana)
    asistencia = f"{URL}/actividades/{club['id']}/asistencia/{api.id_ana}"
    problema(api.cliente.put(asistencia, json={"asistio": True}, headers=api.marta), 409, "REGLA_INCUMPLIDA")
    fijar_hoy(monkeypatch, date(2026, 3, 13))
    problema(api.cliente.put(asistencia, json={"asistio": True}, headers=api.ana), 403, "PROHIBIDO")
    assert api.cliente.put(asistencia, json={"asistio": True}, headers=api.marta).json()["asistio"] is True
    fijar_hoy(monkeypatch, date(2026, 3, 14))
    valorar = f"{URL}/actividades/{club['id']}/valoraciones"
    problema(
        api.cliente.post(valorar, json={"socio_id": api.id_luis, "estrellas": 5}, headers=api.luis),
        404,
        "NO_ENCONTRADO",
    )  # Luis no se apuntó.
    problema(
        api.cliente.post(valorar, json={"socio_id": api.id_ana, "estrellas": 6}, headers=api.ana), 422, "DATO_INVALIDO"
    )
    hecha = api.cliente.post(
        valorar, json={"socio_id": api.id_ana, "estrellas": 4, "comentario": "Muy bien"}, headers=api.ana
    )
    assert hecha.status_code == 201 and hecha.json()["estrellas"] == 4
    puntos = api.cliente.get(f"{URL}/socios/{api.id_ana}/fidelidad", headers=api.ana).json()
    assert [(m["motivo"], m["puntos"]) for m in puntos["movimientos"]] == [("VALORACION", 5), ("ASISTENCIA", 20)]
    comentarios = api.cliente.get(valorar, headers=api.marta).json()
    assert comentarios == [
        {
            "socio_id": api.id_ana,
            "socio_nombre": "Ana García López",
            "estrellas": 4,
            "comentario": "Muy bien",
            "fecha": "2026-03-14",
        }
    ]
    problema(api.cliente.get(valorar, headers=api.ana), 403, "PROHIBIDO")
    ficha = api.cliente.get(f"{URL}/actividades/{club['id']}").json()
    assert (ficha["valoraciones"], ficha["media"]) == (1, None)  # Con menos de 3 no se publica la media.
    (mia,) = api.cliente.get(f"{URL}/socios/{api.id_ana}/actividades", headers=api.ana).json()
    assert (mia["asistio"], mia["puede_valorar"], mia["estrellas"], mia["ultimo_dia_para_valorar"]) == (
        True,
        False,
        4,
        "2026-04-12",
    )
    resumen = api.cliente.get(f"{URL}/actividades/resumen", headers=api.marta).json()
    assert resumen == [
        {
            "categoria": "Club de lectura",
            "actividades": 1,
            "inscritos": 1,
            "asistentes": 1,
            "valoraciones": 1,
            "media": "4.0",
        }
    ]
    pasadas = api.cliente.get(f"{URL}/actividades?pasadas=true").json()
    assert pasadas["total"] == 1


def test_modificar_duplicar_y_cancelar(api):
    club = crear(api)
    url = f"{URL}/actividades/{club['id']}"
    cambiada = api.cliente.patch(url, json={"aforo": None, "lugar": "Salón de actos"}, headers=api.marta).json()
    assert (cambiada["plazas"]["aforo"], cambiada["lugar"]) == (None, "Salón de actos")
    otra = api.cliente.post(
        f"{url}/duplicar", json={"inicio": "2026-03-20T18:00", "fin": "2026-03-20T19:30"}, headers=api.marta
    )
    assert otra.status_code == 201 and otra.json()["dia"] == "2026-03-20"
    apuntar(api, club, api.id_ana, api.ana)
    cancelada = api.cliente.post(
        f"{url}/cancelar", json={"motivo": "Enfermedad de la ponente"}, headers=api.marta
    ).json()
    assert (cancelada["estado"], cancelada["inscripcion_abierta"]) == ("CANCELADA", False)
    assert "cancelada" in cancelada["motivo_cerrada"]
    problema(api.cliente.post(f"{url}/cancelar", json={"motivo": "Otra"}, headers=api.marta), 409, "REGLA_INCUMPLIDA")
    problema(apuntar(api, club, api.id_luis, api.luis), 409, "REGLA_INCUMPLIDA")


def test_calendario_ics(api):
    club = crear(api, titulo="Club; lectura, Nada")
    respuesta = api.cliente.get(f"{URL}/actividades/{club['id']}/calendario.ics")
    assert respuesta.status_code == 200 and respuesta.headers["content-type"].startswith("text/calendar")
    texto = respuesta.text
    assert texto.startswith("BEGIN:VCALENDAR\r\n") and texto.endswith("END:VCALENDAR\r\n")
    assert "DTSTART:20260313T170000Z\r\n" in texto and "DTEND:20260313T183000Z\r\n" in texto  # 18:00 en Madrid.
    assert "SUMMARY:Club\; lectura\\, Nada\r\n" in texto
    assert f"UID:actividad-{club['id']}@" in texto and "STATUS:CONFIRMED" in texto
    assert all(len(linea.encode()) <= 75 for linea in texto.split("\r\n"))
