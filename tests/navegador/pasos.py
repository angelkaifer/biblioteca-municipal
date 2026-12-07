"""Pasos comunes de las pruebas de navegador: capturas y entrar como personal.

Con la variable BIBLIOTECA_CAPTURAS=carpeta se guardan capturas de cada pantalla.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from playwright.sync_api import Page, expect

from apoyo import CLAVE
from escenario import EMAIL_PERSONAL

CARPETA_CAPTURAS = os.environ.get("BIBLIOTECA_CAPTURAS")


def capturar(pagina: Page, nombre: str) -> None:
    """Guarda una captura de la página completa si se pidió con BIBLIOTECA_CAPTURAS."""
    if CARPETA_CAPTURAS:
        Path(CARPETA_CAPTURAS).mkdir(parents=True, exist_ok=True)
        pagina.screenshot(path=str(Path(CARPETA_CAPTURAS) / f"{nombre}.png"), full_page=True)


def entrar(pagina: Page, servidor: str) -> None:
    """Entra en la vista del personal y espera al mostrador."""
    pagina.goto(f"{servidor}/")
    expect(pagina).to_have_url(re.compile(r"/app/"))
    pagina.get_by_label("Email").fill(EMAIL_PERSONAL)
    pagina.get_by_label("Contraseña").fill(CLAVE)
    capturar(pagina, "01-entrar")
    pagina.get_by_role("button", name="Entrar").click()
    expect(pagina.get_by_role("heading", name="Mostrador")).to_be_visible()


def pestana(pagina: Page, nombre: str) -> None:
    """Abre una pestaña del portal del socio."""
    pagina.get_by_role("navigation", name="Secciones").get_by_role("link", name=nombre).click()


def entrar_socio(pagina: Page, servidor: str, email: str, clave: str) -> None:
    """Entra en el portal del socio con email y contraseña."""
    pagina.goto(f"{servidor}/mi/")
    pagina.get_by_label("Email", exact=True).fill(email)
    pagina.get_by_label("Contraseña", exact=True).fill(clave)
    pagina.get_by_role("button", name="Entrar").click()
