"""Comandos del proceso de avisos.

Trabajar sin parar (lo que hace el contenedor ``avisos``)::

    python -m biblioteca.avisos trabajar

Una sola vuelta (barrido + reparto), útil para probar::

    python -m biblioteca.avisos una-vez

Enviar un correo de prueba con la configuración actual::

    python -m biblioteca.avisos prueba --para marta@biblioteca.es

Generar las claves VAPID de las notificaciones push (se hace una vez y se guardan en .env)::

    python -m biblioteca.avisos claves-push

Los ajustes salen de las variables ``BIBLIOTECA_*`` y ``DATABASE_URL`` (entorno o .env).
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from py_vapid.utils import b64urlencode
from sqlalchemy import Engine

from ..api.ajustes import AjustesEnvio
from ..aplicacion.avisos import CanalAviso, ErrorEnvio, ServicioAvisos
from ..dominio.errores import ReglaIncumplida
from ..dominio.notificaciones import Canal
from ..infraestructura.sql import UnidadDeTrabajoSql, crear_motor
from ..infraestructura.sql.cerrojo import cerrojo_exclusivo
from .arranque import crear_canales, crear_servicio
from .trabajador import Trabajador

registro = logging.getLogger("biblioteca.avisos")
CERROJO = "biblioteca-avisos"
SEGUNDOS_ESPERA_CERROJO = 30
VARIABLE_LATIDO = "BIBLIOTECA_LATIDO"  # Fichero que se toca tras cada ronda (healthcheck de Docker).


def _abridor(ajustes: AjustesEnvio, motor: Engine, canales: dict[Canal, CanalAviso]):
    @contextmanager
    def abrir() -> Iterator[ServicioAvisos]:
        uow = UnidadDeTrabajoSql(motor)
        try:
            yield crear_servicio(ajustes, uow, canales)
        finally:
            uow.cerrar()
    return abrir


def trabajar(ajustes: AjustesEnvio, parar: threading.Event) -> None:
    """Bucle principal. Si otro proceso de avisos ya trabaja, espera a que suelte el cerrojo.

    Args:
        ajustes: Ajustes del entorno.
        parar: Se activa para terminar.
    """
    canales = crear_canales(ajustes)
    if not canales:
        registro.warning("No hay ningún canal configurado (BIBLIOTECA_CORREO=ninguno y sin claves VAPID): "
                         "no se apuntará ni enviará nada")
    registro.info("Canales: %s", ", ".join(c.value.lower() for c in canales) or "ninguno")
    motor = crear_motor(ajustes.database_url, pool_pre_ping=True)
    try:
        while not parar.is_set():
            with cerrojo_exclusivo(motor, CERROJO) as mio:
                if mio:
                    registro.info("Proceso de avisos en marcha")
                    latido = os.environ.get(VARIABLE_LATIDO)
                    Trabajador(_abridor(ajustes, motor, canales), por_tanda=ajustes.correos_por_minuto).trabajar(
                        parar, Path(latido) if latido else None)
                    return
            registro.info("Otro proceso de avisos está trabajando; espero %s s", SEGUNDOS_ESPERA_CERROJO)
            parar.wait(SEGUNDOS_ESPERA_CERROJO)
    finally:
        motor.dispose()


def una_vez(ajustes: AjustesEnvio) -> str:
    """Hace un barrido y un reparto.

    Args:
        ajustes: Ajustes del entorno.

    Returns:
        Resumen legible.
    """
    motor = crear_motor(ajustes.database_url)
    try:
        canales = crear_canales(ajustes)
        with cerrojo_exclusivo(motor, CERROJO) as mio:
            if not mio:
                raise SystemExit("Otro proceso de avisos está trabajando ahora mismo")
            with _abridor(ajustes, motor, canales)() as servicio:
                nuevas = servicio.barrer()
                reparto = servicio.repartir(maximo=ajustes.correos_por_minuto)
    finally:
        motor.dispose()
    return (f"Apuntados: {nuevas}. Enviados: {reparto.enviadas}, para reintentar: {reparto.reintentar}, "
            f"fallidos: {reparto.fallidas}, descartados: {reparto.descartadas}.")


def prueba(ajustes: AjustesEnvio, para: str) -> None:
    """Envía un correo de prueba.

    Args:
        ajustes: Ajustes del entorno.
        para: Destinatario.

    Raises:
        SystemExit: Si el correo no está configurado o el servidor no lo acepta.
    """
    motor = crear_motor(ajustes.database_url)
    try:
        with _abridor(ajustes, motor, crear_canales(ajustes, push=False))() as servicio:
            servicio.enviar_prueba(para)
    except (ValueError, ReglaIncumplida, ErrorEnvio) as error:
        raise SystemExit(str(error)) from error
    finally:
        motor.dispose()


def claves_push() -> tuple[str, str]:
    """Genera un par de claves VAPID nuevo.

    Returns:
        Clave pública y privada, en base64url (el formato que esperan el navegador y pywebpush).
    """
    vapid = Vapid02()
    vapid.generate_keys()
    privada = b64urlencode(vapid.private_key.private_numbers().private_value.to_bytes(32, "big"))
    publica = b64urlencode(vapid.public_key.public_bytes(serialization.Encoding.X962,
                                                         serialization.PublicFormat.UncompressedPoint))
    return publica, privada


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada de los comandos.

    Args:
        argv: Argumentos (por defecto, los de la línea de comandos).

    Returns:
        Código de salida.
    """
    parser = argparse.ArgumentParser(prog="python -m biblioteca.avisos", description=__doc__.splitlines()[0])
    ordenes = parser.add_subparsers(dest="orden", required=True)
    ordenes.add_parser("trabajar", help="Barrido cada 5 minutos y reparto cada minuto, sin parar")
    ordenes.add_parser("una-vez", help="Un barrido y un reparto")
    para = ordenes.add_parser("prueba", help="Envía un correo de prueba")
    para.add_argument("--para", required=True, help="Email de destino")
    ordenes.add_parser("claves-push", help="Genera las claves VAPID para .env")
    argumentos = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if argumentos.orden == "claves-push":
        publica, privada = claves_push()
        print("# Añade estas líneas al .env del servidor. La privada es SECRETA: no la subas al repositorio.")
        print(f"BIBLIOTECA_VAPID_PUBLICA={publica}")
        print(f"BIBLIOTECA_VAPID_PRIVADA={privada}")
        print("BIBLIOTECA_VAPID_CONTACTO=mailto:avisos@tu-biblioteca.es")
        return 0
    ajustes = AjustesEnvio()
    if argumentos.orden == "trabajar":
        parar = threading.Event()
        for senal in (signal.SIGTERM, signal.SIGINT):
            signal.signal(senal, lambda *_: parar.set())
        trabajar(ajustes, parar)
        registro.info("Proceso de avisos parado")
    elif argumentos.orden == "una-vez":
        print(una_vez(ajustes))
    else:
        prueba(ajustes, argumentos.para)
        print(f"Correo de prueba enviado a {argumentos.para}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
