"""Demo de la biblioteca sobre una base de datos SQLite real, creada con las migraciones.

Única capa que imprime: el paquete solo devuelve datos y texto.

Ejecutar desde esta carpeta:
    python main.py              # base de datos temporal: no deja nada en disco
    python main.py demo.db      # guarda la base de datos en demo.db para abrirla después
"""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config

from biblioteca import (
    Audiovisual,
    Biblioteca,
    Contacto,
    Contribucion,
    Direccion,
    Ejemplar,
    EstadoFisico,
    FormatoAudiovisual,
    Libro,
    Revista,
    RolAutoria,
    Seccion,
    Socio,
    Tutor,
    formatear_euros,
)
from biblioteca.aplicacion.puertos import UnidadDeTrabajo
from biblioteca.infraestructura.sql import UnidadDeTrabajoSql, crear_motor

RAIZ = Path(__file__).resolve().parent


def preparar_base_de_datos(url: str) -> None:
    """Crea o pone al día el esquema aplicando las migraciones de Alembic.

    Args:
        url: URL de la base de datos.
    """
    config = Config(str(RAIZ / "alembic.ini"))
    config.set_main_option("script_location", str(RAIZ / "migraciones"))
    # configparser trata "%" como interpolación: una contraseña con caracteres codificados (%40...) rompería.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configurar_logs"] = False
    command.upgrade(config, "head")


def crear_biblioteca(uow: UnidadDeTrabajo) -> tuple[Biblioteca, dict]:
    """Crea una biblioteca de ejemplo con 3 obras, 5 ejemplares y 4 socios.

    Args:
        uow: Almacén donde se guarda.

    Returns:
        La biblioteca y un diccionario con sus objetos por nombre corto
        ("qj1", "ana", "quijote"...) para usarlos en la demo.
    """
    sede = Direccion("Calle Mayor", "1", "28013", "Madrid", "Madrid")
    biblioteca = Biblioteca("Biblioteca del barrio", "Madrid", sede, uow=uow)

    quijote = Libro(
        "Don Quijote de la Mancha", 1605, "978-84-376-0494-7", paginas=1376, editorial="Cátedra",
        contribuciones=[Contribucion("Miguel de Cervantes")], materias=["Novela", "Clásicos"],
    )
    muy = Revista("Muy Interesante", "0378-5955", 412, date(2025, 12, 1), materias=["Divulgación"])
    alien = Audiovisual(
        "Alien", 1979, "8414533041652", formato=FormatoAudiovisual.BLURAY, duracion_min=117,
        edad_minima=16, contribuciones=[Contribucion("Ridley Scott", RolAutoria.DIRECTOR)],
    )
    biblioteca.agregar_obras(quijote, muy, alien)

    narrativa = Seccion("N", "Narrativa adultos", "Baja", "Junto a la entrada")
    revistas = Seccion("R", "Revistas", "Baja", "Sala de lectura", orden=10)
    cine = Seccion("DVD", "Cine", "1", orden=20)
    biblioteca.agregar_secciones(narrativa, revistas, cine)

    ejemplares = {
        "qj1": Ejemplar("QJ-0001", quijote, narrativa, "CER qui"),
        "qj2": Ejemplar("QJ-0002", quijote, narrativa, "CER qui", estado_fisico=EstadoFisico.DESGASTADO),
        "qj3": Ejemplar("QJ-0003", quijote, narrativa, "CER qui", solo_sala=True, valor_reposicion=Decimal("45")),
        "muy": Ejemplar("MI-0412", muy, revistas, "MUY 412"),
        "alien": Ejemplar("AL-0001", alien, cine, "SCO ali"),
    }
    biblioteca.agregar_ejemplares(*ejemplares.values())

    def socio(nombre: str, apellidos: str, dni: str, nacimiento: date, tutor: Tutor | None = None) -> Socio:
        """Crea y registra un socio con email nombre@ejemplo.es.

        Args:
            nombre: Nombre.
            apellidos: Apellidos.
            dni: DNI o NIE.
            nacimiento: Fecha de nacimiento.
            tutor: Madre, padre o tutor legal (obligatorio con menos de 14 años).

        Returns:
            El socio registrado.
        """
        email = f"{nombre.lower()}@ejemplo.es"
        nuevo = Socio(nombre, apellidos, dni, nacimiento, Contacto(email), fecha_alta=date(2025, 1, 1), tutor=tutor)
        biblioteca.registrar_socio(nuevo)
        return nuevo

    personas = {
        "ana": socio("Ana", "García López", "12345678Z", date(1990, 5, 14)),
        "luis": socio("Luis", "Martín Ruiz", "X1234567L", date(1958, 3, 2)),
        "eva": socio("Eva", "Sánchez Gil", "00000023T", date(2001, 9, 30)),
        "leo": socio("Leo", "Pérez Gil", "10000000Z", date(2013, 11, 20),
                     Tutor("Marta Gil Romero", "20000000M", "Madre", Contacto("marta@ejemplo.es"))),
    }
    return biblioteca, {**ejemplares, **personas, "quijote": quijote}


