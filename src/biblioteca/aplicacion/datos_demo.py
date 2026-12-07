"""Datos de ejemplo para ver la aplicación funcionando: catálogo, socios y movimientos.

Incluye unas secciones de ejemplo con plantas inventadas: cada biblioteca real da de alta
las suyas y las cambia en la pantalla Secciones. Las fechas se calculan desde "hoy", así que al cargarlos siempre hay un préstamo con
retraso, socios con multas, una copia apartada esperando a su socia y actividades (una ya
celebrada con asistencia y valoraciones, otra completa con lista de espera, una cancelada...).
No crea cuentas de acceso: las contraseñas solo las pone una persona.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from ..dominio.contacto import Contacto, Direccion
from ..dominio.ejemplares import Ejemplar, EstadoFisico
from ..dominio.errores import ReglaIncumplida
from ..dominio.identificadores import Documento
from ..dominio.obras import Audiovisual, Contribucion, FormatoAudiovisual, Libro, Obra, Revista, RolAutoria
from ..dominio.secciones import Seccion
from ..dominio.socios import Socio, Tutor
from ..dominio.temporadas import Reto, Ruta, TipoReto
from ..dominio.utilidades import ZONA_HORARIA, fecha_o_hoy, sumar_anios
from .actividades import ServicioActividades
from .servicio import Biblioteca
from .temporadas import ServicioTemporadas


@dataclass(frozen=True)
class ResumenDemo:
    """Qué se ha cargado."""

    secciones: int
    obras: int
    ejemplares: int
    socios: int
    prestamos_abiertos: int
    avisos: int
    actividades: int = 0
    temporadas: int = 0


def sembrar(
    biblioteca: Biblioteca,
    hoy: date | None = None,
    actividades: ServicioActividades | None = None,
    temporadas: ServicioTemporadas | None = None,
) -> ResumenDemo:
    """Carga los datos de ejemplo en una biblioteca vacía.

    Args:
        biblioteca: Biblioteca sin secciones, obras ni socios.
        hoy: Fecha de referencia. Por defecto, hoy en Madrid.
        actividades: Servicio de actividades sobre el mismo almacén, para programar las de
            ejemplo. None = sin actividades.
        temporadas: Servicio de temporadas sobre el mismo almacén, para la ruta del trimestre de
            hoy (se crea antes de los movimientos, así los retos avanzan solos). None = sin temporada.

    Returns:
        Resumen de lo cargado.

    Raises:
        ReglaIncumplida: Si la biblioteca ya tiene secciones, obras o socios (no se mezclan
            datos de ejemplo con datos reales).
    """
    h = fecha_o_hoy(hoy)
    if (
        biblioteca.pagina_obras(0, 1).total
        or biblioteca.pagina_socios(0, 1).total
        or biblioteca.secciones(incluir_retiradas=True)
    ):
        raise ReglaIncumplida(
            "La base de datos ya tiene secciones, obras o socios: los datos de ejemplo solo se cargan en una vacía"
        )
    hace = lambda dias: h - timedelta(days=dias)  # noqa: E731
    alta = hace(400)

    # (título, año, ISBN, autoría, páginas, editorial, materias, copias [(código, ubicación)])
    libros = [
        (
            "Don Quijote de la Mancha",
            1605,
            "978-84-376-0494-7",
            "Miguel de Cervantes",
            1376,
            "Cátedra",
            ["Novela", "Clásicos"],
            ["QJ-0001", "QJ-0002", "QJ-0003"],
            "N CER qui",
        ),
        (
            "Cien años de soledad",
            1967,
            "978-84-9759-220-8",
            "Gabriel García Márquez",
            471,
            "Debolsillo",
            ["Novela", "Realismo mágico"],
            ["CA-0001", "CA-0002"],
            "N GAR cie",
        ),
        (
            "La sombra del viento",
            2001,
            "978-84-08-01430-0",
            "Carlos Ruiz Zafón",
            576,
            "Planeta",
            ["Novela", "Misterio"],
            ["SV-0001", "SV-0002"],
            "N RUI som",
        ),
        (
            "La casa de los espíritus",
            1982,
            "978-84-01-50242-2",
            "Isabel Allende",
            512,
            "Plaza & Janés",
            ["Novela", "Realismo mágico"],
            ["CE-0001"],
            "N ALL cas",
        ),
        (
            "Rayuela",
            1963,
            "978-84-376-0447-3",
            "Julio Cortázar",
            736,
            "Cátedra",
            ["Novela", "Clásicos"],
            ["RA-0001"],
            "N COR ray",
        ),
        (
            "Fortunata y Jacinta",
            1887,
            "978-84-206-3301-5",
            "Benito Pérez Galdós",
            1104,
            "Alianza",
            ["Novela", "Clásicos"],
            ["FJ-0001"],
            "N PER for",
        ),
        (
            "Patria",
            2016,
            "978-84-9066-811-5",
            "Fernando Aramburu",
            648,
            "Tusquets",
            ["Novela", "Contemporánea"],
            ["PA-0001", "PA-0002"],
            "N ARA pat",
        ),
        (
            "El hobbit",
            1937,
            "978-84-450-1073-0",
            "J. R. R. Tolkien",
            320,
            "Minotauro",
            ["Fantasía", "Juvenil"],
            ["HO-0001", "HO-0002"],
            "J TOL hob",
        ),
        (
            "Harry Potter y la piedra filosofal",
            1997,
            "978-84-7888-445-2",
            "J. K. Rowling",
            256,
            "Salamandra",
            ["Fantasía", "Juvenil"],
            ["HP-0001", "HP-0002", "HP-0003"],
            "J ROW har",
        ),
        (
            "El principito",
            1943,
            "978-84-7888-710-1",
            "Antoine de Saint-Exupéry",
            96,
            "Salamandra",
            ["Infantil", "Clásicos"],
            ["PR-0001", "PR-0002"],
            "I SAI pri",
        ),
        (
            "Manolito Gafotas",
            1994,
            "978-84-9838-202-0",
            "Elvira Lindo",
            168,
            "Seix Barral",
            ["Infantil", "Humor"],
            ["MG-0001"],
            "I LIN man",
        ),
        (
            "Sapiens",
            2011,
            "978-84-9992-253-9",
            "Yuval Noah Harari",
            496,
            "Debate",
            ["Divulgación", "Historia"],
            ["SA-0001"],
            "9 HAR sap",
        ),
        (
            "Breve historia del tiempo",
            1988,
            "978-84-08-07183-9",
            "Stephen Hawking",
            248,
            "Crítica",
            ["Divulgación", "Ciencia"],
            ["BH-0001"],
            "5 HAW bre",
        ),
        (
            "El infinito en un junco",
            2019,
            "978-84-9759-359-5",
            "Irene Vallejo",
            452,
            "Siruela",
            ["Ensayo", "Historia"],
            ["IJ-0001", "IJ-0002"],
            "0 VAL inf",
        ),
    ]
    revistas = [
        ("Muy Interesante", "0378-5955", 412, "Zinet Media", ["Divulgación", "Ciencia"], "MI-0412", "R MUY 412"),
        ("National Geographic", "1138-1434", 61, "RBA", ["Divulgación", "Viajes"], "NG-0061", "R NAT 061"),
        ("Clío", "1576-5415", 278, "Prisma", ["Historia"], "CL-0278", "R CLI 278"),
    ]
    # (título, año, EAN, director, formato, minutos, edad mínima, materias, código, ubicación)
    peliculas = [
        (
            "Alien",
            1979,
            "8414533041652",
            "Ridley Scott",
            FormatoAudiovisual.BLURAY,
            117,
            16,
            ["Cine", "Ciencia ficción"],
            "AL-0001",
            "DVD SCO ali",
        ),
        (
            "Mar adentro",
            2004,
            "8414533042178",
            "Alejandro Amenábar",
            FormatoAudiovisual.DVD,
            125,
            12,
            ["Cine", "Drama"],
            "MA-0001",
            "DVD AME mar",
        ),
        (
            "El laberinto del fauno",
            2006,
            "8414533051194",
            "Guillermo del Toro",
            FormatoAudiovisual.DVD,
            119,
            16,
            ["Cine", "Fantasía"],
            "LF-0001",
            "DVD TOR lab",
        ),
    ]

    # (código, nombre, planta, lugar): ejemplo de una biblioteca pequeña con la CDU en la planta 1.
    secciones = {
        codigo: Seccion(codigo, nombre, planta, lugar, orden=i * 10)
        for i, (codigo, nombre, planta, lugar) in enumerate(
            (
                ("N", "Narrativa adultos", "Baja", "Junto a la entrada"),
                ("I", "Infantil", "Baja", "Sala infantil"),
                ("R", "Revistas", "Baja", "Sala de lectura"),
                ("J", "Juvenil", "1", "Ala este"),
                ("0", "Generalidades", "1", "Ala oeste"),
                ("5", "Ciencias", "1", "Ala oeste"),
                ("9", "Historia y geografía", "1", "Ala oeste"),
                ("DVD", "Cine", "1", "Mediateca"),
            )
        )
    }
    biblioteca.agregar_secciones(*secciones.values())

    def copia(codigo: str, obra, ubicacion: str) -> Ejemplar:
        seccion, signatura = ubicacion.split(" ", 1)
        return Ejemplar(codigo, obra, secciones[seccion], signatura, fecha_alta=alta)

    obras, copias = [], []
    for titulo, anio, isbn, autor, paginas, editorial, materias, codigos, ubicacion in libros:
        obra: Obra = Libro(
            titulo,
            anio,
            isbn,
            paginas=paginas,
            editorial=editorial,
            contribuciones=[Contribucion(autor)],
            materias=materias,
        )
        obras.append(obra)
        copias += [copia(codigo, obra, ubicacion) for codigo in codigos]
    for titulo, issn, numero, editorial, materias, codigo, ubicacion in revistas:
        obra = Revista(titulo, issn, numero, h.replace(day=1), editorial=editorial, materias=materias)
        obras.append(obra)
        copias.append(copia(codigo, obra, ubicacion))
    for titulo, anio, ean, director, formato, minutos, edad, materias, codigo, ubicacion in peliculas:
        obra = Audiovisual(
            titulo,
            anio,
            ean,
            formato=formato,
            duracion_min=minutos,
            edad_minima=edad,
            contribuciones=[Contribucion(director, RolAutoria.DIRECTOR)],
            materias=materias,
        )
        obras.append(obra)
        copias.append(copia(codigo, obra, ubicacion))
    biblioteca.agregar_obras(*obras)
    c = {e.codigo_barras: e for e in copias}
    # Casos especiales: una copia desgastada y una de consulta en sala con valor propio.
    c["QJ-0002"].estado_fisico = EstadoFisico.DESGASTADO
    c["QJ-0003"].solo_sala = True
    c["QJ-0003"].valor_reposicion = Decimal("45")
    biblioteca.agregar_ejemplares(*copias)
    alien = c["AL-0001"].obra

    sede = Direccion("Calle Mayor", "1", "28013", "Madrid", "Madrid")

    def socio(
        nombre: str,
        apellidos: str,
        documento: str,
        nacimiento: date,
        telefono: str | None = None,
        anios: int = 0,
        tutor: Tutor | None = None,
    ) -> Socio:
        # `anios` de antigüedad para el plan de fidelidad; el carnet, renovado y al día.
        nuevo = Socio(
            nombre,
            apellidos,
            documento,
            nacimiento,
            Contacto(f"{nombre.lower()}@ejemplo.es", telefono, sede),
            fecha_alta=sumar_anios(alta, -anios),
            caducidad_carnet=sumar_anios(alta, Socio.ANIOS_VALIDEZ_CARNET),
            tutor=tutor,
        )
        biblioteca.registrar_socio(nuevo)
        return nuevo

    ana = socio("Ana", "García López", "12345678Z", date(1990, 5, 14), "600111222", anios=7)  # Lector habitual.
    luis = socio("Luis", "Martín Ruiz", "X1234567L", date(1958, 3, 2), anios=18)  # Gran lector.
    eva = socio("Eva", "Sánchez Gil", "00000023T", date(2001, 9, 30), "600333444")
    # Menor de 14: sus avisos van a su madre (art. 7 LOPDGDD).
    leo = socio(
        "Leo",
        "Pérez Gil",
        "10000000Z",
        date(2013, 11, 20),
        tutor=Tutor("Marta Gil Romero", Documento("20000000M"), "Madre", Contacto("marta@ejemplo.es", "600777888")),
    )
    carmen = socio("Carmen", "Ortega Díaz", "Y2345678Z", date(1949, 7, 8), "600555666", anios=30)  # 20 cuentan: 500.
    socio("Pablo", "Ruiz Gil", "11111111H", date(1985, 2, 1))

    if temporadas is not None:
        _temporada(temporadas, h)
    # Eva devolvió tarde La sombra del viento: debe la multa.
    biblioteca.prestar(eva, c["SV-0001"], hace(50))
    biblioteca.devolver(c["SV-0001"], hace(14))
    # Luis tiene El Quijote con retraso (libro: 21 días de plazo).
    biblioteca.prestar(luis, c["QJ-0002"], hace(28))
    # Alien: Eva se apunta mientras lo tiene Luis; al volver le toca y se le aparta (hoy es su último día).
    biblioteca.prestar(luis, c["AL-0001"], hace(9))
    biblioteca.reservar(eva, alien, hace(8))
    biblioteca.devolver(c["AL-0001"], hace(2))
    # Préstamos en plazo.
    biblioteca.prestar(ana, c["CA-0001"], hace(5))
    biblioteca.prestar(leo, c["PR-0001"], hace(1))

    programadas = _actividades(actividades, h, ana, luis, carmen) if actividades is not None else 0
    return ResumenDemo(
        secciones=len(secciones),
        obras=len(obras),
        ejemplares=len(c),
        socios=6,
        prestamos_abiertos=len(biblioteca.prestamos_activos),
        avisos=len(biblioteca.avisos),
        actividades=programadas,
        temporadas=0 if temporadas is None else 1,
    )


def _actividades(servicio: ServicioActividades, hoy: date, ana: Socio, luis: Socio, carmen: Socio) -> int:
    """Programa las actividades de ejemplo alrededor de hoy. Devuelve cuántas."""

    def a_las(dias: int, hora: int, minuto: int = 0) -> datetime:
        return datetime.combine(hoy + timedelta(days=dias), time(hora, minuto), ZONA_HORARIA)

    # Ya celebrada: Ana y Luis vinieron (suman sus puntos) y la valoraron.
    tertulia = servicio.crear(
        "Tertulia: La sombra del viento",
        "Club de lectura",
        a_las(-7, 18),
        a_las(-7, 19, 30),
        "Sala polivalente",
        aforo=12,
        descripcion="Comentamos la novela de Carlos Ruiz Zafón.",
    )
    for socio in (ana, luis):
        servicio.inscribir(tertulia, socio, a_las(-12, 10))
        servicio.marcar_asistencia(tertulia, socio, True, a_las(-7, 18, 5))
    servicio.valorar(tertulia, ana, 5, "Muy buen ambiente; repetiré.", a_las(-6, 11))
    servicio.valorar(tertulia, luis, 4, None, a_las(-6, 12))
    # Completa: Carmen espera plaza.
    club = servicio.crear(
        "Club de lectura: Nada",
        "Club de lectura",
        a_las(4, 18),
        a_las(4, 19, 30),
        "Sala polivalente",
        aforo=2,
        descripcion="Primera novela de Carmen Laforet, Premio Nadal 1944.",
        accesibilidad="Sala accesible en silla de ruedas.",
    )
    for socio in (ana, luis, carmen):
        servicio.inscribir(club, socio, a_las(0, 9) - timedelta(days=1))
    servicio.crear(
        "Cuentacuentos: el bosque",
        "Infantil",
        a_las(6, 17, 30),
        a_las(6, 18, 15),
        "Sala infantil",
        publico="Familias con niños de 4 a 8 años",
        aforo=20,
        puntos_asistencia=10,
    )
    servicio.crear(
        "Charla: cómo buscar en el catálogo",
        "Formación",
        a_las(10, 12),
        a_las(10, 13),
        "Salón de actos",
        con_inscripcion=False,
        publico="Adultos",
    )
    servicio.cancelar(
        servicio.crear("Taller de encuadernación", "Taller", a_las(3, 17), a_las(3, 19), "Aula 2", aforo=8),
        "La monitora no puede venir; lo repetiremos el mes que viene.",
        a_las(0, 8) - timedelta(days=1),
    )
    return 5


ESTACIONES = ("invierno", "primavera", "verano", "otoño")


def _temporada(servicio: ServicioTemporadas, hoy: date) -> None:
    """Programa la ruta del trimestre natural de hoy: una general y otra corta para menores de 12."""
    trimestre = (hoy.month - 1) // 3
    inicio = date(hoy.year, trimestre * 3 + 1, 1)
    fin = (date(hoy.year + 1, 1, 1) if trimestre == 3 else date(hoy.year, trimestre * 3 + 4, 1)) - timedelta(days=1)
    actividad = Reto("Ven a una actividad", TipoReto.ASISTENCIAS)
    general = Ruta(
        "Ruta general",
        (
            Reto("Descubre un tema nuevo", TipoReto.MATERIA_NUEVA),
            Reto("Prueba otro formato", TipoReto.TIPO_OBRA, parametro="revista"),
            actividad,
            Reto("Cuéntanos qué te pareció", TipoReto.VALORACIONES),
            Reto("Un clásico", TipoReto.OBRA_ANTERIOR, parametro="1950"),
            Reto("Todo a tiempo", TipoReto.DEVOLUCIONES_A_TIEMPO, 3),
        ),
        edad_minima=12,
    )
    infantil = Ruta(
        "Ruta infantil",
        (
            actividad,
            Reto("Una película", TipoReto.TIPO_OBRA, parametro="audiovisual"),
            Reto("Todo a tiempo", TipoReto.DEVOLUCIONES_A_TIEMPO, 2),
        ),
        edad_maxima=11,
    )
    servicio.crear(f"Ruta lectora de {ESTACIONES[trimestre]} {hoy.year}", inicio, fin, [infantil, general])
