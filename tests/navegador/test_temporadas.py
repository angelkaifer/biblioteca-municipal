"""Temporadas: el personal programa la ruta del trimestre; el socio ve sus retos, el recorrido y sus sellos.

Usa su propio servidor. "Hoy" es el martes 10/03/2026. Ana se llevó «Cien años de soledad» el 05/03
(un tema nuevo: Realismo mágico). En el mostrador se lleva hoy la revista (otro formato) y El Quijote
(un clásico): 3 retos, +20 puntos.
"""

from __future__ import annotations

from playwright.sync_api import Page, expect

from apoyo import CLAVE
from pasos import capturar, entrar, entrar_socio, pestana


def _prestar_a_ana(pagina: Page, codigo: str) -> None:
    campo = pagina.get_by_label("Código de barras de la copia")
    campo.fill(codigo)
    campo.press("Enter")
    pagina.get_by_label("Socio").fill("000001")
    pagina.get_by_role("button", name="Buscar").click()
    pagina.get_by_role("button", name="Prestar").click()
    expect(pagina.get_by_text("Prestado a Ana García López")).to_be_visible()


def test_programar_la_ruta_y_seguirla_en_el_portal(pagina: Page, movil: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.get_by_role("link", name="Temporadas").click()
    expect(pagina.get_by_text("Aún no hay temporadas.")).to_be_visible()
    pagina.get_by_role("link", name="+ Nueva temporada").click()
    expect(pagina.get_by_label("Primer día")).to_have_value("2026-04-01")  # Propone el trimestre siguiente.
    pagina.get_by_label("Nombre de la temporada").fill("Ruta lectora de primavera 2026")
    pagina.get_by_label("Primer día").fill("2026-03-01")
    pagina.get_by_label("Último día").fill("2026-05-31")
    retos = pagina.locator("tr.reto")
    expect(retos).to_have_count(6)  # La ruta de ejemplo, para cambiarla a gusto.
    expect(retos.nth(1).get_by_label("Dato")).to_have_value("revista")
    expect(retos.nth(0).get_by_label("Dato")).to_be_disabled()  # «Tema nuevo» no lleva dato.
    capturar(pagina, "52-personal-temporada-editar")
    pagina.get_by_role("button", name="Crear temporada").click()
    expect(pagina.get_by_text("Guardada: Ruta lectora de primavera 2026")).to_be_visible()
    ficha = pagina.locator("section", has=pagina.get_by_role("heading", name="Ruta lectora de primavera 2026"))
    expect(ficha.get_by_text("En curso")).to_be_visible()
    expect(ficha.get_by_text("Llévate 1 obra publicada antes de 1950")).to_be_visible()
    expect(ficha.get_by_role("link", name="Cambiar nombre o fin")).to_be_visible()
    capturar(pagina, "53-personal-temporadas")

    pagina.get_by_role("link", name="Mostrador").click()
    _prestar_a_ana(pagina, "MI-0412")
    _prestar_a_ana(pagina, "QJ-0001")

    entrar_socio(movil, servidor, "ana@ejemplo.es", CLAVE)
    tarjeta = movil.locator("section.ruta-socio")
    expect(tarjeta.get_by_role("heading", name="Ruta lectora de primavera 2026")).to_be_visible()
    expect(tarjeta.get_by_text("3 de 6 retos")).to_be_visible()
    tarjeta.get_by_role("link", name="Ver tus retos →").click()
    carton = movil.get_by_role("list", name="Retos de la ruta")
    expect(carton.locator("li.cumplido")).to_have_count(3)
    expect(carton.get_by_text("0 de 3")).to_be_visible()  # Todo a tiempo: aún no ha devuelto nada en la temporada.
    expect(movil.locator(".recorrido li.conseguido")).to_have_count(3)
    expect(movil.get_by_text("Aún no has completado ninguna temporada.")).to_be_visible()
    capturar(movil, "54-portal-ruta")

    pestana(movil, "Inicio")
    movil.get_by_role("link", name="Tus puntos y cómo funciona →").click()
    expect(movil.get_by_text("Ruta lectora de primavera 2026: 3 retos cumplidos")).to_be_visible()
    expect(movil.get_by_role("heading", name="Ruta de temporada: Ruta lectora de primavera 2026")).to_be_visible()
    expect(movil.get_by_text("Todos los retos: sello de la temporada y certificado + 50 puntos")).to_be_visible()
    movil.goto(f"{servidor}/mi/#/ruta/certificado")
    expect(movil.get_by_text("El certificado aparece cuando completas todos los retos de la ruta.")).to_be_visible()
