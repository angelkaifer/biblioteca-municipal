"""Catálogo: consulta pública (quiosco, web) y gestión del personal."""

import pytest

from apoyo import problema
from biblioteca.api.cache import CacheTemporal

URL = "/api/v1"
LIBRO = {
    "tipo": "libro",
    "titulo": "La Regenta",
    "anio": 1885,
    "isbn": "978-84-206-3301-5",
    "paginas": 900,
    "contribuciones": [{"nombre": "Leopoldo Alas Clarín"}],
    "materias": ["Novela"],
}


# --- consulta pública: sin cuenta ---
def test_catalogo_publico_paginado(api):
    cuerpo = api.cliente.get(f"{URL}/obras", params={"limite": 2}).json()
    assert cuerpo["total"] == 3 and cuerpo["limite"] == 2 and len(cuerpo["elementos"]) == 2
    assert [o["titulo"] for o in api.cliente.get(f"{URL}/obras", params={"desde": 2}).json()["elementos"]] == ["Alien"]


def test_buscar_por_autor_sin_distinguir_mayusculas(api):
    cuerpo = api.cliente.get(f"{URL}/obras", params={"autor": "CERVANTES"}).json()
    assert [o["titulo"] for o in cuerpo["elementos"]] == ["Don Quijote de la Mancha"] and cuerpo["total"] == 1


def test_un_solo_criterio_de_busqueda(api):
    respuesta = api.cliente.get(f"{URL}/obras", params={"titulo": "a", "autor": "b"})
    assert "un solo criterio" in problema(respuesta, 422, "DATO_INVALIDO")["detail"]
    respuesta = api.cliente.get(f"{URL}/obras", params={"q": "a", "materia": "b"})
    assert "un solo criterio" in problema(respuesta, 422, "DATO_INVALIDO")["detail"]


def test_busqueda_en_todo_con_filtros_de_tipo_disponibilidad_y_orden(api):
    def titulos(**params):
        return [o["titulo"] for o in api.cliente.get(f"{URL}/obras", params=params).json()["elementos"]]

    assert titulos(q="cervantes") == ["Don Quijote de la Mancha"]  # Autor, sin decir el campo.
    assert titulos(tipo="audiovisual") == ["Alien"]
    # La revista no tiene copias; el Quijote tiene dos libres y Alien una.
    assert titulos(disponibles=True) == ["Don Quijote de la Mancha", "Alien"]
    assert titulos(orden="recientes", limite=2) == ["Alien", "Muy Interesante"]
    api.cliente.post(f"{URL}/prestamos", json={"socio_id": api.id_luis, "codigo_barras": "AL-0001"}, headers=api.marta)
    assert titulos(disponibles=True, tipo="audiovisual") == []  # Su única copia, prestada.
    problema(api.cliente.get(f"{URL}/obras", params={"tipo": "comic"}), 422, "DATO_INVALIDO")


def test_limite_maximo_de_pagina(api):
    problema(api.cliente.get(f"{URL}/obras", params={"limite": 101}), 422, "DATO_INVALIDO")


def test_ficha_de_obra_con_disponibilidad(api):
    api.cliente.post(f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}, headers=api.marta)
    obra = api.cliente.get(f"{URL}/obras/{api.id_quijote}").json()
    assert obra["tipo"] == "libro" and obra["isbn"] == "9788437604947"
    assert obra["plazo_prestamo_dias"] == 21 and obra["multa_diaria"] == "0.50"  # Dinero como texto exacto.
    assert obra["disponibilidad"] == {"disponibles": 1, "total": 2}


def test_quiosco_ve_donde_esta_cada_copia_sin_datos_personales(api):
    api.cliente.post(f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}, headers=api.marta)
    copias = api.cliente.get(f"{URL}/obras/{api.id_quijote}/ejemplares").json()
    narrativa = {"codigo": "N", "nombre": "Narrativa", "planta": "Baja", "lugar": None}
    assert copias == [
        {
            "codigo_barras": "QJ-0001",
            "obra_id": api.id_quijote,
            "ubicacion": "N CER qui",
            "seccion": narrativa,
            "signatura": "CER qui",
            "solo_sala": False,
            "situacion": "PRESTADO",
            "situacion_texto": "prestado",
        },
        {
            "codigo_barras": "QJ-0002",
            "obra_id": api.id_quijote,
            "ubicacion": "N CER qui",
            "seccion": narrativa,
            "signatura": "CER qui",
            "solo_sala": False,
            "situacion": "DISPONIBLE",
            "situacion_texto": "disponible",
        },
    ]


