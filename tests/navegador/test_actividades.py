"""Actividades: el personal programa y pasa lista; el socio se apunta, espera plaza y valora; el quiosco las anuncia.

Usa su propio servidor. "Hoy" en el servidor es el martes 10/03/2026 a las 13:00 en Madrid.
"""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from apoyo import CLAVE
from pasos import capturar, entrar, entrar_socio, pestana


def _nueva(pagina: Page, titulo: str, inicio: str, fin: str, plazas: str = "") -> None:
    pagina.get_by_role("button", name="+ Nueva actividad").click()
    dialogo = pagina.get_by_role("dialog")
    dialogo.get_by_label("Título").fill(titulo)
    dialogo.get_by_label("Categoría").fill("Club de lectura")
    dialogo.get_by_label("Lugar").fill("Sala polivalente")
    dialogo.get_by_label("Empieza").fill(inicio)
    dialogo.get_by_label("Termina").fill(fin)
    if plazas:
        dialogo.get_by_label("Plazas (vacío = sin límite)").fill(plazas)
    dialogo.get_by_role("button", name="Programar").click()
    expect(pagina.get_by_role("heading", name=titulo)).to_be_visible()


def test_programar_apuntarse_y_pasar_lista(pagina: Page, movil: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.get_by_role("link", name="Actividades").click()
    expect(pagina.get_by_role("heading", name="Actividades")).to_be_visible()
    _nueva(pagina, "Club de lectura: Nada", "2026-03-13T18:00", "2026-03-13T19:30", plazas="1")
    expect(pagina.get_by_text("viernes, 13 de marzo, 18:00 – 19:30")).to_be_visible()
    pagina.get_by_role("button", name="Apuntar a un socio…").click()
    pagina.get_by_role("dialog").get_by_label("Carnet o DNI/NIE").fill("X1234567L")
    pagina.get_by_role("dialog").get_by_role("button", name="Apuntar").click()
    expect(pagina.get_by_role("link", name="Luis Martín Ruiz")).to_be_visible()

    # Ana lo ve completo y se apunta a la lista de espera desde el móvil.
    entrar_socio(movil, servidor, "ana@ejemplo.es", CLAVE)
    pestana(movil, "Actividades")
    club = movil.locator(".elemento", has_text="Club de lectura: Nada")
    expect(club.get_by_text("Completa · lista de espera")).to_be_visible()
    club.get_by_role("button", name="Apuntarme a la lista de espera").click()
    expect(movil.get_by_text("Estás el 1.º en la lista de espera").first).to_be_visible()
    expect(movil.get_by_role("link", name="Añadir a mi calendario").first).to_have_attribute(
        "href", re.compile(r"/api/v1/actividades/\d+/calendario\.ics$")
    )
    capturar(movil, "48-portal-actividades")

    pagina.reload()
    expect(pagina.get_by_role("heading", name="Lista (1 de 1 con plaza, 1 en espera)")).to_be_visible()
    expect(pagina.locator("tr", has_text="Ana García López").get_by_text("En espera", exact=True)).to_be_visible()
    capturar(pagina, "49-personal-actividad")
    # Luis avisa en el mostrador de que no puede ir: la plaza pasa a Ana.
    pagina.locator("tr", has_text="Luis Martín Ruiz").get_by_role("button", name="Dar de baja").click()
    expect(pagina.get_by_text("Baja hecha: la plaza pasa al primero que espera")).to_be_visible()
    expect(pagina.locator("tr", has_text="Ana García López").get_by_text("Con plaza")).to_be_visible()


def test_vino_sin_apuntarse_y_valora(pagina: Page, movil: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.goto(f"{servidor}/app/#/actividades")
    _nueva(pagina, "Taller de marcapáginas", "2026-03-10T10:00", "2026-03-10T11:00")
    pagina.get_by_role("button", name="Vino sin apuntarse…").click()
    pagina.get_by_role("dialog").get_by_label("Carnet o DNI/NIE").fill("12345678Z")
    pagina.get_by_role("dialog").get_by_role("button", name="Marcar que vino").click()
    fila = pagina.locator("tr", has_text="Ana García López")
    expect(fila.get_by_role("button", name="Vino", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(fila.get_by_role("button", name="No vino")).to_have_attribute("aria-pressed", "false")

    entrar_socio(movil, servidor, "ana@ejemplo.es", CLAVE)
    pestana(movil, "Actividades")
    taller = movil.locator(".elemento", has_text="Taller de marcapáginas").first
    expect(taller.get_by_text("Viniste. ¡Gracias!")).to_be_visible()
    taller.get_by_role("button", name="Valorar").click()
    dialogo = movil.get_by_role("dialog")
    dialogo.get_by_text("★★★★★").click()
    dialogo.get_by_label("Comentario (opcional, solo lo lee el personal)").fill("Muy entretenido")
    capturar(movil, "50-portal-valorar")
    dialogo.get_by_role("button", name="Enviar").click()
    expect(movil.get_by_text("Tu valoración: ★★★★★")).to_be_visible()

    pestana(movil, "Inicio")
    movil.get_by_role("link", name="Tus puntos y cómo funciona →").click()
    expect(movil.get_by_text("Asistencia: «Taller de marcapáginas»")).to_be_visible()
    expect(movil.get_by_text("Valoración: «Taller de marcapáginas»")).to_be_visible()

    pagina.reload()
    expect(pagina.get_by_text("Muy entretenido")).to_be_visible()


def test_el_quiosco_anuncia_las_proximas(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.goto(f"{servidor}/app/#/actividades")
    _nueva(pagina, "Cuentacuentos", "2026-03-14T11:00", "2026-03-14T12:00")
    pagina.goto(f"{servidor}/quiosco/")
    seccion = pagina.locator("section", has=pagina.get_by_role("heading", name="Próximas actividades"))
    expect(seccion.get_by_text("Cuentacuentos")).to_be_visible()
    expect(seccion.get_by_text("Plazas libres")).to_be_visible()
    capturar(pagina, "51-quiosco-actividades")
