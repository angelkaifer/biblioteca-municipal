"""Sección: zona de la biblioteca donde se colocan las copias (Narrativa, Infantil, Cine...).

Las secciones son datos de cada biblioteca, no una lista fija: cada una da de alta las
suyas con su código, nombre y planta. La ubicación de una copia es el código de su
sección más su signatura («N» + «RUI som» = «N RUI som»), así que si una sección cambia
de planta basta con editarla una vez.
"""

from __future__ import annotations

from . import limites
from .entidad import Editable
from .errores import ReglaIncumplida
from .validaciones import validar_entero, validar_opcional, validar_patron, validar_texto


class Seccion(Editable):
    """Zona de la biblioteca, identificada por el código que va impreso en los tejuelos.

    Args:
        codigo: De 1 a 5 letras (sin tildes ni ñ) o cifras; se guarda en mayúsculas (p. ej. "N", "DVD").
        nombre: Nombre para el público (p. ej. "Narrativa adultos").
        planta: En qué planta está (p. ej. "Baja", "1", "Sótano").
        lugar: Pista para encontrarla dentro de la planta. Opcional.
        orden: Posición en listas y desplegables (de menor a mayor). Por defecto, 0.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si el código no tiene el formato válido, algún texto está vacío o es
            demasiado largo, o el orden es negativo.
    """

    CAMPOS_EDITABLES = frozenset({"nombre", "planta", "lugar", "orden"})

    def __init__(self, codigo: str, nombre: str, planta: str, lugar: str | None = None, orden: int = 0) -> None:
        # El código es la identidad: no cambia porque habría que reetiquetar todas las copias.
        texto = validar_texto(codigo, "El código de sección").upper()
        self._codigo = validar_patron(
            texto,
            rf"[A-Z0-9]{{1,{limites.CODIGO_SECCION}}}",
            "El código de sección",
            f"de 1 a {limites.CODIGO_SECCION} letras sin tildes o cifras",
        )
        self.nombre = nombre
        self.planta = planta
        self.lugar = lugar
        self.orden = orden
        self._activa = True

    @property
    def codigo(self) -> str:
        """Código en mayúsculas, el que va en el tejuelo. Solo lectura."""
        return self._codigo

    @property
    def nombre(self) -> str:
        """Nombre para el público.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío o demasiado largo.
        """
        return self._nombre

    @nombre.setter
    def nombre(self, valor: str) -> None:
        self._nombre = validar_texto(valor, "El nombre de la sección", limites.NOMBRE_SECCION)

    @property
    def planta(self) -> str:
        """Planta en la que está.

        Raises:
            TypeError: Si se asigna algo que no es texto.
            ValueError: Si se asigna un texto vacío o demasiado largo.
        """
        return self._planta

    @planta.setter
    def planta(self, valor: str) -> None:
        self._planta = validar_texto(valor, "La planta", limites.PLANTA)

    @property
    def lugar(self) -> str | None:
        """Pista para encontrarla dentro de la planta, o None.

        Raises:
            TypeError: Si se asigna algo que no es texto ni None.
            ValueError: Si se asigna un texto vacío o demasiado largo.
        """
        return self._lugar

    @lugar.setter
    def lugar(self, valor: str | None) -> None:
        self._lugar = validar_opcional(valor, validar_texto, "El lugar", limites.LUGAR)

    @property
    def orden(self) -> int:
        """Posición en listas y desplegables.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si se asigna un número negativo.
        """
        return self._orden

    @orden.setter
    def orden(self, valor: int) -> None:
        self._orden = validar_entero(valor, "El orden", minimo=0)

    @property
    def activa(self) -> bool:
        """True si admite copias. Solo lectura: ver `retirar` y `reactivar`."""
        return self._activa

    def retirar(self) -> None:
        """Deja de ofrecerse para copias nuevas. No se borra: su historia se conserva.

        Que no tenga copias lo comprueba la Biblioteca, que es quien las conoce.

        Raises:
            ReglaIncumplida: Si ya estaba retirada.
        """
        if not self._activa:
            raise ReglaIncumplida(f"La sección {self._codigo} ya está retirada")
        self._activa = False

    def reactivar(self) -> None:
        """Vuelve a admitir copias.

        Raises:
            ReglaIncumplida: Si ya estaba activa.
        """
        if self._activa:
            raise ReglaIncumplida(f"La sección {self._codigo} ya está activa")
        self._activa = True

    def __str__(self) -> str:
        return f"{self._codigo} · {self._nombre}"

    def __repr__(self) -> str:
        return f"Seccion({self._codigo!r}, {self._nombre!r})"
