"""Plan de fidelidad: el nivel en el portal del socio y las reglas en la vista del personal.

Usa su propio servidor (el escenario se carga de nuevo para este módulo).
"""

from __future__ import annotations

from playwright.sync_api import Page, expect

from apoyo import CLAVE
from pasos import capturar, entrar, entrar_socio


def test_el_socio_ve_su_nivel_y_como_funciona(movil: Page, servidor: str):
    entrar_socio(movil, servidor, "ana@ejemplo.es", CLAVE)
    # Ana: 3 años x 25 = 75 + 10 por una devolución a tiempo = 85 puntos; le faltan 65 para «Lector habitual».
    tarjeta = movil.locator("section.nivel-socio")
    expect(tarjeta.get_by_role("heading", name="Tu nivel")).to_be_visible()
    expect(tarjeta.get_by_text("85 puntos")).to_be_visible()
    expect(tarjeta.get_by_text("Te faltan 65 puntos para «Lector habitual».")).to_be_visible()
    movil.get_by_role("link", name="Tus puntos y cómo funciona →").click()

    expect(movil.get_by_role("heading", name="Tu nivel", exact=True)).to_be_visible()
    expect(movil.get_by_text("Por 3 años como socio")).to_be_visible()
    expect(movil.get_by_text("Devolución a tiempo: «La sombra del viento»")).to_be_visible()
    expect(movil.get_by_text("El próximo, al cumplir 5 años como socio.")).to_be_visible()
    expect(movil.get_by_role("heading", name="Cómo se ganan los puntos")).to_be_visible()
    expect(movil.get_by_text("1 préstamo más a la vez").first).to_be_visible()
    expect(movil.get_by_text("null", exact=True)).to_have_count(0)
    capturar(movil, "45-portal-nivel")


def test_el_personal_ve_el_nivel_y_cambia_las_reglas(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    # Luis lleva 18 años: 450 puntos, Gran lector. Pero debe una multa: sus beneficios esperan y su límite sigue en 5.
    pagina.goto(f"{servidor}/app/#/socios")
    pagina.get_by_label("Ir a un socio").fill("X1234567L")
    pagina.get_by_role("button", name="Buscar").click()
    expect(pagina.get_by_text("Gran lector · 450 puntos")).to_be_visible()
    expect(pagina.get_by_text("en pausa mientras tenga multas")).to_be_visible()
    expect(pagina.get_by_text("1 de 5", exact=True)).to_be_visible()
    pagina.get_by_role("button", name="Cobrar 4,00 €").click()
    pagina.get_by_role("dialog").get_by_role("button", name="Cobrar").click()
    expect(pagina.get_by_text("1 de 7", exact=True)).to_be_visible()  # Sin deuda: +2 préstamos de su nivel.
    capturar(pagina, "47-personal-socio-nivel")

    pagina.get_by_role("link", name="Fidelidad").click()
    expect(pagina.get_by_role("heading", name="Plan de fidelidad")).to_be_visible()
    capturar(pagina, "46-personal-fidelidad")
    pagina.get_by_label("Puntos por cada año como socio").fill("20")
    pagina.get_by_role("button", name="Guardar puntos y topes").click()
    expect(pagina.get_by_text("Guardado: se aplica ya a todos los socios")).to_be_visible()
    expect(pagina.get_by_label("Puntos por cada año como socio")).to_have_value("20")

    # Un nivel sin empezar en 0 no se acepta; el error se ve y no cambia nada.
    pagina.locator("tr.nivel").first.get_by_label("Desde (puntos)").fill("5")
    pagina.get_by_role("button", name="Guardar niveles").click()
    expect(pagina.get_by_text("El primer nivel tiene que empezar en 0 puntos")).to_be_visible()