def test_el_personal_ve_la_ficha_completa_de_las_copias(api):
    copias = api.cliente.get(f"{URL}/obras/{api.id_quijote}/ejemplares", headers=api.marta).json()
    assert copias[0]["estado_fisico"] == "BUENO" and copias[0]["valor_reposicion"] == "20.00"


def test_el_publico_no_ve_copias_de_baja(api):
    api.cliente.post(f"{URL}/ejemplares/QJ-0002/baja", headers=api.marta)
    assert [c["codigo_barras"] for c in api.cliente.get(f"{URL}/obras/{api.id_quijote}/ejemplares").json()] == [
        "QJ-0001"
    ]
    assert api.cliente.get(f"{URL}/obras/{api.id_quijote}").json()["disponibilidad"] == {"disponibles": 1, "total": 1}


def test_obra_que_no_existe(api):
    cuerpo = problema(api.cliente.get(f"{URL}/obras/99"), 404, "NO_ENCONTRADO")
    assert cuerpo["detail"] == "No existe la obra con id 99" and cuerpo["instance"] == "/api/v1/obras/99"


def test_limite_de_peticiones_para_el_publico(api):
    from biblioteca.api.limitador import LimitadorPeticiones

    api.app.state.limitador = LimitadorPeticiones(2, reloj=lambda: 30.0)
    for _ in range(2):
        assert api.cliente.get(f"{URL}/obras").status_code == 200
    respuesta = api.cliente.get(f"{URL}/obras")
    problema(respuesta, 429, "DEMASIADAS_PETICIONES")
    assert respuesta.headers["retry-after"] == "30"
    assert api.cliente.get(f"{URL}/obras", headers=api.ana).status_code == 200  # Con sesión no hay límite.


def test_el_limite_se_reinicia_cada_minuto():
    from biblioteca.api.limitador import LimitadorPeticiones

    ahora = [0.0]
    limitador = LimitadorPeticiones(1, reloj=lambda: ahora[0])
    assert limitador.permitir("1.2.3.4")[0] and not limitador.permitir("1.2.3.4")[0]
    assert limitador.permitir("5.6.7.8")[0]  # Cada IP cuenta aparte.
    ahora[0] = 61.0
    assert limitador.permitir("1.2.3.4")[0]


# --- gestión del personal ---
def test_catalogar_un_libro(api):
    respuesta = api.cliente.post(f"{URL}/obras", json=LIBRO, headers=api.marta)
    assert respuesta.status_code == 201
    obra = respuesta.json()
    assert obra["id"] == 4 and obra["isbn"] == "9788420633015" and obra["disponibilidad"]["total"] == 0
    assert obra["contribuciones"] == [{"nombre": "Leopoldo Alas Clarín", "rol": "AUTOR"}]


def test_catalogar_pide_cuenta_de_personal(api):
    problema(api.cliente.post(f"{URL}/obras", json=LIBRO), 401, "NO_AUTENTICADO")
    problema(api.cliente.post(f"{URL}/obras", json=LIBRO, headers=api.ana), 403, "PROHIBIDO")


def test_isbn_repetido_e_isbn_mal_escrito(api):
    repetido = LIBRO | {"isbn": "978-84-376-0494-7"}
    problema(api.cliente.post(f"{URL}/obras", json=repetido, headers=api.marta), 409, "DUPLICADO")
    malo = LIBRO | {"isbn": "978-84-206-3301-0"}
    assert (
        "control"
        in problema(api.cliente.post(f"{URL}/obras", json=malo, headers=api.marta), 422, "DATO_INVALIDO")["detail"]
    )


def test_el_tipo_decide_los_campos_obligatorios(api):
    sin_isbn = {k: v for k, v in LIBRO.items() if k != "isbn"}
    cuerpo = problema(api.cliente.post(f"{URL}/obras", json=sin_isbn, headers=api.marta), 422, "DATO_INVALIDO")
    assert cuerpo["errores"][0]["campo"] == "libro.isbn"
    problema(api.cliente.post(f"{URL}/obras", json=LIBRO | {"tipo": "comic"}, headers=api.marta), 422, "DATO_INVALIDO")


def test_campos_desconocidos_se_rechazan(api):
    problema(api.cliente.post(f"{URL}/obras", json=LIBRO | {"titlo": "x"}, headers=api.marta), 422, "DATO_INVALIDO")


