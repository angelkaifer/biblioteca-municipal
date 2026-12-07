"""Gestión del personal en la interfaz: alta con contraseña provisional y cambio obligatorio al entrar.

Usa su propio servidor (el escenario se carga de nuevo para este módulo).
"""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from pasos import capturar, entrar


def test_alta_de_una_bibliotecaria_que_cambia_su_contrasena_al_entrar(pagina: Page, servidor: str):
    entrar(pagina, servidor)  # Marta Gil, administradora.
    menu = pagina.get_by_role("navigation", name="Secciones")
    expect(menu.get_by_text("Marta Gil")).to_be_visible()
    menu.get_by_role("link", name="Personal").click()
    expect(pagina.get_by_role("heading", name="Personal")).to_be_visible()
    expect(pagina.get_by_text("Marta Gil (tú)")).to_be_visible()

    pagina.get_by_role("button", name="+ Dar de alta").click()
    dialogo = pagina.get_by_role("dialog")
    dialogo.get_by_label("Nombre").fill("Eva Sanz")
    dialogo.get_by_label("Email de acceso").fill("eva@biblioteca.es")
    dialogo.get_by_role("button", name="Dar de alta").click()
    expect(pagina.get_by_role("heading", name="Entrégale estos datos a Eva Sanz")).to_be_visible()
    provisional = pagina.locator("dd.codigo-acceso").inner_text()
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", provisional)
    pagina.get_by_role("button", name="Hecho").click()
    expect(pagina.get_by_text("Contraseña provisional")).to_be_visible()
    capturar(pagina, "60-personal-gestion")

    pagina.get_by_role("button", name="Salir").click()
    pagina.get_by_label("Email").fill("eva@biblioteca.es")
    pagina.get_by_label("Contraseña").fill(provisional)
    pagina.get_by_role("button", name="Entrar").click()
    cambio = pagina.get_by_role("dialog")
    expect(cambio.get_by_role("heading", name="Pon tu propia contraseña")).to_be_visible()
    cambio.get_by_label("Contraseña provisional").fill(provisional)
    cambio.get_by_label("Contraseña nueva (mínimo 10 caracteres)").fill("la de eva 2026")
    cambio.get_by_label("Repite la nueva").fill("la de eva 2026")
    capturar(pagina, "61-personal-contrasena-provisional")
    cambio.get_by_role("button", name="Cambiar").click()

    expect(pagina.get_by_role("heading", name="Mostrador")).to_be_visible()
    expect(menu.get_by_text("Eva Sanz")).to_be_visible()
    expect(menu.get_by_role("link", name="Personal")).to_be_hidden()  # Es bibliotecaria, no administradora.


def test_registro_de_cambios_para_administradores(pagina: Page, servidor: str):
    entrar(pagina, servidor)  # Su entrada queda apuntada.
    pagina.get_by_role("navigation", name="Secciones").get_by_role("link", name="Registro").click()
    expect(pagina.get_by_role("heading", name="Registro de cambios")).to_be_visible()
    pagina.get_by_label("Operación contiene").fill("auth/token")
    pagina.get_by_label("Persona").select_option(label="Marta Gil")
    pagina.get_by_role("button", name="Buscar").click()
    fila = pagina.locator("tbody tr").first
    expect(fila).to_contain_text("Marta Gil")
    expect(fila).to_contain_text("/auth/token")
    expect(fila).to_contain_text("Hecho (200)")
    capturar(pagina, "62-personal-registro")
