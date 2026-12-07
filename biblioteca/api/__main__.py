"""Comandos de administración de la API.

Crear el primer bibliotecario (no hay contraseñas por defecto)::

    python -m biblioteca.api crear-bibliotecario --email marta@biblioteca.es

Cargar datos de ejemplo (obras, copias, socios y movimientos) en una base vacía::

    python -m biblioteca.api sembrar-demo

Importar un catálogo en MARC 21 (MARCXML o ISO 2709, también .gz). Por defecto SIMULA y no guarda
nada; con --aplicar guarda (haz antes una copia de la base de datos)::

    python -m biblioteca.api importar BN_MON_07_22_MARCXML.xml --perfil docs/importacion/perfil-bne.json
    python -m biblioteca.api importar catalogo.mrc --perfil mi-perfil.json --aplicar --rechazos rechazos.csv

La contraseña se pide por teclado sin mostrarla. La base de datos es la de DATABASE_URL
(variable de entorno o fichero .env), la misma que usa la API.
"""

from __future__ import annotations

import argparse
import csv
import getpass
import sys
from pathlib import Path
from typing import Callable, Sequence

from ..aplicacion.actividades import ServicioActividades
from ..aplicacion.cuentas import ServicioCuentas
from ..aplicacion.datos_demo import ResumenDemo, sembrar
from ..aplicacion.importacion import InformeImportacion, PerfilImportacion, ServicioImportacion
from ..aplicacion.servicio import Biblioteca
from ..aplicacion.temporadas import ServicioTemporadas
from ..dominio.errores import NoEncontrado, ReglaIncumplida
from ..infraestructura.importacion.marc import FORMATOS, fichas_de_fichero
from ..infraestructura.importacion.perfiles import perfil_desde_json
from ..infraestructura.sql import UnidadDeTrabajoSql, crear_motor
from .ajustes import AjustesBase
from .seguridad import CifradorArgon2


def crear_bibliotecario(email: str, url: str | None = None,
                        pedir: Callable[[str], str] = getpass.getpass) -> int:
    """Crea una cuenta de bibliotecario pidiendo la contraseña dos veces.

    Args:
        email: Email de la cuenta.
        url: URL de la base de datos. Por defecto, la de DATABASE_URL.
        pedir: Cómo se pide la contraseña (por defecto, sin eco en el terminal).

    Returns:
        Id de la cuenta creada.

    Raises:
        SystemExit: Si las contraseñas no coinciden o algún dato no es válido.
    """
    contrasena = pedir("Contraseña: ")
    if pedir("Repite la contraseña: ") != contrasena:
        raise SystemExit("Las contraseñas no coinciden")
    motor = crear_motor(url or AjustesBase().database_url)
    uow = UnidadDeTrabajoSql(motor)
    try:
        cuenta = ServicioCuentas(uow, CifradorArgon2()).crear_bibliotecario(email, contrasena)
    except (TypeError, ValueError) as error:
        raise SystemExit(str(error)) from error
    finally:
        uow.cerrar()
        motor.dispose()
    return cuenta.id


def sembrar_demo(url: str | None = None) -> ResumenDemo:
    """Carga los datos de ejemplo en la base de datos de la API.

    Args:
        url: URL de la base de datos. Por defecto, la de DATABASE_URL (entorno o .env).

    Returns:
        Resumen de lo cargado.

    Raises:
        SystemExit: Si la base de datos ya tiene obras o socios.
    """
    ajustes = AjustesBase()
    motor = crear_motor(url or ajustes.database_url)
    uow = UnidadDeTrabajoSql(motor)
    try:
        return sembrar(Biblioteca(ajustes.nombre, ajustes.municipio, uow=uow), actividades=ServicioActividades(uow),
                       temporadas=ServicioTemporadas(uow))
    except ReglaIncumplida as error:
        raise SystemExit(str(error)) from error
    finally:
        uow.cerrar()
        motor.dispose()


