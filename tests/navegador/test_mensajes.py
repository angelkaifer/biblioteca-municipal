"""Avisos al socio en la web: pantalla Mensajes del personal, código por email y avisos en Mi cuenta."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from apoyo import CLAVE
from pasos import capturar, entrar, entrar_socio, pestana


def test_el_personal_activa_los_avisos_y_edita_un_texto(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.get_by_role("link", name="Mensajes").click()
    expect(pagina.get_by_text("Los avisos están en pausa.")).to_be_visible()
    pagina.get_by_role("button", name="Activar avisos").click()
    expect(pagina.get_by_text("Los avisos están activos.")).to_be_visible()
    expect(pagina.get_by_text("Se envían por email.")).to_be_visible()
    capturar(pagina, "40-mensajes-registro")

    pagina.get_by_role("tab", name="Textos").click()
    pagina.get_by_role("row", name=re.compile("Cargo al devolver")).get_by_role("button", name="Editar…").click()
    pagina.get_by_label("Asunto").fill("Tienes un cargo de {importe}")
    pagina.get_by_role("button", name="Vista previa").click()
    expect(pagina.get_by_text("Tienes un cargo de 0,60 €")).to_be_visible()
    capturar(pagina, "41-mensajes-texto")
    pagina.get_by_label("Asunto").fill("Cargo de {inventado}")
    pagina.get_by_role("button", name="Guardar").click()
    expect(pagina.get_by_text(re.compile("inventado"))).to_be_visible()  # El error sale en el diálogo.
    pagina.get_by_label("Asunto").fill("Tienes un cargo de {importe}")
    pagina.get_by_role("button", name="Guardar").click()
    expect(pagina.get_by_text("Texto propio")).to_be_visible()

    pagina.get_by_role("tab", name="Ajustes").click()
    pagina.get_by_label("Pie de los emails (dirección, horario…)").fill("Biblioteca del barrio · C/ Mayor 1")
    pagina.get_by_role("button", name="Guardar").click()
    expect(pagina.get_by_text("Ajustes guardados")).to_be_visible()
    pagina.get_by_role("button", name="Enviar un correo de prueba…").click()
    pagina.get_by_role("button", name="Enviar", exact=True).click()
    expect(pagina.get_by_text(re.compile("Correo enviado a"))).to_be_visible()
    capturar(pagina, "42-mensajes-ajustes")


def test_codigo_por_email_y_avisos_en_mi_cuenta(pagina: Page, movil: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.goto(f"{servidor}/app/#/socios")
    pagina.get_by_label("Ir a un socio").fill("00000023T")
    pagina.get_by_role("button", name="Buscar").click()
    pagina.get_by_role("button", name="Código de acceso…").click()
    pagina.get_by_label(re.compile("Enviarlo también por email")).check()
    pagina.get_by_role("button", name="Crear código").click()
    expect(pagina.get_by_text(re.compile("Enviado también a"))).to_be_visible()
    capturar(pagina, "43-codigo-por-email")
    pagina.get_by_role("button", name="Hecho").click()
    expect(pagina.get_by_role("heading", name="Últimos mensajes")).to_be_visible()
    expect(pagina.get_by_text("Código de acceso", exact=True)).to_be_visible()

    entrar_socio(movil, servidor, "ana@ejemplo.es", CLAVE)
    pestana(movil, "Cuenta")
    expect(movil.get_by_role("heading", name="Avisos")).to_be_visible()
    expect(movil.get_by_text("Aún no recibes avisos en ningún dispositivo.")).to_be_visible()
    expect(movil.get_by_role("button", name="Activar avisos en este dispositivo")).to_be_visible()
    casilla = movil.get_by_label(re.compile("Recordarme también"))
    expect(casilla).to_be_checked()
    casilla.uncheck()
    expect(movil.get_by_text("Ya no te enviaremos recordatorios")).to_be_visible()
    capturar(movil, "44-portal-avisos")
    movil.reload()
    expect(movil.get_by_label(re.compile("Recordarme también"))).not_to_be_checked()
