"""Comandos de administración de la API.

Crear el primer bibliotecario (no hay contraseñas por defecto)::

    python -m biblioteca.api crear-bibliotecario --email marta@biblioteca.es

Cargar datos de ejemplo (obras, copias, socios y movimientos) en una base vacía::

    python -m biblioteca.api sembrar-demo

La contraseña se pide por teclado sin mostrarla. La base de datos es la de DATABASE_URL
(variable de entorno o fichero .env), la misma que usa la API.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from typing import Callable, Sequence

from ..aplicacion.actividades import ServicioActividades
from ..aplicacion.cuentas import ServicioCuentas
from ..aplicacion.datos_demo import ResumenDemo, sembrar
from ..aplicacion.servicio import Biblioteca
from ..aplicacion.temporadas import ServicioTemporadas
from ..dominio.errores import ReglaIncumplida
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
    datos = parser.parse_args(argumentos)
    if datos.orden == "crear-bibliotecario":
        id_cuenta = crear_bibliotecario(datos.email)
        print(f"Cuenta de bibliotecario creada con id {id_cuenta}", file=sys.stderr)
    elif datos.orden == "sembrar-demo":
        r = sembrar_demo()
        print(f"Datos de ejemplo cargados: {r.secciones} secciones, {r.obras} obras, {r.ejemplares} copias, {r.socios} socios, "
              f"{r.prestamos_abiertos} préstamos abiertos, {r.avisos} aviso(s), {r.actividades} actividades y {r.temporadas} temporada", file=sys.stderr)


if __name__ == "__main__":
    main()
