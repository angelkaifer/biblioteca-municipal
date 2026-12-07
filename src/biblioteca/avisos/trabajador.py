"""Bucle del proceso de avisos: barrido cada pocos minutos y reparto cada minuto.

No usa cron: un bucle en Python es más fácil de probar, registra lo que hace y se para limpio
con ``docker stop`` (SIGTERM).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path

from ..aplicacion.avisos import Reparto, ServicioAvisos

registro = logging.getLogger("biblioteca.avisos")

SEGUNDOS_BARRIDO = 300
SEGUNDOS_REPARTO = 60


@dataclass(frozen=True, slots=True)
class Ronda:
    """Lo que hizo una vuelta del bucle.

    Attributes:
        nuevas: Avisos apuntados por el barrido (None si no tocaba barrer).
        reparto: Resultado del reparto.
    """

    nuevas: int | None
    reparto: Reparto


class Trabajador:
    """Alterna barrido y reparto con sus intervalos.

    Cada ronda abre un servicio nuevo (unidad de trabajo nueva): así ve lo que la API haya
    cambiado desde la ronda anterior y no arrastra objetos viejos en memoria.

    Args:
        abrir: Abre un servicio de avisos y lo cierra al salir del ``with``.
        por_tanda: Cuántos envíos como mucho en cada reparto (límite por minuto del correo).
        cada_barrido: Segundos entre barridos.
        cada_reparto: Segundos entre repartos.
        reloj: Segundos monótonos (inyectable en pruebas).
    """

    def __init__(
        self,
        abrir: Callable[[], AbstractContextManager[ServicioAvisos]],
        *,
        por_tanda: int,
        cada_barrido: int = SEGUNDOS_BARRIDO,
        cada_reparto: int = SEGUNDOS_REPARTO,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self._abrir = abrir
        self._por_tanda = por_tanda
        self._cada_barrido = cada_barrido
        self.cada_reparto = cada_reparto
        self._reloj = reloj
        self._ultimo_barrido: float | None = None

    def ronda(self) -> Ronda:
        """Una vuelta: barre si ha pasado el intervalo y reparte siempre.

        Returns:
            Lo que se hizo.
        """
        nuevas = None
        ahora = self._reloj()
        with self._abrir() as servicio:
            if self._ultimo_barrido is None or ahora - self._ultimo_barrido >= self._cada_barrido:
                nuevas = servicio.barrer()
                self._ultimo_barrido = ahora
            return Ronda(nuevas, servicio.repartir(maximo=self._por_tanda))

    def trabajar(self, parar: threading.Event, latido: Path | None = None) -> None:
        """Repite rondas hasta que se pida parar. Un error en una ronda no tumba el proceso.

        Args:
            parar: Se activa para terminar (p. ej. al recibir SIGTERM).
            latido: Fichero que se toca tras cada ronda bien hecha (lo mira el healthcheck de Docker).
        """
        while not parar.is_set():
            try:
                ronda = self.ronda()
                if ronda.nuevas or any(
                    (
                        ronda.reparto.enviadas,
                        ronda.reparto.reintentar,
                        ronda.reparto.fallidas,
                        ronda.reparto.descartadas,
                    )
                ):
                    registro.info("Apuntados %s | %s", ronda.nuevas if ronda.nuevas is not None else "-", ronda.reparto)
                if latido is not None:
                    latido.touch()
            except Exception:  # noqa: BLE001 - el proceso debe seguir vivo; el error queda en el registro.
                registro.exception("Error en la ronda de avisos; se reintenta en la siguiente")
            parar.wait(self.cada_reparto)
