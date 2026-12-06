"""Límite de peticiones por dirección IP para el catálogo público (quiosco, web).

Ventana fija de un minuto, en memoria del proceso: sirve para frenar abusos simples
contra un único servidor. Con varios procesos o servidores, el límite real se pone
delante (proxy inverso o balanceador), que ve todo el tráfico.
"""

from __future__ import annotations

import time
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
