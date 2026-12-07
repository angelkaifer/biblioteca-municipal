"""Portal del socio (/mi/) en un móvil: activar con código, renovar, renunciar, reservar y contacto.

Usa su propio servidor (el escenario se carga de nuevo para este módulo), así lo que cambian
estas pruebas no afecta a las del mostrador.
"""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from apoyo import CLAVE
from escenario import EMAIL_PERSONAL
from pasos import capturar, entrar, entrar_socio, pestana

CLAVE_EVA = "clave nueva de Eva 1"


def test_el_mostrador_da_un_codigo_y_el_socio_activa_su_cuenta_en_el_movil(pagina: Page, movil: Page, servidor: str):
    # En el mostrador: ficha de Eva -> código de acceso, que solo se ve una vez.
    entrar(pagina, servidor)
    pagina.goto(f"{servidor}/app/#/socios")
    pagina.get_by_label("Ir a un socio").fill("00000023T")
    pagina.get_by_role("button", name="Buscar").click()
    expect(pagina.get_by_role("heading", name="Eva Sánchez Gil")).to_be_visible()
    pagina.get_by_role("button", name="Código de acceso…").click()
    pagina.get_by_role("button", name="Crear código").click()
    expect(pagina.get_by_role("heading", name="Entrégale estos datos")).to_be_visible()
    codigo = pagina.locator(".codigo-acceso").inner_text()
    carnet = pagina.locator("dialog dd.mono").first.inner_text()
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}", codigo), codigo
    capturar(pagina, "30-personal-codigo-acceso")
    pagina.get_by_role("button", name="Hecho").click()

    # En el móvil de Eva: activa con carnet y código (sin ceros delante ni guion: también vale).
    movil.goto(f"{servidor}/mi/")
    movil.get_by_role("button", name="Tengo un código del mostrador").click()
    movil.get_by_label("Número de carnet").fill(carnet.lstrip("0"))
    movil.get_by_label("Código de acceso").fill(codigo.replace("-", "").lower())
    movil.get_by_label("Contraseña nueva (mínimo 10 caracteres)").fill(CLAVE_EVA)
    movil.get_by_label("Repite la contraseña").fill(CLAVE_EVA)
    capturar(movil, "31-portal-activar")
    movil.get_by_role("button", name="Activar y entrar").click()

    # Inicio: lo urgente primero. A Eva le apartaron Alien y debe la multa de un retraso.
    expect(movil.get_by_role("heading", name="Hola, Eva")).to_be_visible()
    expect(movil.get_by_role("heading", name="¡Tienes una copia esperándote!")).to_be_visible()
    expect(movil.get_by_text("Alien", exact=True)).to_be_visible()
    expect(movil.get_by_role("heading", name="Tienes una multa pendiente")).to_be_visible()
    expect(movil.get_by_text("Puedes tener 5 préstamos a la vez")).to_be_visible()  # Adulta: límite 5.
    expect(movil.get_by_text("null", exact=True)).to_have_count(0)  # Los huecos opcionales no dejan texto.
    capturar(movil, "32-portal-inicio")

    # Le tocó el 08/03 y hoy (10/03) es su último día para aceptar Alien; debe dinero para llevársela.
    expect(movil.get_by_text("Hoy es el último día para aceptarla")).to_be_visible()
    expect(movil.get_by_text("Para llevártela tendrás que resolver esto")).to_be_visible()
    movil.get_by_role("button", name="Aceptar", exact=True).click()
    expect(movil.get_by_text("Aceptada: recógela antes del final del 13/03/2026")).to_be_visible()
    expect(movil.get_by_text("La aceptaste. Te la guardamos en el mostrador hasta el")).to_be_visible()
    movil.get_by_role("button", name="Ya no la quiero").click()
    movil.get_by_role("button", name="Sí, ya no la quiero").click()
    expect(movil.get_by_text("Has renunciado a la copia apartada")).to_be_visible()
    expect(movil.get_by_role("heading", name="¡Tienes una copia esperándote!")).to_have_count(0)

    # El código ya se usó: no vale una segunda vez.
    movil.get_by_role("navigation", name="Secciones").get_by_role("link", name="Cuenta").click()
    movil.get_by_role("button", name="Salir").click()
    movil.get_by_role("button", name="Tengo un código del mostrador").click()
    movil.get_by_label("Número de carnet").fill(carnet)
    movil.get_by_label("Código de acceso").fill(codigo)
    movil.get_by_label("Contraseña nueva (mínimo 10 caracteres)").fill(CLAVE_EVA)
    movil.get_by_label("Repite la contraseña").fill(CLAVE_EVA)
    movil.get_by_role("button", name="Activar y entrar").click()
    expect(movil.get_by_text("El número de carnet o el código de acceso no son válidos")).to_be_visible()


