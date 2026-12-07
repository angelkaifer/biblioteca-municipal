"""Interfaz web servida por la API y consultas que la interfaz necesita."""

from datetime import timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from apoyo import HOY, problema
from biblioteca.api.web import CSP_WEB, montar_web

URL = "/api/v1"


# ---------------------------------------------------------------- ficheros y cabeceras


def test_la_raiz_abre_la_vista_del_personal(api):
    respuesta = api.cliente.get("/", follow_redirects=False)
    assert respuesta.status_code == 307 and respuesta.headers["location"] == "/app/"


def test_sin_carpeta_web_la_raiz_lleva_a_la_documentacion(tmp_path):
    app = FastAPI()
    montar_web(app, tmp_path / "no-existe")
    respuesta = TestClient(app).get("/", follow_redirects=False)
    assert respuesta.headers["location"] == "/docs"
    assert TestClient(app).get("/app/").status_code == 404


def test_las_pantallas_se_sirven_con_cabeceras_de_seguridad(api):
    for ruta, contiene in (
        ("/app/", "pantalla-entrar"),
        ("/mi/", "formulario-activar"),
        ("/quiosco/", "quiosco.js"),
        ("/comun/api.js", "ErrorApi"),
    ):
        respuesta = api.cliente.get(ruta)
        assert respuesta.status_code == 200 and contiene in respuesta.text, ruta
        assert respuesta.headers["content-security-policy"] == CSP_WEB
        assert respuesta.headers["x-content-type-options"] == "nosniff"
        assert respuesta.headers["x-frame-options"] == "DENY"
        assert respuesta.headers["cache-control"] == "no-cache"
    assert "javascript" in api.cliente.get("/app/app.js").headers["content-type"]


def test_el_portal_se_puede_instalar_y_recibir_avisos(api):
    manifiesto = api.cliente.get("/mi/manifest.json")
    assert manifiesto.headers["content-type"].startswith("application/json")
    assert manifiesto.json()["display"] == "standalone" and manifiesto.json()["scope"] == "/mi/"
    sw = api.cliente.get("/mi/sw.js")
    assert "javascript" in sw.headers["content-type"] and "notificationclick" in sw.text
    assert api.cliente.get("/mi/icono-192.png").headers["content-type"] == "image/png"


def test_la_politica_no_permite_scripts_ajenos_ni_en_linea(api):
    assert "script-src 'self';" in CSP_WEB and "unsafe-inline" not in CSP_WEB and "frame-ancestors 'none'" in CSP_WEB


def test_la_api_lleva_cabeceras_comunes_pero_no_la_csp_de_la_interfaz(api):
    respuesta = api.cliente.get(f"{URL}/salud")
    assert respuesta.headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" not in respuesta.headers  # /docs carga Swagger desde una CDN.


def test_no_se_sirven_ficheros_fuera_de_web(api):
    assert api.cliente.get("/app/../../biblioteca/api/ajustes.py").status_code == 404
    assert api.cliente.get("/comun/%2e%2e/%2e%2e/.env").status_code == 404


# ---------------------------------------------------------------- datos públicos


def test_datos_de_la_biblioteca_con_la_fecha_de_madrid(api):
    respuesta = api.cliente.get(f"{URL}/biblioteca")
    assert respuesta.json() == {"nombre": "Biblioteca del barrio", "municipio": "Madrid", "hoy": HOY.isoformat()}


def test_materias_publicas_con_cuantas_obras_tiene_cada_una(api):
    # El Quijote: Novela y Clásicos. Se añade otra novela: Novela pasa a 2.
    api.cliente.post(
        f"{URL}/obras",
        headers=api.marta,
        json={
            "tipo": "libro",
            "titulo": "La Regenta",
            "anio": 1884,
            "isbn": "978-84-206-3301-5",
            "paginas": 800,
            "materias": ["Novela"],
        },
    )
    respuesta = api.cliente.get(f"{URL}/materias")
    assert respuesta.status_code == 200
    assert respuesta.json() == [{"materia": "Clásicos", "obras": 1}, {"materia": "Novela", "obras": 2}]


# ---------------------------------------------------------------- consultas del personal


