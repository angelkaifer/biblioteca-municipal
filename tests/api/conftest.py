"""Escenario de las pruebas de la API: app sobre la base de pruebas, con datos y cuentas.

- Base de datos: SQLite en memoria compartida entre hilos (los endpoints síncronos
  corren en un grupo de hilos) o, con ``--almacen postgres``, un esquema propio en Postgres.
- Argon2 con coste bajo para que las pruebas vayan rápidas (el algoritmo es el real).
- "Hoy" fijo: el reloj del paquete (utilidades.ahora_utc) se sustituye en cada prueba.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import fabricas as f
from apoyo import CLAVE, HOY, ajustes, fijar_hoy
from biblioteca.api.app import create_app
from biblioteca.api.seguridad import CifradorArgon2
from biblioteca.aplicacion.cuentas import ServicioCuentas
from biblioteca.dominio.cuentas import Rol
from biblioteca.dominio.notificaciones import Canal
from biblioteca.infraestructura.canales import CanalEnMemoria
from biblioteca.infraestructura.sql import UnidadDeTrabajoSql


@pytest.fixture
def api(monkeypatch):
    """App con catálogo, tres socios (Ana y Luis con cuenta) y una bibliotecaria.

    Returns:
        Espacio de nombres con el cliente HTTP, la app, cabeceras de cada cuenta, los ids y
        el canal de email en memoria (``correo``).
    """
    fijar_hoy(monkeypatch, HOY)
    motor = f.motor_sql()
    cifrador = CifradorArgon2(time_cost=1, memory_cost=1024, parallelism=1)
    uow = UnidadDeTrabajoSql(motor)
    bib = f.Biblioteca("Biblioteca del barrio", "Madrid", uow=uow)
    f.preparar_secciones(bib)
    quijote, alien = f.libro(isbn=f.ISBN_QUIJOTE), f.audiovisual("Alien", 1979, edad_minima=16)
    bib.agregar_obras(quijote, f.revista(), alien)
    bib.agregar_ejemplares(
        f.ejemplar(quijote, "QJ-0001", ubicacion="N CER qui"),
        f.ejemplar(quijote, "QJ-0002", ubicacion="N CER qui"),
        f.ejemplar(alien, "AL-0001", ubicacion="DVD SCO ali"),
    )
    ana, luis, eva = f.socio("Ana", "García López"), f.socio("Luis", "Martín Ruiz"), f.socio("Eva", "Sánchez Gil")
    for s in (ana, luis, eva):
        bib.registrar_socio(s)
    cuentas = ServicioCuentas(uow, cifrador)
    cuentas.crear_personal("marta@biblioteca.es", CLAVE)
    cuentas.crear_cuenta_socio(ana, CLAVE, "ana@ejemplo.es")
    cuentas.crear_cuenta_socio(luis, CLAVE, "luis@ejemplo.es")
    cuentas.crear_personal("rosa@biblioteca.es", CLAVE, Rol.ADMINISTRADOR, "Rosa Prieto")
    uow.cerrar()

    correo = CanalEnMemoria(Canal.EMAIL)  # Los emails que la API envía al momento (código de acceso, prueba).
    app = create_app(ajustes(), motor, canales={Canal.EMAIL: correo})
    app.state.cifrador = cifrador
    cliente = TestClient(app)

    def entrar(email: str, clave: str = CLAVE) -> dict[str, str]:
        respuesta = cliente.post("/api/v1/auth/token", data={"username": email, "password": clave})
        assert respuesta.status_code == 200, respuesta.text
        return {"Authorization": f"Bearer {respuesta.json()['access_token']}"}

    yield SimpleNamespace(
        cliente=cliente,
        app=app,
        motor=motor,
        entrar=entrar,
        correo=correo,
        marta=entrar("marta@biblioteca.es"),
        rosa=entrar("rosa@biblioteca.es"),
        ana=entrar("ana@ejemplo.es"),
        luis=entrar("luis@ejemplo.es"),
        id_quijote=quijote.id,
        id_alien=alien.id,
        id_ana=ana.id,
        id_luis=luis.id,
        id_eva=eva.id,
    )
    motor.dispose()