def test_corregir_obra(api):
    respuesta = api.cliente.patch(
        f"{URL}/obras/{api.id_quijote}", json={"subtitulo": "Primera parte"}, headers=api.marta
    )
    assert respuesta.json()["subtitulo"] == "Primera parte"
    problema(
        api.cliente.patch(f"{URL}/obras/{api.id_quijote}", json={"duracion_min": 90}, headers=api.marta),
        422,
        "DATO_INVALIDO",
    )  # Un libro no tiene duración.


def test_alta_de_copia_y_cambio_de_seccion(api):
    nueva = {"codigo_barras": "qj-0003", "obra_id": api.id_quijote, "seccion": "r", "signatura": "CER qui"}
    copia = api.cliente.post(f"{URL}/ejemplares", json=nueva, headers=api.marta).json()
    assert copia["codigo_barras"] == "QJ-0003" and copia["situacion"] == "DISPONIBLE"
    assert copia["ubicacion"] == "R CER qui" and copia["seccion"]["nombre"] == "Revistas"
    problema(api.cliente.post(f"{URL}/ejemplares", json=nueva, headers=api.marta), 409, "DUPLICADO")
    cambiada = api.cliente.patch(f"{URL}/ejemplares/QJ-0003", json={"seccion": "N"}, headers=api.marta)
    assert cambiada.json()["ubicacion"] == "N CER qui"
    problema(
        api.cliente.patch(f"{URL}/ejemplares/QJ-0003", json={"seccion": "X"}, headers=api.marta), 404, "NO_ENCONTRADO"
    )
    problema(
        api.cliente.patch(f"{URL}/ejemplares/QJ-0003", json={"signatura": ""}, headers=api.marta), 422, "DATO_INVALIDO"
    )


def test_copia_de_obra_o_seccion_inexistente(api):
    nueva = {"codigo_barras": "X-1", "obra_id": 99, "seccion": "N", "signatura": "A"}
    problema(api.cliente.post(f"{URL}/ejemplares", json=nueva, headers=api.marta), 404, "NO_ENCONTRADO")
    nueva = {"codigo_barras": "X-1", "obra_id": api.id_quijote, "seccion": "X", "signatura": "A"}
    assert (
        "No existe la sección X"
        in problema(api.cliente.post(f"{URL}/ejemplares", json=nueva, headers=api.marta), 404, "NO_ENCONTRADO")[
            "detail"
        ]
    )


# --- secciones ---
def test_el_publico_ve_las_secciones_activas_sin_numero_de_copias(api):
    secciones = api.cliente.get(f"{URL}/secciones").json()
    assert [(s["codigo"], s["nombre"], s["copias"]) for s in secciones] == [
        ("N", "Narrativa", None),
        ("R", "Revistas", None),
        ("DVD", "Cine", None),
    ]
    problema(api.cliente.get(f"{URL}/secciones", params={"todas": True}), 401, "NO_AUTENTICADO")
    problema(api.cliente.get(f"{URL}/secciones", params={"todas": True}, headers=api.ana), 403, "PROHIBIDO")


def test_el_personal_crea_cambia_retira_y_reactiva_secciones(api):
    nueva = {"codigo": "i", "nombre": "Infantil", "planta": "Baja", "lugar": "Sala infantil", "orden": 1}
    creada = api.cliente.post(f"{URL}/secciones", json=nueva, headers=api.marta)
    assert creada.status_code == 201
    assert creada.json() == {
        "codigo": "I",
        "nombre": "Infantil",
        "planta": "Baja",
        "lugar": "Sala infantil",
        "orden": 1,
        "activa": True,
        "copias": 0,
    }
    problema(api.cliente.post(f"{URL}/secciones", json=nueva, headers=api.marta), 409, "DUPLICADO")
    problema(
        api.cliente.post(f"{URL}/secciones", json=nueva | {"codigo": "Ñ"}, headers=api.marta), 422, "DATO_INVALIDO"
    )
    problema(api.cliente.post(f"{URL}/secciones", json=nueva | {"codigo": "J"}, headers=api.ana), 403, "PROHIBIDO")

    mudada = api.cliente.patch(f"{URL}/secciones/n", json={"planta": "1", "lugar": None}, headers=api.marta).json()
    assert (mudada["planta"], mudada["lugar"], mudada["copias"]) == ("1", None, 2)  # Las dos copias del Quijote.
    copia = api.cliente.get(f"{URL}/ejemplares/QJ-0001", headers=api.marta).json()
    assert copia["seccion"]["planta"] == "1"  # La mudanza llega a todas sus copias.

    problema(api.cliente.post(f"{URL}/secciones/N/retirar", headers=api.marta), 409, "REGLA_INCUMPLIDA")
    retirada = api.cliente.post(f"{URL}/secciones/I/retirar", headers=api.marta).json()
    assert retirada["activa"] is False
    assert "I" not in [s["codigo"] for s in api.cliente.get(f"{URL}/secciones").json()]
    todas = api.cliente.get(f"{URL}/secciones", params={"todas": True}, headers=api.marta).json()
    assert [(s["codigo"], s["activa"], s["copias"]) for s in todas] == [
        ("N", True, 2),
        ("I", False, 0),
        ("R", True, 0),
        ("DVD", True, 1),
    ]
    nueva_copia = {"codigo_barras": "X-1", "obra_id": api.id_quijote, "seccion": "I", "signatura": "A"}
    problema(api.cliente.post(f"{URL}/ejemplares", json=nueva_copia, headers=api.marta), 409, "REGLA_INCUMPLIDA")
    assert api.cliente.post(f"{URL}/secciones/I/reactivar", headers=api.marta).json()["activa"] is True
    problema(api.cliente.patch(f"{URL}/secciones/X", json={"nombre": "Otra"}, headers=api.marta), 404, "NO_ENCONTRADO")


