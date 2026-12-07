"""Servidor real (uvicorn en un hilo) y navegador sin ventana para las pruebas de interfaz.

Se saltan si Playwright no está instalado o no hay navegador. Para instalarlos:
``pip install playwright`` y ``python -m playwright install chromium``. Si ya tienes
Chrome, se usa ese con BIBLIOTECA_CHROME=/ruta/al/chrome. Con
BIBLIOTECA_NAVEGADOR_OBLIGATORIO=1 (la integración continua) no se saltan: fallan.
"""

from __future__ import annotations

import os
import socket
import threading
import time

import pytest
import uvicorn

OBLIGATORIO = os.environ.get("BIBLIOTECA_NAVEGADOR_OBLIGATORIO") == "1"
if not OBLIGATORIO:
    pytest.importorskip("playwright.sync_api", reason="Playwright no está instalado")
from playwright.sync_api import Error as ErrorPlaywright  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

import escenario  # noqa: E402
from apoyo import CLAVE, HOY, ajustes, fijar_hoy  # noqa: E402
from biblioteca.api.app import create_app  # noqa: E402
from biblioteca.api.seguridad import CifradorArgon2  # noqa: E402
from biblioteca.dominio.notificaciones import Canal  # noqa: E402
from biblioteca.infraestructura.canales import CanalEnMemoria  # noqa: E402
from biblioteca.infraestructura.sql import crear_motor  # noqa: E402
from biblioteca.infraestructura.sql.tablas import metadata  # noqa: E402


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def servidor(tmp_path_factory):
    """Arranca la app con el escenario de ejemplo en un puerto libre.

    La base de datos es un fichero SQLite, como en producción: el navegador lanza varias
    peticiones a la vez y cada una necesita su propia conexión (la base en memoria de las
    otras pruebas comparte una sola).

    Yields:
        La URL base, p. ej. http://127.0.0.1:54321
    """
    with pytest.MonkeyPatch.context() as parche:
        fijar_hoy(parche, HOY)
        motor = crear_motor(f"sqlite:///{tmp_path_factory.mktemp('navegador') / 'biblioteca.db'}")
        metadata.create_all(motor)
        cifrador = CifradorArgon2(time_cost=1, memory_cost=1024, parallelism=1)
        escenario.cargar(motor, cifrador, CLAVE)
        # Emails en memoria: la API envía al momento el código de acceso y el correo de prueba.
        # «Rellenar desde ISBN» sin salir a internet: una fuente fija (ver escenario.ConsultaFija).
        app = create_app(ajustes(), motor, canales={Canal.EMAIL: CanalEnMemoria(Canal.EMAIL)},
                         consultas=(escenario.ConsultaFija(),))
        app.state.cifrador = cifrador
        puerto = _puerto_libre()
        servidor_uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_level="warning"))
        hilo = threading.Thread(target=servidor_uv.run, daemon=True)
        hilo.start()
        limite = time.monotonic() + 10
        while not servidor_uv.started:
            if time.monotonic() > limite:
                pytest.fail("El servidor no ha arrancado")
            time.sleep(0.05)
        yield f"http://127.0.0.1:{puerto}"
        servidor_uv.should_exit = True
        hilo.join(timeout=5)
        motor.dispose()


@pytest.fixture(scope="module")
def navegador():
    """Chromium sin ventana (o el Chrome indicado en BIBLIOTECA_CHROME)."""
    with sync_playwright() as p:
        try:
            nav = p.chromium.launch(executable_path=os.environ.get("BIBLIOTECA_CHROME") or None)
        except ErrorPlaywright as error:
            if OBLIGATORIO:
                raise
            pytest.skip(f"No hay navegador para Playwright: {error.message.splitlines()[0]}")
        yield nav
        nav.close()


@pytest.fixture
def abrir_pestana(navegador):
    """Abre pestañas en español que fallan la prueba si la consola muestra errores (p. ej. CSP).

    Se le pasan las opciones del contexto de Playwright (tamaño, móvil…). Cada pestaña tiene
    su propio contexto: no comparte la sesión con las demás.
    """
    abiertas: list[tuple] = []

    def abrir(**opciones):
        contexto = navegador.new_context(locale="es-ES", **opciones)
        pestana = contexto.new_page()
        errores: list[str] = []
        pestana.on("console", lambda m: errores.append(m.text) if m.type == "error" else None)
        pestana.on("pageerror", lambda e: errores.append(str(e)))
        abiertas.append((contexto, errores))
        return pestana

    yield abrir
    for contexto, errores in abiertas:
        contexto.close()
        # Los 4xx esperados (p. ej. una regla incumplida) se ven en consola como "Failed to load resource".
        reales = [e for e in errores if "Failed to load resource" not in e]
        assert not reales, reales


@pytest.fixture
def pagina(abrir_pestana):
    """Pestaña de escritorio (1280 x 860)."""
    return abrir_pestana(viewport={"width": 1280, "height": 860})


@pytest.fixture
def movil(navegador, abrir_pestana):
    """Pestaña con tamaño y tacto de móvil (390 x 844)."""
    return abrir_pestana(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
