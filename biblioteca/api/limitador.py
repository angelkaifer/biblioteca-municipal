"""Límites en memoria del proceso: consultas públicas por IP e intentos fallidos de entrar.

Sirven para frenar abusos simples contra un único servidor (un solo proceso de uvicorn).
Con varios procesos o servidores, el límite real se pone delante (proxy inverso o
balanceador), que ve todo el tráfico.
"""

from __future__ import annotations

import time
from collections import deque
from threading import Lock
from typing import Callable


class LimitadorPeticiones:
    """Cuenta peticiones por clave (la IP) y minuto.

    Args:
        maximo_por_minuto: Peticiones permitidas por clave y minuto. 0 = sin límite.
        reloj: Función que da los segundos actuales (inyectable en pruebas).
    """

    def __init__(self, maximo_por_minuto: int, reloj: Callable[[], float] = time.monotonic) -> None:
        self._maximo = maximo_por_minuto
        self._reloj = reloj
        self._ventana = -1
        self._cuentas: dict[str, int] = {}
        self._cerrojo = Lock()  # Los endpoints síncronos corren en varios hilos.

    def permitir(self, clave: str) -> tuple[bool, int]:
        """Anota una petición y dice si entra en el límite.

        Args:
            clave: Quién pide (su IP).

        Returns:
            (permitida, segundos hasta que se reinicia la ventana).
        """
        if self._maximo == 0:
            return True, 0
        ahora = self._reloj()
        ventana = int(ahora // 60)
        with self._cerrojo:
            if ventana != self._ventana:  # Minuto nuevo: se olvida todo lo anterior.
                self._ventana, self._cuentas = ventana, {}
            self._cuentas[clave] = self._cuentas.get(clave, 0) + 1
            permitida = self._cuentas[clave] <= self._maximo
        return permitida, 60 - int(ahora % 60)


class LimitadorIntentos:
    """Cuenta intentos fallidos por clave (IP, email, carnet) en una ventana deslizante.

    Tras `maximo` fallos dentro de la ventana, la clave queda bloqueada hasta que el más
    antiguo sale de la ventana. Un acierto puede olvidar los fallos de una clave.

    Args:
        maximo: Fallos permitidos por clave dentro de la ventana. 0 = sin límite.
        ventana: Segundos de la ventana.
        reloj: Función que da los segundos actuales (inyectable en pruebas).
    """

    def __init__(self, maximo: int, ventana: int = 15 * 60, reloj: Callable[[], float] = time.monotonic) -> None:
        self._maximo = maximo
        self._ventana = ventana
        self._reloj = reloj
        self._fallos: dict[str, deque[float]] = {}
        self._cerrojo = Lock()

    def _vigentes(self, clave: str, ahora: float) -> deque[float]:
        """Fallos de la clave que siguen dentro de la ventana (y limpia los viejos)."""
        fallos = self._fallos.get(clave, deque())
        while fallos and fallos[0] <= ahora - self._ventana:
            fallos.popleft()
        if not fallos:
            self._fallos.pop(clave, None)
        return fallos

    def espera(self, clave: str) -> int:
        """Segundos que le quedan a una clave bloqueada.

        Args:
            clave: Quién intenta entrar.

        Returns:
            0 si puede intentarlo; si no, los segundos hasta que pueda.
        """
        if self._maximo == 0:
            return 0
        ahora = self._reloj()
        with self._cerrojo:
            fallos = self._vigentes(clave, ahora)
            if len(fallos) < self._maximo:
                return 0
            return max(1, int(fallos[0] + self._ventana - ahora) + 1)

    def fallo(self, clave: str) -> None:
        """Anota un intento fallido.

        Args:
            clave: Quién falló.
        """
        if self._maximo == 0:
            return
        ahora = self._reloj()
        with self._cerrojo:
            fallos = self._vigentes(clave, ahora)
            fallos.append(ahora)
            self._fallos[clave] = fallos

    def olvidar(self, clave: str) -> None:
        """Borra los fallos de una clave (p. ej. al entrar bien).

        Args:
            clave: Clave a olvidar.
        """
        with self._cerrojo:
            self._fallos.pop(clave, None)