def importar(fichero: Path, perfil: Path | None = None, *, formato: str = "auto", aplicar: bool = False,
             lote: int = 200, prefijo: str = "", url: str | None = None) -> InformeImportacion:
    """Importa (o simula importar) un fichero MARC en el catálogo de la base de datos de la API.

    Args:
        fichero: Fichero MARCXML o ISO 2709 (también comprimido en .gz).
        perfil: Perfil JSON (copias, bibliotecas y secciones). Sin perfil: solo fichas, sin copias.
        formato: "auto" (por la extensión), "marcxml" o "iso2709".
        aplicar: True para guardar. Por defecto solo simula.
        lote: Registros por transacción.
        prefijo: Prefijo del origen en el informe (p. ej. "bne:").
        url: URL de la base de datos. Por defecto, la de DATABASE_URL (entorno o .env).

    Returns:
        El informe.

    Raises:
        SystemExit: Si el fichero o el perfil no existen o no son válidos, o falta una sección del perfil.
    """
    ajustes = AjustesBase()
    try:
        datos_perfil = perfil_desde_json(perfil) if perfil else PerfilImportacion()
        if not fichero.is_file():
            raise FileNotFoundError(f"No existe el fichero {fichero}")
    except (OSError, TypeError, ValueError) as error:
        raise SystemExit(str(error)) from error
    motor = crear_motor(url or ajustes.database_url)
    uow = UnidadDeTrabajoSql(motor)
    try:
        servicio = ServicioImportacion(uow, Biblioteca(ajustes.nombre, ajustes.municipio, uow=uow))
        return servicio.importar(fichas_de_fichero(fichero, datos_perfil, formato, prefijo), datos_perfil,
                                 aplicar=aplicar, lote=lote)
    except NoEncontrado as error:
        raise SystemExit(str(error)) from error
    except (ValueError, SyntaxError) as error:  # ParseError del XML es un SyntaxError.
        guardado = " Los lotes anteriores al error ya están guardados." if aplicar else ""
        raise SystemExit(f"Fichero no válido: {error}.{guardado}") from error
    finally:
        uow.cerrar()
        motor.dispose()


def guardar_rechazos(informe: InformeImportacion, ruta: Path) -> None:
    """Escribe en CSV (UTF-8 con BOM, para abrirlo en Excel) los rechazos con detalle del informe.

    Args:
        informe: Informe de la importación.
        ruta: Fichero CSV de salida (se sobrescribe).
    """
    with ruta.open("w", encoding="utf-8-sig", newline="") as salida:
        escritor = csv.writer(salida, delimiter=";")
        escritor.writerow(["origen", "titulo", "motivo"])
        escritor.writerows(informe.ejemplos)


def main(argumentos: Sequence[str] | None = None) -> None:
    """Punto de entrada de ``python -m biblioteca.api``.

    Args:
        argumentos: Argumentos de línea de órdenes. Por defecto, los del proceso.
    """
    parser = argparse.ArgumentParser(prog="python -m biblioteca.api", description=__doc__.splitlines()[0])
    ordenes = parser.add_subparsers(dest="orden", required=True)
    crear = ordenes.add_parser("crear-bibliotecario", help="Crea una cuenta de bibliotecario")
    crear.add_argument("--email", required=True)
    ordenes.add_parser("sembrar-demo", help="Carga obras, socios y movimientos de ejemplo en una base vacía")
    imp = ordenes.add_parser("importar", help="Importa un catálogo MARC (simula salvo con --aplicar)")
    imp.add_argument("fichero", type=Path)
    imp.add_argument("--perfil", type=Path, help="Perfil JSON: copias, bibliotecas y secciones (ver docs/importacion)")
    imp.add_argument("--formato", choices=("auto", *FORMATOS), default="auto")
    imp.add_argument("--aplicar", action="store_true", help="Guardar de verdad (sin esto solo se simula)")
    imp.add_argument("--lote", type=int, default=200, help="Registros por transacción (200)")
    imp.add_argument("--prefijo", default="", help="Prefijo del origen en el informe, p. ej. bne:")
    imp.add_argument("--rechazos", type=Path, help="CSV con los primeros rechazos y su motivo")
    datos = parser.parse_args(argumentos)
    if datos.orden == "crear-bibliotecario":
        id_cuenta = crear_bibliotecario(datos.email)
        print(f"Cuenta de bibliotecario creada con id {id_cuenta}", file=sys.stderr)
    elif datos.orden == "sembrar-demo":
        r = sembrar_demo()
        print(f"Datos de ejemplo cargados: {r.secciones} secciones, {r.obras} obras, {r.ejemplares} copias, {r.socios} socios, "
              f"{r.prestamos_abiertos} préstamos abiertos, {r.avisos} aviso(s), {r.actividades} actividades y {r.temporadas} temporada", file=sys.stderr)
    elif datos.orden == "importar":
        informe = importar(datos.fichero, datos.perfil, formato=datos.formato, aplicar=datos.aplicar,
                           lote=datos.lote, prefijo=datos.prefijo)
        print(informe.texto())
        if datos.rechazos:
            guardar_rechazos(informe, datos.rechazos)
            print(f"Primeros rechazos en {datos.rechazos}", file=sys.stderr)


if __name__ == "__main__":
    main()
