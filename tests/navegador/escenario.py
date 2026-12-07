"""Datos de ejemplo para ver la interfaz con vida: obras, copias, socios y operaciones.

Se usan en la prueba de humo del navegador y para sacar capturas. Las fechas son
anteriores a HOY (10/03/2026) para que haya un préstamo con retraso, deudas y una
copia apartada.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import Engine

import fabricas as f
from biblioteca import Biblioteca, Contribucion, FormatoAudiovisual, RolAutoria, Seccion
from biblioteca.aplicacion.cuentas import ServicioCuentas
from biblioteca.aplicacion.importacion import FichaImportada
from biblioteca.dominio.cuentas import Rol
from biblioteca.infraestructura.sql import UnidadDeTrabajoSql

EMAIL_PERSONAL = "marta@biblioteca.es"
ISBN_EN_FUENTE = "9788423345670"  # El único libro que tiene la fuente en línea de las pruebas.


class ConsultaFija:
    """Fuente en línea de las pruebas de interfaz: conoce un solo libro (y no trae el idioma, como Open Library)."""

    nombre = "Fuente de prueba"

    def buscar(self, isbn: str) -> FichaImportada | None:
        if isbn != ISBN_EN_FUENTE:
            return None
        return FichaImportada(
            origen="prueba:1",
            titulo="El camino",
            anio=1950,
            isbn=isbn,
            paginas=240,
            editorial="Destino",
            contribuciones=(("Delibes, Miguel", RolAutoria.AUTOR),),
            materias=("Novela", "Infancia"),
        )


def cargar(motor: Engine, cifrador, clave: str) -> None:
    """Llena la base de datos con el escenario de ejemplo.

    Args:
        motor: Motor con el esquema ya creado.
        cifrador: Cifrador de contraseñas para las cuentas.
        clave: Contraseña de todas las cuentas.
    """
    uow = UnidadDeTrabajoSql(motor)
    bib = Biblioteca("Biblioteca del barrio", "Madrid", uow=uow)
    secciones = [
        Seccion("N", "Narrativa adultos", "Baja", "Junto a la entrada"),
        Seccion("I", "Infantil", "Baja", "Sala infantil", 10),
        Seccion("R", "Revistas", "Baja", orden=20),
        Seccion("9", "Historia y geografía", "1", "Ala oeste", 30),
        Seccion("DVD", "Cine", "1", "Mediateca", 40),
    ]
    bib.agregar_secciones(*secciones)
    f.SECCIONES.clear()
    f.SECCIONES.update({s.codigo: s for s in secciones})  # Las que usa f.ejemplar(ubicacion=...).

    autor = lambda nombre: [Contribucion(nombre)]  # noqa: E731
    quijote = f.libro(isbn=f.ISBN_QUIJOTE)
    cien = f.libro(
        "Cien años de soledad",
        1967,
        contribuciones=autor("Gabriel García Márquez"),
        editorial="Sudamericana",
        materias=["Novela", "Realismo mágico"],
        paginas=471,
    )
    sombra = f.libro(
        "La sombra del viento",
        2001,
        contribuciones=autor("Carlos Ruiz Zafón"),
        editorial="Planeta",
        materias=["Novela", "Misterio"],
        paginas=576,
    )
    principito = f.libro(
        "El principito",
        1943,
        contribuciones=autor("Antoine de Saint-Exupéry"),
        editorial="Salamandra",
        materias=["Infantil", "Clásicos"],
        paginas=96,
    )
    sapiens = f.libro(
        "Sapiens",
        2011,
        subtitulo="De animales a dioses",
        contribuciones=autor("Yuval Noah Harari"),
        editorial="Debate",
        materias=["Divulgación", "Historia"],
        paginas=496,
    )
    muy = f.revista(fecha=date(2026, 3, 1), materias=["Divulgación", "Ciencia"])
    alien = f.audiovisual(
        "Alien",
        1979,
        edad_minima=16,
        formato=FormatoAudiovisual.BLURAY,
        duracion_min=117,
        contribuciones=[Contribucion("Ridley Scott", RolAutoria.DIRECTOR)],
        materias=["Cine", "Ciencia ficción"],
    )
    bib.agregar_obras(quijote, cien, sombra, principito, sapiens, muy, alien)

    copias = {
        "QJ-0001": (quijote, "N CER qui", {}),
        "QJ-0002": (quijote, "N CER qui", {}),
        "QJ-0003": (quijote, "N CER qui", {"solo_sala": True}),
        "CA-0001": (cien, "N GAR cie", {}),
        "SV-0001": (sombra, "N RUI som", {}),
        "SV-0002": (sombra, "N RUI som", {}),
        "PR-0001": (principito, "I SAI pri", {}),
        "SA-0001": (sapiens, "9 HAR sap", {}),
        "MI-0412": (muy, "R MUY 412", {}),
        "AL-0001": (alien, "DVD SCO ali", {}),
    }
    ejemplares = {c: f.ejemplar(obra, c, ubicacion=u, **extra) for c, (obra, u, extra) in copias.items()}
    bib.agregar_ejemplares(*ejemplares.values())

    # Antigüedad para el plan de fidelidad: Ana, 3 años (75 puntos); Luis, 18 (450: Gran lector).
    ana = f.socio("Ana", "García López", documento="12345678Z", fecha_alta=date(2023, 3, 1))
    luis = f.socio(
        "Luis",
        "Martín Ruiz",
        date(1958, 3, 2),
        documento="X1234567L",
        fecha_alta=date(2008, 1, 15),
        caducidad_carnet=date(2030, 1, 15),
    )
    eva = f.socio("Eva", "Sánchez Gil", date(2001, 9, 30), documento="00000023T")
    leo = f.socio("Leo", "Pérez Gil", date(2013, 11, 20), documento="10000000Z")
    for s in (ana, luis, eva, leo):
        bib.registrar_socio(s)

    bib.prestar(eva, ejemplares["SV-0001"], date(2026, 1, 20))
    bib.devolver(ejemplares["SV-0001"], date(2026, 2, 25))  # Con retraso: Eva queda debiendo la multa.
    bib.prestar(luis, ejemplares["QJ-0002"], date(2026, 2, 10))  # Vence antes de hoy: con retraso.
    bib.prestar(luis, ejemplares["AL-0001"], date(2026, 3, 1))
    bib.reservar(eva, alien, date(2026, 3, 2))
    bib.devolver(ejemplares["AL-0001"], date(2026, 3, 8))  # Le toca a Eva: se le aparta (hasta el 10/03).
    bib.prestar(ana, ejemplares["SV-0002"], date(2026, 2, 1))
    bib.devolver(ejemplares["SV-0002"], date(2026, 2, 10))  # A tiempo: +10 puntos para Ana.
    bib.prestar(ana, ejemplares["CA-0001"], date(2026, 3, 5))
    bib.prestar(leo, ejemplares["PR-0001"], date(2026, 3, 9))

    cuentas = ServicioCuentas(uow, cifrador)
    cuentas.crear_personal(EMAIL_PERSONAL, clave, Rol.ADMINISTRADOR, "Marta Gil")
    cuentas.crear_cuenta_socio(ana, clave, "ana@ejemplo.es")
    uow.cerrar()
