"""Prueba de humo en un navegador real: el personal presta y devuelve; el público consulta.

Con la variable BIBLIOTECA_CAPTURAS=carpeta se guardan capturas de cada pantalla.
"""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from escenario import ISBN_EN_FUENTE
from pasos import capturar, entrar


def escanear(pagina: Page, codigo: str) -> None:
    campo = pagina.get_by_label("Código de barras de la copia")
    campo.fill(codigo)
    campo.press("Enter")


def test_el_personal_presta_y_devuelve_en_el_mostrador(pagina: Page, servidor: str):
    entrar(pagina, servidor)

    escanear(pagina, "qj-0001")  # En minúsculas: la pantalla lo normaliza.
    expect(pagina.get_by_text("Disponible", exact=True)).to_be_visible()
    pagina.get_by_label("Socio").fill("000001")
    pagina.get_by_role("button", name="Buscar").click()
    expect(pagina.get_by_text("Ana García López")).to_be_visible()
    capturar(pagina, "02-mostrador-prestar")
    pagina.get_by_role("button", name="Prestar").click()
    expect(pagina.get_by_text("Prestado a Ana García López")).to_be_visible()
    expect(
        pagina.get_by_text("Devolver antes del 31/03/2026", exact=False)
    ).to_be_visible()  # 10/03 + 21 días de plazo de un libro.

    pagina.get_by_role("button", name="Devolver", exact=True).click()
    expect(pagina.get_by_text("Devuelto")).to_be_visible()
    expect(pagina.get_by_text("Disponible", exact=True)).to_be_visible()


