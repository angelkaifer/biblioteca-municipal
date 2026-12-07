"""Fábricas de objetos de prueba con datos válidos por defecto.

Cada prueba cambia solo el dato que le interesa: así se lee qué se está probando.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from datetime import date
from itertools import count
from pathlib import Path

from sqlalchemy import Engine, make_url, text
from sqlalchemy.pool import StaticPool

from biblioteca import (
    Audiovisual,
    Biblioteca,
    Contacto,
    Contribucion,
    Direccion,
    Ejemplar,
    FormatoAudiovisual,
    Libro,
    Revista,
    RolAutoria,
    Seccion,
    Socio,
    TipoSocio,
    Tutor,
    UnidadDeTrabajoEnMemoria,
)
from biblioteca.dominio.utilidades import anios_cumplidos, hoy
from biblioteca.infraestructura.sql import UnidadDeTrabajoSql, crear_motor
from biblioteca.infraestructura.sql.tablas import metadata

_dnis = count(10000000)
_codigos = count(1)
_isbns = count(1)
LETRAS_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"

ISBN_QUIJOTE = "978-84-376-0494-7"
ISSN_VALIDO = "0378-5955"
EAN_VALIDO = "8414533041652"


def dni(numero: int | None = None) -> str:
    """Genera un DNI con la letra correcta.

    Args:
        numero: Número del DNI. Por defecto, uno nuevo en cada llamada.

    Returns:
        DNI de 8 cifras y letra.
    """
    numero = next(_dnis) if numero is None else numero
    return f"{numero:08d}{LETRAS_DNI[numero % 23]}"


def nuevo_isbn() -> str:
    """Genera un ISBN-13 válido y distinto en cada llamada (979 + contador + control).

    Returns:
        El ISBN.
    """
    doce = f"979{next(_isbns):09d}"
    suma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(doce))
    return doce + str((10 - suma % 10) % 10)


def direccion() -> Direccion:
    """Crea una dirección válida.

    Returns:
        Dirección en Madrid.
    """
    return Direccion("Calle Mayor", "1", "28013", "Madrid", "Madrid")


def contacto(email: str = "socio@ejemplo.es") -> Contacto:
    """Crea un contacto válido con teléfono y dirección.

    Args:
        email: Email del contacto.

    Returns:
        El contacto.
    """
    return Contacto(email, "600 000 000", direccion())


def libro(titulo: str = "Don Quijote de la Mancha", anio: int = 1605, **extra) -> Libro:
    """Crea un libro válido (por defecto, El Quijote) con un ISBN nuevo en cada llamada.

    Args:
        titulo: Título.
        anio: Año.
        **extra: Datos que sustituyen a los de por defecto (isbn, paginas...).

    Returns:
        El libro.
    """
    datos = {
        "isbn": nuevo_isbn(),
        "paginas": 1376,
        "contribuciones": [Contribucion("Miguel de Cervantes")],
        "editorial": "Cátedra",
        "materias": ["Novela", "Clásicos"],
    }
    datos.update(extra)
    isbn = datos.pop("isbn")
    return Libro(titulo, anio, isbn, **datos)


def revista(titulo: str = "Muy Interesante", fecha: date = date(2026, 3, 1), **extra) -> Revista:
    """Crea una revista válida.

    Args:
        titulo: Título.
        fecha: Fecha de publicación.
        **extra: Datos que sustituyen a los de por defecto (issn, numero...).

    Returns:
        La revista.
    """
    return Revista(titulo, extra.pop("issn", ISSN_VALIDO), extra.pop("numero", 412), fecha, **extra)


def audiovisual(titulo: str = "Matrix", anio: int = 1999, edad_minima: int = 0, **extra) -> Audiovisual:
    """Crea una película válida en DVD.

    Args:
        titulo: Título.
        anio: Año.
        edad_minima: Calificación por edades.
        **extra: Datos que sustituyen a los de por defecto (ean, formato...).

    Returns:
        La obra audiovisual.
    """
    datos = {
        "formato": FormatoAudiovisual.DVD,
        "duracion_min": 136,
        "contribuciones": [Contribucion("Lana Wachowski", RolAutoria.DIRECTOR)],
    }
    datos.update(extra)
    return Audiovisual(titulo, anio, datos.pop("ean", EAN_VALIDO), edad_minima=edad_minima, **datos)


SECCIONES_DE_PRUEBA = (("N", "Narrativa", "Baja"), ("R", "Revistas", "Baja"), ("DVD", "Cine", "1"))
SECCIONES: dict[str, Seccion] = {}  # Las de la última biblioteca preparada (ver preparar_secciones).


def secciones() -> dict[str, Seccion]:
    """Crea las secciones de prueba: N (Narrativa), R (Revistas) y DVD (Cine), activas.

    Returns:
        Código -> sección nueva.
    """
    return {
        codigo: Seccion(codigo, nombre, planta, orden=i)
        for i, (codigo, nombre, planta) in enumerate(SECCIONES_DE_PRUEBA)
    }


def preparar_secciones(destino) -> dict[str, Seccion]:
    """Da de alta las secciones de prueba y las deja como las actuales de `ejemplar`.

    Args:
        destino: Biblioteca o unidad de trabajo sin secciones.

    Returns:
        Código -> sección dada de alta.
    """
    SECCIONES.clear()
    SECCIONES.update(secciones())
    if isinstance(destino, Biblioteca):
        destino.agregar_secciones(*SECCIONES.values())
    else:
        with destino:
            for seccion in SECCIONES.values():
                destino.secciones.agregar(seccion)
    return dict(SECCIONES)


def ejemplar(obra, codigo: str | None = None, **extra) -> Ejemplar:
    """Crea una copia de una obra.

    Args:
        obra: Obra de la que es copia.
        codigo: Código de barras. Por defecto, uno nuevo en cada llamada.
        **extra: ``ubicacion="N CER qui"`` (código de una sección de prueba y signatura;
            por defecto "N XXX xxx") o ``seccion`` y ``signatura``, y el resto de datos
            opcionales del Ejemplar.

    Returns:
        La copia.
    """
    codigo = codigo or f"EJ-{next(_codigos):04d}"
    seccion_codigo, signatura = extra.pop("ubicacion", "N XXX xxx").split(" ", 1)
    if not SECCIONES:
        SECCIONES.update(secciones())  # Pruebas sin biblioteca: secciones sueltas.
    seccion = extra.pop("seccion", None) or SECCIONES[seccion_codigo]
    return Ejemplar(codigo, obra, seccion, extra.pop("signatura", signatura), **extra)


def socio(nombre: str = "Ana", apellidos: str = "García López", nacimiento: date = date(1990, 5, 14), **extra) -> Socio:
    """Crea un socio adulto válido con un DNI nuevo.

    Args:
        nombre: Nombre.
        apellidos: Apellidos.
        nacimiento: Fecha de nacimiento.
        **extra: Documento, contacto y resto de datos opcionales del Socio.

    Returns:
        El socio.
    """
    documento = extra.pop("documento", None) or dni()
    if "tutor" not in extra and TipoSocio.para_edad(anios_cumplidos(nacimiento, hoy())) is TipoSocio.INFANTIL:
        extra["tutor"] = tutor()  # Un menor de 14 no se inscribe sin tutor.
    return Socio(nombre, apellidos, documento, nacimiento, extra.pop("contacto", contacto()), **extra)


def tutor(nombre: str = "Marta Gil Romero", relacion: str = "Madre", email: str | None = "tutora@ejemplo.es") -> Tutor:
    """Crea el tutor de un menor con un DNI nuevo.

    Args:
        nombre: Nombre y apellidos.
        relacion: Relación con el menor.
        email: Email para los avisos del menor, o None (sin contacto propio).

    Returns:
        El tutor.
    """
    return Tutor(nombre, dni(), relacion, None if email is None else Contacto(email, "600999000"))


ALMACEN = "memoria"  # Lo cambia la opción de pytest --almacen (ver conftest.py).
VARIABLE_POSTGRES = "BIBLIOTECA_PRUEBAS_POSTGRES"
_al_terminar: list[Callable[[], None]] = []  # Limpiezas pendientes (esquemas de Postgres); ver conftest.py.


def biblioteca() -> Biblioteca:
    """Crea una biblioteca con las secciones de prueba y el almacén elegido (memoria por defecto).

    Returns:
        La biblioteca.
    """
    uow = UnidadDeTrabajoEnMemoria() if ALMACEN == "memoria" else uow_sql()
    bib = Biblioteca("Biblioteca del barrio", "Madrid", direccion(), uow=uow)
    preparar_secciones(bib)
    return bib


def usa_postgres() -> bool:
    """Indica si las pruebas de base de datos van contra Postgres (``--almacen postgres``).

    Returns:
        True con Postgres; False con SQLite (también cuando el almacén elegido es memoria).
    """
    return ALMACEN == "postgres"


def url_vacia(carpeta: Path) -> str:
    """URL de una base de datos vacía y propia de la prueba, sin esquema creado.

    - SQLite: un fichero dentro de ``carpeta``.
    - Postgres: un esquema nuevo (``search_path``) en la base de BIBLIOTECA_PRUEBAS_POSTGRES,
      que se borra al terminar la prueba. Así las pruebas no se pisan aunque compartan servidor.

    Args:
        carpeta: Carpeta temporal de la prueba (tmp_path).

    Returns:
        La URL de conexión.
    """
    if not usa_postgres():
        return f"sqlite:///{carpeta / 'biblioteca.db'}"
    return _url_esquema_postgres()


def motor_sql() -> Engine:
    """Crea un motor sobre una base vacía con el esquema de tablas.py ya creado.

    SQLite: en memoria con StaticPool, para que todas las conexiones (también las de otros
    hilos, como los endpoints de la API) compartan la misma base. Postgres: un esquema propio.

    Returns:
        El motor.
    """
    if usa_postgres():
        motor = crear_motor(_url_esquema_postgres())
        _al_terminar.append(motor.dispose)
    else:
        motor = crear_motor("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    metadata.create_all(motor)
    return motor


def uow_sql() -> UnidadDeTrabajoSql:
    """Crea una unidad de trabajo sobre una base vacía con el esquema creado (ver motor_sql).

    Returns:
        La unidad de trabajo.
    """
    uow = UnidadDeTrabajoSql(motor_sql())
    _al_terminar.append(uow.cerrar)
    return uow


def _url_esquema_postgres() -> str:
    """Crea un esquema vacío en el Postgres de pruebas y devuelve la URL que trabaja en él.

    Returns:
        URL con ``options=-csearch_path=<esquema>``.

    Raises:
        RuntimeError: Si BIBLIOTECA_PRUEBAS_POSTGRES no está definida.
    """
    base = os.environ.get(VARIABLE_POSTGRES)
    if not base:
        raise RuntimeError(
            f"--almacen postgres necesita {VARIABLE_POSTGRES} "
            "(p. ej. postgresql+psycopg://usuario:clave@localhost:5432/biblioteca_pruebas)"
        )
    esquema = f"prueba_{uuid.uuid4().hex[:12]}"
    administrador = crear_motor(base)
    with administrador.begin() as conexion:
        conexion.exec_driver_sql(f"CREATE SCHEMA {esquema}")

    def borrar() -> None:
        # Una unidad de trabajo que la prueba no cerró retiene su conexión (y sus bloqueos):
        # se cortan por application_name, que identifica las conexiones de este esquema.
        with administrador.begin() as c:
            c.execute(
                text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = :e"),
                {"e": esquema},
            )
            c.exec_driver_sql(f"DROP SCHEMA {esquema} CASCADE")
        administrador.dispose()

    _al_terminar.append(borrar)
    url = make_url(base).update_query_dict({"options": f"-csearch_path={esquema}", "application_name": esquema})
    return url.render_as_string(hide_password=False)


def limpiar() -> None:
    """Ejecuta las limpiezas pendientes en orden inverso (primero cierra motores, luego borra esquemas)."""
    while _al_terminar:
        _al_terminar.pop()()


class CifradorFalso:
    """Cifrador instantáneo para probar reglas de cuentas sin el coste de argon2."""

    def cifrar(self, contrasena: str) -> str:
        """Hash de mentira: reconocible y distinto de la contraseña."""
        return "falso$" + contrasena[::-1]

    def verificar(self, contrasena: str, hash_guardado: str) -> bool:
        """Compara con el hash de mentira."""
        return hash_guardado == self.cifrar(contrasena)