def main(ruta: str | None = None) -> None:
    """Ejecuta la demo sobre SQLite y comprueba que los datos quedan guardados.

    Args:
        ruta: Fichero donde guardar la base de datos. Sin ruta se usa uno temporal.

    Raises:
        SystemExit: Si el fichero ya existe (no se sobrescribe una base de datos).
    """
    with TemporaryDirectory() as carpeta:
        fichero = Path(ruta) if ruta else Path(carpeta) / "demo.db"
        if fichero.exists():
            raise SystemExit(f"{fichero} ya existe: elige otro nombre para no sobrescribirlo.")
        url = f"sqlite:///{fichero}"
        preparar_base_de_datos(url)
        motor = crear_motor(url)
        try:
            uow = UnidadDeTrabajoSql(motor)
            demo(*crear_biblioteca(uow))
            uow.cerrar()
            # Otra conexión, objetos nuevos: lo que se ve sale de la base de datos.
            uow_nueva = UnidadDeTrabajoSql(motor)
            otra = Biblioteca("Biblioteca del barrio", "Madrid", uow=uow_nueva)
            print(f"\nReabierta desde {fichero.name}: {otra}")
            uow_nueva.cerrar()
        finally:
            motor.dispose()  # Libera el fichero (en Windows no se puede borrar si sigue abierto).
        if ruta:
            print(f"Base de datos guardada en {fichero.resolve()}")


def demo(biblioteca: Biblioteca, d: dict) -> None:
    """Recorre el día a día: catálogo, préstamos, lista de espera, devoluciones, pagos e informes.

    Args:
        biblioteca: Biblioteca de ejemplo.
        d: Sus objetos por nombre corto (ver crear_biblioteca).
    """

    print(f"{biblioteca}\n")
    print("Catálogo:")
    for obra in biblioteca.obras:
        print(f"  {obra}")
        for ejemplar in biblioteca.ejemplares_de(obra):
            extra = " · solo sala" if ejemplar.solo_sala else ""
            print(f"    - {ejemplar.codigo_barras} · {ejemplar.estado_fisico.etiqueta}"
                  f" · valor {formatear_euros(ejemplar.valor_reposicion)}{extra}")
    print("\nSocios:")
    for socio in biblioteca.socios:
        print(f"  {socio} · {socio.tipo(date(2026, 1, 1)).etiqueta} · {socio.contacto.email}")
    print()

    # Eva se retrasa con la película: 5 días × 1,00 € = 5,00 €.
    biblioteca.prestar(d["eva"], d["alien"], date(2026, 1, 2))
    biblioteca.devolver(d["alien"], date(2026, 1, 10))
    # Las dos copias prestables del Quijote salen.
    biblioteca.prestar(d["ana"], d["qj1"], date(2026, 1, 10))
    biblioteca.prestar(d["luis"], d["qj2"], date(2026, 1, 12))

    try:  # Leo tiene 12 años y la película es para mayores de 16.
        biblioteca.prestar(d["leo"], d["alien"], date(2026, 1, 15))
    except ValueError as error:
        print(f"Error esperado: {error}")

    print(f"Renovación: {biblioteca.renovar(d['qj2'], date(2026, 1, 20))}")

    # Sin copias libres del Quijote: Eva y Leo se apuntan a la lista de espera de la obra.
    biblioteca.reservar(d["eva"], d["quijote"])
    biblioteca.reservar(d["leo"], d["quijote"])

    # Ana devuelve con 5 días de retraso. Le toca a Eva: se le aparta la copia (nunca se presta sola).
    print(f"Devolución: {biblioteca.devolver(d['qj1'], date(2026, 2, 5))}")
    for aviso in biblioteca.avisos_de(d["eva"]):
        print(aviso)
    # Eva la acepta desde casa; tiene multas, así que paga antes de recogerla en el mostrador.
    print(f"Eva acepta: {biblioteca.aceptar_reserva(d['eva'], d['qj1'], date(2026, 2, 6))}")
    print(f"Recibo: {biblioteca.pagar_multa(d['eva'], Decimal('5.00'), date(2026, 2, 7))}")
    print(f"Eva la recoge: {biblioteca.prestar(d['eva'], d['qj1'], date(2026, 2, 7))}")

    # Luis devuelve su copia dañada: paga la reposición y la copia no pasa a Leo.
    print(f"Devolución: {biblioteca.devolver(d['qj2'], date(2026, 2, 10), EstadoFisico.DANADO)}")
    espera = ", ".join(s.nombre_completo for s in biblioteca.lista_espera(d["quijote"]))
    print(f"Sigue esperando el Quijote: {espera}\n")

    print("Histórico por retraso (a 20/02/2026):")
    for prestamo in biblioteca.historico.ordenado_por_retraso(date(2026, 2, 20)):
        print(f"  {prestamo.retraso(date(2026, 2, 20)):>2} días · {prestamo}")
    print()
    print(biblioteca.informe_completo())


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