def test_el_mostrador_avisa_del_retraso_y_explica_por_que_no_presta(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    escanear(pagina, "QJ-0002")  # Prestada a Luis el 10/02: venció el 03/03, 7 días tarde.
    expect(pagina.get_by_text("7 días tarde")).to_be_visible()
    expect(pagina.get_by_text("Cargo si se devuelve hoy: 3,50 €")).to_be_visible()  # 7 × 0,50 €
    capturar(pagina, "03-mostrador-retraso")

    escanear(pagina, "SV-0002")
    pagina.get_by_label("Socio").fill("00000023T")  # Eva, que debe una multa.
    pagina.get_by_role("button", name="Buscar").click()
    pagina.get_by_role("button", name="Prestar").click()
    expect(pagina.get_by_text("No se puede hacer")).to_be_visible()
    expect(pagina.get_by_role("button", name="Cobrar")).to_be_visible()
    capturar(pagina, "04-mostrador-regla")


def test_las_pantallas_de_gestion_cargan(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.get_by_role("link", name="Catálogo").click()
    expect(pagina.get_by_text("Cien años de soledad")).to_be_visible()
    capturar(pagina, "05-catalogo")
    pagina.get_by_text("Don Quijote de la Mancha").click()
    expect(pagina.get_by_role("heading", name="Copias")).to_be_visible()
    expect(pagina.get_by_text("Luis Martín Ruiz")).to_be_visible()  # El personal sí ve quién la tiene.
    capturar(pagina, "06-ficha-obra")

    pagina.get_by_role("link", name="Socios").click()
    pagina.get_by_label("Ir a un socio").fill("00000023T")
    pagina.get_by_role("button", name="Buscar").click()
    expect(pagina.get_by_role("heading", name="Eva Sánchez Gil")).to_be_visible()
    expect(pagina.get_by_role("button", name=re.compile(r"^Cobrar"))).to_be_visible()
    capturar(pagina, "07-ficha-socio")

    pagina.get_by_role("link", name="Avisos").click()
    expect(pagina.get_by_text("AL-0001")).to_be_visible()
    expect(pagina.get_by_text("Por decidir")).to_be_visible()  # Le tocó a Eva; aún no ha aceptado.
    expect(pagina.get_by_text("tiene 3 día(s) para aceptar")).to_be_visible()
    capturar(pagina, "08-avisos")
    pagina.get_by_role("button", name="Entregar o renunciar").click()
    expect(pagina.get_by_text("Por decidir", exact=True)).to_be_visible()
    expect(pagina.get_by_text("multas pendientes")).to_be_visible()  # Lo que tendría que resolver.
    expect(pagina.get_by_role("button", name="La quiere (aceptar)")).to_be_visible()
    capturar(pagina, "08b-mostrador-apartado")

    pagina.get_by_role("link", name="Informes").click()
    expect(pagina.get_by_text("Con retraso")).to_be_visible()
    capturar(pagina, "09-informes")


def test_el_quiosco_dice_donde_esta_sin_datos_personales(pagina: Page, servidor: str):
    pagina.set_viewport_size({"width": 1080, "height": 1500})
    pagina.goto(f"{servidor}/quiosco/")
    expect(pagina.get_by_role("heading", name="¿Qué buscas?")).to_be_visible()
    expect(pagina.get_by_role("button", name=re.compile(r"^Novela"))).to_be_visible()
    novedades = pagina.locator(".novedades")
    expect(novedades.get_by_role("heading", name="Novedades")).to_be_visible()
    expect(novedades.locator(".resultado").first).to_contain_text("Alien")  # La última catalogada va primero.
    capturar(pagina, "10-quiosco-inicio")

    pagina.get_by_label("Qué buscas").fill("quijote")
    pagina.get_by_role("button", name="Buscar").click()
    expect(pagina.get_by_text("1 resultado")).to_be_visible()
    expect(pagina.get_by_text("1 disponible")).to_be_visible()  # QJ-0001 libre; QJ-0002 prestada; QJ-0003 solo sala.
    capturar(pagina, "11-quiosco-resultados")

    pagina.get_by_role("button", name="Películas").click()
    expect(pagina.get_by_text("con esos filtros")).to_be_visible()
    pagina.get_by_role("button", name="Todo", exact=True).click()
    expect(pagina.get_by_text("1 disponible")).to_be_visible()

    pagina.get_by_text("Don Quijote de la Mancha").click()
    expect(pagina.get_by_text("N CER qui")).to_be_visible()
    expect(pagina.get_by_text("Luis")).to_have_count(0)  # Nunca dice quién la tiene.
    relacionadas = pagina.locator(".relacionadas").filter(has_text="Más sobre Clásicos")  # Primer tema, en orden.
    expect(relacionadas.get_by_role("button", name=re.compile("El principito"))).to_be_visible()
    expect(relacionadas.get_by_text("Don Quijote de la Mancha")).to_have_count(0)  # Sin la propia obra.
    expect(pagina.get_by_text("Más de Miguel de Cervantes")).to_have_count(0)  # Su única obra: sin fila vacía.
    capturar(pagina, "12-quiosco-ficha")


def test_el_quiosco_filtra_sin_texto_y_vuelve_al_inicio_si_nadie_lo_usa(pagina: Page, servidor: str):
    pagina.clock.install()
    pagina.goto(f"{servidor}/quiosco/")
    expect(pagina.get_by_role("heading", name="¿Qué buscas?")).to_be_visible()

    pagina.get_by_role("button", name="Películas").click()
    expect(pagina).to_have_url(re.compile(r"#/buscar\?tipo=audiovisual$"))
    expect(pagina.get_by_text("1 resultado")).to_be_visible()  # Alien es la única película.

    pagina.get_by_role("button", name="Letra más grande").click()
    expect(pagina.locator("html")).to_have_class(re.compile("letra-grande"))
    expect(pagina.get_by_role("button", name="Letra normal")).to_be_visible()  # Dice lo que hará, no lo que busca.

    pagina.clock.run_for("00:51")
    dialogo = pagina.get_by_role("alertdialog", name="¿Sigues ahí?")
    expect(dialogo).to_be_visible()
    capturar(pagina, "17-quiosco-sigues-ahi")
    dialogo.get_by_role("button", name="Sigo aquí").click()
    expect(dialogo).to_have_count(0)
    expect(pagina.get_by_text("1 resultado")).to_be_visible()

    pagina.clock.run_for("01:01")
    expect(pagina.get_by_role("heading", name="¿Qué buscas?")).to_be_visible()
    expect(pagina.locator("html")).not_to_have_class(re.compile("letra-grande"))
    expect(pagina.get_by_role("button", name="Letra más grande")).to_be_visible()


def test_catalogar_con_idioma_de_la_lista_y_autoria_por_filas(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.goto(f"{servidor}/app/#/catalogo/nueva")
    pagina.get_by_label("Título", exact=True).fill("Los miserables")
    pagina.get_by_label("Idioma").select_option(label="Francés")
    pagina.get_by_label("Nombre de la persona").fill("Victor Hugo")
    pagina.get_by_role("button", name="+ Añadir persona").click()
    pagina.get_by_label("Nombre de la persona").nth(1).fill("Ana Pérez")
    pagina.get_by_label("Papel").nth(1).select_option("TRADUCTOR")
    pagina.get_by_label("ISBN", exact=True).fill("978-84-9759-220-8")
    pagina.get_by_role("spinbutton", name="Año").fill("1862")
    pagina.get_by_label("Páginas").fill("1500")
    capturar(pagina, "15-catalogar")
    pagina.get_by_role("button", name="Catalogar").click()
    expect(pagina.get_by_role("heading", name="Los miserables")).to_be_visible()
    expect(pagina.get_by_text("Victor Hugo, Ana Pérez (traductor)")).to_be_visible()
    expect(pagina.get_by_text("Francés")).to_be_visible()
    pagina.get_by_role("button", name="+ Añadir copia").click()
    dialogo = pagina.get_by_role("dialog")
    expect(dialogo.get_by_label("Signatura")).to_have_value("HUG mis")  # Hugo + miserables.
    dialogo.get_by_label("Código de barras").fill("lm-0001")
    dialogo.get_by_label("Sección").select_option("N")
    expect(dialogo.get_by_text("Tejuelo: N HUG mis")).to_be_visible()
    capturar(pagina, "16-anadir-copia")
    dialogo.get_by_role("button", name="Guardar").click()
    expect(pagina.get_by_role("cell", name="N HUG mis Narrativa adultos")).to_be_visible()


def test_catalogar_rellenando_desde_el_isbn(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.goto(f"{servidor}/app/#/catalogo/nueva")
    buscar = pagina.get_by_label("ISBN a buscar")
    buscar.fill("978-0-00-000000-2")
    buscar.press("Enter")  # Enter busca; no envía el formulario.
    expect(pagina.get_by_text("Ninguna fuente tiene ese ISBN")).to_be_visible()
    buscar.fill(f"{ISBN_EN_FUENTE[:3]}-{ISBN_EN_FUENTE[3:]}")
    pagina.get_by_role("button", name="Buscar").click()
    expect(
        pagina.get_by_text("Datos de Fuente de prueba: revísalos antes de catalogar. Falta: idioma.")
    ).to_be_visible()
    expect(pagina.get_by_label("Título", exact=True)).to_have_value("El camino")
    expect(pagina.get_by_label("ISBN", exact=True)).to_have_value(ISBN_EN_FUENTE)
    expect(pagina.get_by_label("Nombre de la persona")).to_have_value("Delibes, Miguel")
    expect(pagina.get_by_label("Materias separadas por comas")).to_have_value("Novela, Infancia")
    expect(pagina.get_by_label("Páginas")).to_have_value("240")
    capturar(pagina, "55-catalogar-desde-isbn")
    pagina.get_by_role("button", name="Catalogar").click()
    expect(pagina.get_by_role("heading", name="El camino")).to_be_visible()
    expect(pagina.get_by_text("Delibes, Miguel")).to_be_visible()


def test_secciones_se_crean_se_mudan_y_no_se_retiran_con_copias(pagina: Page, servidor: str):
    entrar(pagina, servidor)
    pagina.get_by_role("link", name="Secciones").click()
    expect(pagina.get_by_role("heading", name="Secciones")).to_be_visible()
    fila_n = pagina.get_by_role("row").filter(has_text="Narrativa adultos")
    expect(fila_n).to_contain_text("Planta baja")

    pagina.get_by_role("button", name="+ Nueva sección").click()
    dialogo = pagina.get_by_role("dialog")
    dialogo.get_by_label("Código del tejuelo").fill("j")
    dialogo.get_by_label("Nombre para el público").fill("Juvenil")
    dialogo.get_by_label("Planta").fill("1")
    dialogo.get_by_role("button", name="Guardar").click()
    expect(pagina.get_by_role("row").filter(has_text="Juvenil")).to_contain_text("Planta 1")

    fila_n.get_by_role("button", name="Retirar").click()
    expect(pagina.get_by_role("alert")).to_contain_text("muévelas a otra sección")

    fila_n.get_by_role("button", name="Editar").click()
    dialogo.get_by_label("Planta").fill("2")
    dialogo.get_by_label("Lugar (opcional)").fill("Ala norte")
    dialogo.get_by_role("button", name="Guardar").click()
    expect(fila_n).to_contain_text("Planta 2")
    capturar(pagina, "18-secciones")

    pagina.goto(f"{servidor}/quiosco/#/buscar?texto=sombra")
    pagina.get_by_role("button", name=re.compile("La sombra del viento")).click()
    expect(pagina.locator(".sitio")).to_contain_text("Narrativa adultosPlanta 2 · Ala norte")  # La mudanza llega sola.