def test_el_socio_renueva_reserva_y_cambia_su_contacto(movil: Page, servidor: str):
    entrar_socio(movil, servidor, "ana@ejemplo.es", CLAVE)
    expect(movil.get_by_role("heading", name="Hola, Ana")).to_be_visible()

    # Cien años de soledad: salió el 05/03, libro de 21 días -> vence el 26/03. Se renueva una vez.
    pestana(movil, "Préstamos")
    expect(movil.get_by_text("Devolver antes del 26/03/2026")).to_be_visible()
    movil.get_by_role("button", name="Renovar").click()
    expect(movil.get_by_text(re.compile(r"Renovado: ahora vence el"))).to_be_visible()
    expect(movil.get_by_text(re.compile("No se puede renovar"))).to_be_visible()
    capturar(movil, "33-portal-prestamos")

    # El principito lo tiene Leo: Ana pide que le avisen.
    pestana(movil, "Buscar")
    movil.get_by_label("Qué buscas").fill("principito")
    movil.get_by_label("Qué buscas").press("Enter")
    movil.get_by_role("link", name=re.compile("El principito")).click()
    expect(movil.get_by_text("Ahora mismo todas las copias están prestadas o apartadas.")).to_be_visible()
    expect(movil.get_by_text("Sala infantil")).to_be_visible()  # Dónde suele estar.
    movil.get_by_role("button", name="Avísame cuando esté libre").click()
    expect(movil.get_by_text("Estás en la lista de espera: vas el 1.º de 1.")).to_be_visible()
    capturar(movil, "34-portal-obra")

    pestana(movil, "Reservas")
    expect(movil.get_by_text("Vas el 1.º de 1 en la lista")).to_be_visible()
    capturar(movil, "35-portal-reservas")
    movil.get_by_role("button", name="Salir de la lista").click()
    expect(movil.get_by_text("No estás esperando ninguna obra.")).to_be_visible()

    # Contacto: el teléfono lo cambia ella misma; el email de acceso no cambia.
    pestana(movil, "Cuenta")
    movil.get_by_role("button", name="Cambiar email o teléfono").click()
    movil.get_by_label("Teléfono (9 cifras)").fill("600111222")
    movil.get_by_role("button", name="Guardar").click()
    expect(movil.get_by_text("Contacto actualizado")).to_be_visible()
    expect(movil.get_by_text("600111222")).to_be_visible()
    capturar(movil, "36-portal-cuenta")

    pestana(movil, "Inicio")
    movil.get_by_role("link", name="Ver lo que has leído →").click()
    expect(movil.get_by_role("heading", name="Historial")).to_be_visible()


def test_cada_cual_en_su_puerta(pagina: Page, servidor: str):
    # Un socio en la vista del personal: se le explica y se le enlaza su portal.
    pagina.goto(f"{servidor}/app/")
    pagina.get_by_label("Email").fill("ana@ejemplo.es")
    pagina.get_by_label("Contraseña").fill(CLAVE)
    pagina.get_by_role("button", name="Entrar").click()
    expect(pagina.get_by_text("Esta zona es del personal de la biblioteca")).to_be_visible()
    pagina.get_by_role("link", name="tu portal de socio").click()
    expect(pagina).to_have_url(re.compile(r"/mi/"))

    # El personal en el portal: va a su vista.
    entrar_socio(pagina, servidor, EMAIL_PERSONAL, CLAVE)
    expect(pagina).to_have_url(re.compile(r"/app/"))
    expect(pagina.get_by_role("heading", name="Mostrador")).to_be_visible()
