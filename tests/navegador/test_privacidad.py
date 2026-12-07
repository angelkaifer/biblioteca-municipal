"""Protección de datos en la interfaz: pantalla Privacidad, alta de un menor con tutor, anonimizar y
«Descargar mis datos» en el portal.

Usa su propio servidor (el escenario se carga de nuevo para este módulo).
"""

from __future__ import annotations

import json

from playwright.sync_api import Page, expect

from apoyo import CLAVE
from pasos import capturar, entrar, entrar_socio, pestana


def test_pantalla_privacidad_con_plazos_y_texto(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.get_by_role("link", name="Privacidad").click()
    expect(pagina.get_by_role("heading", name="Protección de datos")).to_be_visible()
    # Leo (12 años) entró con tutor: no sale entre los menores sin tutor.
    expect(pagina.get_by_role("heading", name="Menores de 14 sin tutor")).to_be_visible()
    pagina.get_by_label("Meses de historial de préstamos ligado al socio (vacío = sin límite)").fill("48")
    pagina.get_by_label("Contacto del delegado de protección de datos").fill("dpd@ayuntamiento.es")
    pagina.get_by_role("button", name="Guardar").click()
    expect(pagina.get_by_text("Guardado")).to_be_visible()
    expect(pagina.get_by_text("Delegado de protección de datos: dpd@ayuntamiento.es")).to_be_visible()
    expect(pagina.get_by_label("Meses de historial de préstamos ligado al socio (vacío = sin límite)")).to_have_value(
        "48"
    )
    capturar(pagina, "56-personal-privacidad")


def test_alta_de_un_menor_con_tutor_y_anonimizar(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.goto(f"{servidor}/app/#/socios/nuevo")
    alta = pagina.locator("#contenido form")
    alta.get_by_label("Nombre", exact=True).fill("Lucía")
    alta.get_by_label("Apellidos", exact=True).fill("Romero Gil")
    alta.get_by_label("DNI o NIE").first.fill("30000000L")
    alta.get_by_label("Fecha de nacimiento").fill("2016-03-01")
    expect(alta.get_by_text("Madre, padre o tutor legal (obligatorio: menor de 14)")).to_be_visible()
    alta.get_by_label("Email", exact=True).fill("lucia@ejemplo.es")
    alta.get_by_label("Nombre y apellidos").fill("Marta Gil Romero")
    alta.get_by_label("DNI o NIE").nth(1).fill("20000000M")
    alta.get_by_label("Relación").fill("Madre")
    alta.get_by_label("Email (recibe los avisos)").fill("madre@ejemplo.es")
    capturar(pagina, "57-personal-alta-menor-con-tutor")
    pagina.get_by_role("button", name="Inscribir").click()
    expect(pagina.get_by_role("heading", name="Lucía Romero Gil")).to_be_visible()
    expect(pagina.get_by_text("Marta Gil Romero (Madre, 20000000M)")).to_be_visible()
    expect(pagina.get_by_text("avisos a madre@ejemplo.es")).to_be_visible()

    carnet = pagina.locator("dl.datos dd.mono").first.inner_text()
    pagina.get_by_role("button", name="Anonimizar…").click()
    pagina.get_by_label(f"Escribe {carnet} para confirmar").fill(carnet)
    pagina.get_by_role("button", name="Confirmar").click()
    expect(pagina.get_by_text("Socio anonimizado")).to_be_visible()
    expect(pagina.get_by_role("heading", name="Socio anónimo nº")).to_be_visible()
    expect(pagina.get_by_text("Ya no se guardan sus datos personales")).to_be_visible()
    expect(pagina.get_by_role("button", name="Anonimizar…")).to_have_count(0)
    capturar(pagina, "58-personal-socio-anonimizado")


def test_el_socio_descarga_sus_datos_desde_el_movil(movil: Page, servidor: str):
    entrar_socio(movil, servidor, "ana@ejemplo.es", CLAVE)
    pestana(movil, "Cuenta")
    expect(movil.get_by_role("heading", name="Mis datos")).to_be_visible()
    movil.get_by_text("Cómo tratamos tus datos").click()
    expect(movil.get_by_text("Agencia Española de Protección de Datos", exact=False)).to_be_visible()
    capturar(movil, "59-portal-mis-datos")
    with movil.expect_download() as descarga:
        movil.get_by_role("button", name="Descargar mis datos").click()
    fichero = descarga.value
    assert fichero.suggested_filename.startswith("datos-socio-") and fichero.suggested_filename.endswith(".json")
    datos = json.loads(open(fichero.path(), encoding="utf-8").read())
    assert datos["socio"]["nombre"] == "Ana" and datos["prestamos"]