def test_buscar_socio_por_documento(api):
    documento = api.cliente.get(f"{URL}/socios/{api.id_eva}", headers=api.marta).json()["documento"]
    encontrado = api.cliente.get(f"{URL}/socios", params={"documento": documento.lower()}, headers=api.marta).json()
    assert encontrado["total"] == 1 and encontrado["elementos"][0]["id"] == api.id_eva
    nadie = api.cliente.get(f"{URL}/socios", params={"documento": "00000000T"}, headers=api.marta).json()
    assert nadie["total"] == 0 and nadie["elementos"] == []
    problema(
        api.cliente.get(f"{URL}/socios", params={"documento": "12345678A"}, headers=api.marta), 422, "DATO_INVALIDO"
    )
    problema(api.cliente.get(f"{URL}/socios", params={"documento": documento}, headers=api.ana), 403, "PROHIBIDO")


def test_la_ficha_de_una_copia_dice_quien_la_tiene_y_cuando_vence(api):
    api.cliente.post(f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}, headers=api.marta)
    ficha = api.cliente.get(f"{URL}/ejemplares/QJ-0001", headers=api.marta).json()
    assert ficha["titulo"] == "Don Quijote de la Mancha" and ficha["situacion"] == "PRESTADO" and ficha["aviso"] is None
    prestamo = ficha["prestamo"]
    assert prestamo["socio_nombre"] == "Ana García López" and prestamo["fecha_limite"] == "2026-03-31"  # 10/03 + 21
    assert prestamo["dias_retraso"] == 0
    libre = api.cliente.get(f"{URL}/ejemplares/QJ-0002", headers=api.marta).json()
    assert libre["prestamo"] is None and libre["aviso"] is None


def test_avisos_pendientes_para_el_personal(api):
    problema(api.cliente.get(f"{URL}/avisos"), 401, "NO_AUTENTICADO")
    problema(api.cliente.get(f"{URL}/avisos", headers=api.ana), 403, "PROHIBIDO")
    assert api.cliente.get(f"{URL}/avisos", headers=api.marta).json() == []

    # Luis espera El Quijote; cuando vuelve una copia está suspendido: se le aparta con aviso.
    for socio, codigo in ((api.id_ana, "QJ-0001"), (api.id_eva, "QJ-0002")):
        api.cliente.post(f"{URL}/prestamos", json={"socio_id": socio, "codigo_barras": codigo}, headers=api.marta)
    api.cliente.post(f"{URL}/reservas", json={"obra_id": api.id_quijote}, headers=api.luis)
    hasta = (HOY + timedelta(days=1)).isoformat()
    api.cliente.post(f"{URL}/socios/{api.id_luis}/suspension", json={"hasta": hasta}, headers=api.marta)
    api.cliente.post(f"{URL}/prestamos/QJ-0001/devolver", headers=api.marta)

    avisos = api.cliente.get(f"{URL}/avisos", headers=api.marta).json()
    assert [(a["codigo_barras"], a["socio_nombre"], a["fecha_limite"]) for a in avisos] == [
        ("QJ-0001", "Luis Martín Ruiz", "2026-03-12")
    ]  # 3 días para aceptar, contando el 10.
    assert avisos[0]["estado"] == "POR_DECIDIR" and "suspendido" in avisos[0]["impedimento"]
    ficha = api.cliente.get(f"{URL}/ejemplares/QJ-0001", headers=api.marta).json()
    assert ficha["situacion"] == "APARTADO" and ficha["aviso"]["socio_id"] == api.id_luis and ficha["prestamo"] is None


def test_vocabularios_del_catalogo_salen_del_dominio(api):
    datos = api.cliente.get(f"{URL}/vocabularios").json()
    assert datos["idiomas"][0] == {"codigo": "es", "nombre": "Español"}
    assert {"codigo": "ca", "nombre": "Catalán"} in datos["idiomas"]
    assert {"codigo": "TRADUCTOR", "nombre": "traductor"} in datos["roles_autoria"]
    assert [f["codigo"] for f in datos["formatos"]] == ["DVD", "BLURAY"]


def test_catalogar_con_un_idioma_no_admitido_da_422(api):
    obra = {"tipo": "libro", "titulo": "La Regenta", "anio": 1884, "isbn": "978-84-206-3301-5", "paginas": 800}
    problema(api.cliente.post(f"{URL}/obras", json=obra | {"idioma": "xx"}, headers=api.marta), 422, "DATO_INVALIDO")
    creada = api.cliente.post(f"{URL}/obras", json=obra | {"idioma": "CA"}, headers=api.marta)
    assert creada.status_code == 201 and creada.json()["idioma"] == "ca"
