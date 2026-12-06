"""Fábricas de objetos de prueba con datos válidos por defecto.

Cada prueba cambia solo el dato que le interesa: así se lee qué se está probando.
"""

from __future__ import annotations

from datetime import date
from itertools import count

from sqlalchemy import Engine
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
    UnidadDeTrabajoEnMemoria,
)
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
    datos = {"isbn": nuevo_isbn(), "paginas": 1376, "contribuciones": [Contribucion("Miguel de Cervantes")],
             "editorial": "Cátedra", "materias": ["Novela", "Clásicos"]}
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
    datos = {"formato": FormatoAudiovisual.DVD, "duracion_min": 136,
             "contribuciones": [Contribucion("Lana Wachowski", RolAutoria.DIRECTOR)]}
    datos.update(extra)
    return Audiovisual(titulo, anio, datos.pop("ean", EAN_VALIDO), edad_minima=edad_minima, **datos)


SECCIONES_DE_PRUEBA = (("N", "Narrativa", "Baja"), ("R", "Revistas", "Baja"), ("DVD", "Cine", "1"))
SECCIONES: dict[str, Seccion] = {}  # Las de la última biblioteca preparada (ver preparar_secciones).


def secciones() -> dict[str, Seccion]:
    """Crea las secciones de prueba: N (Narrativa), R (Revistas) y DVD (Cine), activas.

    Returns:
        Código -> sección nueva.
    """
    return {codigo: Seccion(codigo, nombre, planta, orden=i) for i, (codigo, nombre, planta)
            in enumerate(SECCIONES_DE_PRUEBA)}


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


def socio(nombre: str = "Ana", apellidos: str = "García López", nacimiento: date = date(1990, 5, 14),
          **extra) -> Socio:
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
    return Socio(nombre, apellidos, documento, nacimiento, extra.pop("contacto", contacto()), **extra)


ALMACEN = "memoria"  # Lo cambia la opción de pytest --almacen (ver conftest.py).


def biblioteca() -> Biblioteca:
    """Crea una biblioteca con las secciones de prueba y el almacén elegido (memoria por defecto).

    Returns:
        La biblioteca.
    """
    uow = UnidadDeTrabajoEnMemoria() if ALMACEN == "memoria" else uow_sqlite()
    bib = Biblioteca("Biblioteca del barrio", "Madrid", direccion(), uow=uow)
    preparar_secciones(bib)
    return bib


def motor_sqlite() -> Engine:
    """Crea una base SQLite en memoria con el esquema creado.

    StaticPool: todas las conexiones (también las de otros hilos) comparten la misma base.

    Returns:
        El motor.
    """
    motor = crear_motor("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    metadata.create_all(motor)
    return motor


def uow_sqlite() -> UnidadDeTrabajoSql:
    """Crea una unidad de trabajo sobre una base SQLite en memoria con el esquema creado.

    Returns:
        La unidad de trabajo.
    """
    return UnidadDeTrabajoSql(motor_sqlite())


class CifradorFalso:
    """Cifrador instantáneo para probar reglas de cuentas sin el coste de argon2."""

    def cifrar(self, contrasena: str) -> str:
        """Hash de mentira: reconocible y distinto de la contraseña."""
        return "falso$" + contrasena[::-1]

    def verificar(self, contrasena: str, hash_guardado: str) -> bool:
        """Compara con el hash de mentira."""
        return hash_guardado == self.cifrar(contrasena)