def test_dinero_con_mas_de_dos_decimales(api):
    nueva = {
        "codigo_barras": "X-1",
        "obra_id": api.id_quijote,
        "seccion": "N",
        "signatura": "A",
        "valor_reposicion": "1.234",
    }
    problema(api.cliente.post(f"{URL}/ejemplares", json=nueva, headers=api.marta), 422, "DATO_INVALIDO")


# --- copia local del quiosco ---
def test_catalogo_completo_para_el_quiosco_sin_prestamos_ni_personas(api):
    api.cliente.post(f"{URL}/prestamos", json={"socio_id": api.id_ana, "codigo_barras": "QJ-0001"}, headers=api.marta)
    respuesta = api.cliente.get(f"{URL}/catalogo")
    assert respuesta.status_code == 200 and respuesta.headers["etag"].startswith('"')
    cuerpo = respuesta.json()
    assert cuerpo["secciones"] == [
        {"codigo": "DVD", "nombre": "Cine", "planta": "1", "lugar": None},
        {"codigo": "N", "nombre": "Narrativa", "planta": "Baja", "lugar": None},
    ]
    quijote, revista, alien = cuerpo["obras"]
    # Dos copias en el mismo tejuelo = un solo sitio; la revista no tiene copias.
    assert quijote["sitios"] == [{"seccion": "N", "ubicacion": "N CER qui", "solo_sala": False}]
    assert quijote["contribuciones"] == [{"nombre": "Miguel de Cervantes", "rol": "AUTOR"}]
    assert revista["sitios"] == [] and alien["tipo"] == "audiovisual"
    texto = respuesta.text
    assert "Ana" not in texto and "PRESTADO" not in texto and "disponib" not in texto


def test_catalogo_completo_con_etag_y_304(api):
    api.app.state.cache_catalogo = CacheTemporal(0)  # Se recalcula en cada petición.
    etag = api.cliente.get(f"{URL}/catalogo").headers["etag"]
    sin_cambios = api.cliente.get(f"{URL}/catalogo", headers={"If-None-Match": etag})
    assert sin_cambios.status_code == 304 and sin_cambios.content == b"" and sin_cambios.headers["etag"] == etag
    api.cliente.post(f"{URL}/ejemplares/AL-0001/baja", headers=api.marta)  # Cambia: sin el sitio de Alien.
    nueva = api.cliente.get(f"{URL}/catalogo", headers={"If-None-Match": etag})
    assert nueva.status_code == 200 and nueva.headers["etag"] != etag and nueva.json()["obras"][2]["sitios"] == []


def test_cache_temporal_calcula_como_mucho_una_vez_por_periodo():
    reloj = [100.0]
    calculos = []
    cache = CacheTemporal(300, reloj=lambda: reloj[0])

    def calcular():
        calculos.append(reloj[0])
        return "{}"

    assert cache.obtener(calcular) == cache.obtener(calcular)
    reloj[0] = 399.9
    cache.obtener(calcular)
    reloj[0] = 400.0  # 300 s después del primero: se recalcula.
    cache.obtener(calcular)
    assert calculos == [100.0, 400.0]
    with pytest.raises(ValueError, match="negativos"):
        CacheTemporal(-1)
