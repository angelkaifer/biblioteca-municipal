"""Mostrador sin conexión: si el servidor no responde, se apunta en el navegador y se envía al volver.

Con la variable BIBLIOTECA_CAPTURAS=carpeta se guardan capturas de cada pantalla.
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.sync_api import Page, expect

from pasos import capturar, entrar

API = "**/api/v1/**"


def cortar_servidor(pagina: Page) -> None:
    """Simula que el servidor no responde: toda llamada a la API falla por red."""
    pagina.context.route(API, lambda ruta: ruta.abort("internetdisconnected"))


def apuntar(pagina: Page, codigo: str, socio: str | None = None, estado: str | None = None) -> None:
    pagina.get_by_label("Código de la copia").fill(codigo)
    if estado:
        pagina.get_by_label("Estado al devolver").select_option(estado)
    if socio:
        pagina.get_by_label("Carnet o DNI/NIE del socio (para prestar)").fill(socio)
        pagina.get_by_role("button", name="Prestar sin conexión").click()
    else:
        pagina.get_by_role("button", name="Devolver sin conexión").click()


def test_presta_y_devuelve_sin_servidor_y_lo_envia_al_volver(pagina: Page, servidor: str):
    # El reloj del navegador en el mismo día que el servidor de pruebas (10/03/2026).
    pagina.clock.set_fixed_time(datetime(2026, 3, 10, 10, 30, tzinfo=ZoneInfo("Europe/Madrid")))
    entrar(pagina, servidor)
    cortar_servidor(pagina)

    campo = pagina.get_by_label("Código de barras de la copia")
    campo.fill("qj-0001")
    campo.press("Enter")
    expect(pagina.get_by_text("Sin conexión con el servidor")).to_be_visible()
    expect(pagina.get_by_label("Código de la copia")).to_have_value("QJ-0001")  # Sigue con lo escaneado.

    apuntar(pagina, "QJ-0001", socio="000001")  # Ana.
    expect(pagina.get_by_text("Apuntado: préstamo de QJ-0001 al socio 000001")).to_be_visible()
    apuntar(pagina, "QJ-0002")  # Luis la devuelve (venció el 03/03).
    apuntar(pagina, "SV-0002", socio="00000023T")  # Eva debe una multa: el servidor lo rechazará.
    pagina.get_by_label("Código de la copia").fill("SV-0001")
    pagina.get_by_role("button", name="Prestar sin conexión").click()  # Sin socio no se apunta.
    expect(pagina.get_by_text("Para prestar, escribe el carnet")).to_be_visible()

    lateral = pagina.get_by_role("navigation", name="Secciones")
    expect(lateral.get_by_text("Sin conexión · 3 por enviar")).to_be_visible()
    cola = pagina.get_by_role("region", name="Operaciones sin conexión")
    expect(cola.get_by_role("row")).to_have_count(4)  # Cabecera + 3.
    capturar(pagina, "63-mostrador-sin-conexion")

    # Vuelve el servidor: se envían en orden, con su día; el rechazo queda como conflicto.
    pagina.context.unroute(API)
    pagina.get_by_role("button", name="Comprobar la conexión").click()
    expect(pagina.get_by_text("Operaciones sin conexión: 2 enviadas, 1 con conflicto.")).to_be_visible()
    expect(lateral.get_by_text("1 con conflicto")).to_be_visible()
    expect(cola.get_by_text("Conflicto", exact=True)).to_be_visible()
    expect(cola.get_by_text("multas", exact=False)).to_be_visible()
    capturar(pagina, "64-mostrador-conflicto")

    campo = pagina.get_by_label("Código de barras de la copia")
    campo.fill("QJ-0001")
    campo.press("Enter")
    expect(pagina.get_by_text("Ana García López")).to_be_visible()  # Prestada de verdad.
    campo.fill("QJ-0002")
    campo.press("Enter")
    expect(pagina.get_by_text("Disponible", exact=True)).to_be_visible()  # Devuelta.

    cola.get_by_role("button", name="Quitar…").click()  # Resuelto a mano: se quita.
    pagina.get_by_role("dialog").get_by_role("button", name="Quitar").click()
    expect(cola).to_have_count(0)
    expect(lateral.locator("#estado-conexion")).to_be_hidden()


def test_se_abre_sin_servidor_si_el_navegador_la_guardo(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    # Espera a que el service worker tenga guardada la aplicación.
    pagina.wait_for_function("""async () => {
        await navigator.serviceWorker.ready;
        const cache = await caches.open("biblioteca-personal-v1");
        return (await cache.keys()).some((r) => r.url.endsWith("/sin-conexion.js"));
    }""")
    pagina.context.set_offline(True)
    pagina.reload()
    expect(pagina.get_by_text("Sin conexión con el servidor")).to_be_visible()
    expect(pagina.get_by_role("navigation", name="Secciones").get_by_text("Sin conexión")).to_be_visible()
    pagina.context.set_offline(False)


def test_el_quiosco_sigue_buscando_en_su_copia_del_catalogo(pagina: Page, servidor: str):
    pagina.set_viewport_size({"width": 1080, "height": 1300})
    pagina.goto(f"{servidor}/quiosco/")
    expect(pagina.get_by_role("heading", name="¿Qué buscas?")).to_be_visible()
    # Espera a que el quiosco haya guardado el catálogo y la aplicación.
    pagina.wait_for_function("""async () => {
        await navigator.serviceWorker.ready;
        const bd = await new Promise((ok) => { const p = indexedDB.open("biblioteca-quiosco", 1); p.onsuccess = () => ok(p.result); });
        const guardado = await new Promise((ok) => {
            const p = bd.transaction("catalogo").objectStore("catalogo").get("actual"); p.onsuccess = () => ok(p.result); });
        const cache = await caches.open("biblioteca-quiosco-v1");
        return Boolean(guardado) && (await cache.keys()).some((r) => r.url.endsWith("/catalogo-local.js"));
    }""")
    cortar_servidor(pagina)

    pagina.get_by_label("Qué buscas").fill("QUIJOTE mancha")  # Palabras sueltas, en mayúsculas.
    pagina.get_by_role("button", name="Buscar").click()
    expect(pagina.get_by_text("Sin conexión con el catálogo en línea.")).to_be_visible()
    expect(pagina.get_by_text("1 resultado")).to_be_visible()
    expect(pagina.get_by_text("Pregunta si está libre")).to_be_visible()  # No sabe qué está prestado.
    capturar(pagina, "65-quiosco-sin-conexion")

    pagina.get_by_text("Don Quijote de la Mancha").click()
    expect(pagina.get_by_text("Normalmente está en:")).to_be_visible()
    expect(pagina.get_by_text("N CER qui")).to_be_visible()
    expect(pagina.locator(".relacionadas").filter(has_text="Más sobre Clásicos")).to_be_visible()
    capturar(pagina, "66-quiosco-ficha-sin-conexion")

    # Aunque se reinicie el navegador del quiosco sin red, la aplicación y el catálogo siguen ahí.
    pagina.context.set_offline(True)
    pagina.goto(f"{servidor}/quiosco/#/buscar?texto=principito")
    expect(pagina.get_by_role("button", name=re.compile("El principito"))).to_be_visible()
    pagina.context.set_offline(False)
    pagina.context.unroute(API)
