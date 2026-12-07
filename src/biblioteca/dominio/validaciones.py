"""Validaciones reutilizables: una regla, un sitio.

Cada función comprueba un valor y lo devuelve (normalizado si procede), así las
propiedades quedan en una línea: ``self._titulo = validar_texto(valor, "El título")``.

Convenciones de todas las funciones:
    * ``TypeError`` si el tipo no es el esperado; ``ValueError`` si el valor no es válido.
    * ``campo`` es el nombre que verá quien lea el error, con su artículo ("El título").

Las reglas propias de un solo caso (p. ej. "el pago debe ser mayor que 0") viven en su clase.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, TypeVar, overload

T = TypeVar("T")
Numero = TypeVar("Numero", int, Decimal)


def _nombre_tipo(tipo: type | tuple[type, ...]) -> str:
    """Nombre legible de uno o varios tipos ("int o str") para los mensajes de error."""
    if isinstance(tipo, tuple):
        return " o ".join(t.__name__ for t in tipo)
    return tipo.__name__


def _admite_bool(tipo: type | tuple[type, ...]) -> bool:
    """Indica si se pidió explícitamente bool (u object), y por tanto un bool es válido."""
    tipos = tipo if isinstance(tipo, tuple) else (tipo,)
    return any(t in (bool, object) for t in tipos)


@overload
def validar_tipo(valor: Any, tipo: type[T], campo: str) -> T: ...
@overload
def validar_tipo(valor: Any, tipo: tuple[type, ...], campo: str) -> Any: ...
def validar_tipo(valor: Any, tipo: type | tuple[type, ...], campo: str) -> Any:
    """Comprueba que un valor es del tipo esperado.

    Un ``bool`` nunca se acepta como ``int`` aunque herede de él, salvo que se pida ``bool``.

    Args:
        valor: Valor a comprobar.
        tipo: Tipo o tupla de tipos admitidos.
        campo: Nombre del dato para el mensaje de error.

    Returns:
        El mismo valor, sin cambios.

    Raises:
        TypeError: Si el valor no es de ninguno de los tipos indicados.
    """
    if (isinstance(valor, bool) and not _admite_bool(tipo)) or not isinstance(valor, tipo):
        raise TypeError(f"{campo} debe ser {_nombre_tipo(tipo)}, no {type(valor).__name__}")
    return valor


def validar_texto(valor: Any, campo: str, maximo: int | None = None) -> str:
    """Comprueba que un valor es un texto con contenido.

    Args:
        valor: Valor a comprobar.
        campo: Nombre del dato para el mensaje de error.
        maximo: Número máximo de caracteres. Sin límite si es None.

    Returns:
        El texto sin espacios al principio ni al final.

    Raises:
        TypeError: Si no es ``str``.
        ValueError: Si queda vacío tras quitar los espacios o supera `maximo`.
    """
    texto = validar_tipo(valor, str, campo).strip()
    if not texto:
        raise ValueError(f"{campo} no puede estar vacío")
    if maximo is not None and len(texto) > maximo:
        raise ValueError(f"{campo} no puede tener más de {maximo} caracteres ({len(texto)})")
    return texto


def validar_rango(valor: Numero, campo: str, minimo: Numero | None = None, maximo: Numero | None = None) -> Numero:
    """Comprueba que un número está entre dos límites (ambos incluidos).

    Args:
        valor: Número a comprobar (ya validado como número).
        campo: Nombre del dato para el mensaje de error.
        minimo: Límite inferior, o ``None`` para no limitar por abajo.
        maximo: Límite superior, o ``None`` para no limitar por arriba.

    Returns:
        El mismo número, sin cambios.

    Raises:
        ValueError: Si queda fuera de los límites.
    """
    if minimo is not None and maximo is not None and not minimo <= valor <= maximo:
        raise ValueError(f"{campo} debe estar entre {minimo} y {maximo}, no {valor}")
    if minimo is not None and valor < minimo:
        raise ValueError(f"{campo} no puede ser menor que {minimo}, no {valor}")
    if maximo is not None and valor > maximo:
        raise ValueError(f"{campo} no puede ser mayor que {maximo}, no {valor}")
    return valor


def validar_entero(valor: Any, campo: str, minimo: int | None = None, maximo: int | None = None) -> int:
    """Comprueba que un valor es un ``int`` (no ``bool``) dentro de un rango.

    Args:
        valor: Valor a comprobar.
        campo: Nombre del dato para el mensaje de error.
        minimo: Límite inferior incluido, o ``None``.
        maximo: Límite superior incluido, o ``None``.

    Returns:
        El entero, sin cambios.

    Raises:
        TypeError: Si no es ``int`` o es ``bool``.
        ValueError: Si queda fuera del rango.
    """
    return validar_rango(validar_tipo(valor, int, campo), campo, minimo, maximo)


def validar_decimal(valor: Any, campo: str, minimo: Decimal | None = None, maximo: Decimal | None = None) -> Decimal:
    """Comprueba que un valor es un ``Decimal`` dentro de un rango.

    Solo se admite ``Decimal``: aceptar ``float`` metería errores de redondeo en el dinero.

    Args:
        valor: Valor a comprobar.
        campo: Nombre del dato para el mensaje de error.
        minimo: Límite inferior incluido, o ``None``.
        maximo: Límite superior incluido, o ``None``.

    Returns:
        El decimal, sin cambios.

    Raises:
        TypeError: Si no es ``Decimal``.
        ValueError: Si queda fuera del rango.
    """
    return validar_rango(validar_tipo(valor, Decimal, campo), campo, minimo, maximo)


def validar_fecha(valor: Any, campo: str) -> date:
    """Comprueba que un valor es una fecha sin hora.

    ``datetime`` hereda de ``date`` y se rechaza para no mezclar horas en el cálculo de días.

    Args:
        valor: Valor a comprobar.
        campo: Nombre del dato para el mensaje de error.

    Returns:
        La fecha, sin cambios.

    Raises:
        TypeError: Si no es ``date`` o si es ``datetime``.
    """
    if isinstance(valor, datetime):
        raise TypeError(f"{campo} debe ser date (sin hora), no datetime")
    return validar_tipo(valor, date, campo)


def validar_opcional(valor: Any, validador: Callable[..., T], *args: Any, **kwargs: Any) -> T | None:
    """Acepta ``None`` tal cual; cualquier otro valor pasa por el validador indicado.

    Ejemplo: ``validar_opcional(valor, validar_texto, "El subtítulo")``.

    Args:
        valor: Valor a comprobar.
        validador: Función de validación que se aplica si el valor no es ``None``.
        *args: Argumentos posicionales para el validador (tras el valor).
        **kwargs: Argumentos con nombre para el validador.

    Returns:
        ``None`` o el resultado del validador.

    Raises:
        TypeError: Si el validador lo lanza.
        ValueError: Si el validador lo lanza.
    """
    return None if valor is None else validador(valor, *args, **kwargs)


def validar_patron(valor: Any, patron: str, campo: str, formato: str) -> str:
    """Comprueba que un texto cumple entero una expresión regular.

    Args:
        valor: Valor a comprobar.
        patron: Expresión regular que debe cumplir el texto completo.
        campo: Nombre del dato para el mensaje de error.
        formato: Descripción legible del formato esperado, para el mensaje de error.

    Returns:
        El texto sin espacios al principio ni al final.

    Raises:
        TypeError: Si no es ``str``.
        ValueError: Si está vacío o no cumple el patrón.
    """
    texto = validar_texto(valor, campo)
    if not re.fullmatch(patron, texto):
        raise ValueError(f"{campo} no tiene un formato válido ({formato}): {texto}")
    return texto


def validar_email(valor: Any, campo: str, maximo: int | None = None) -> str:
    """Comprueba un email (forma nombre@dominio.ext) y lo devuelve en minúsculas.

    Args:
        valor: Valor a comprobar.
        campo: Nombre del dato para el mensaje de error.
        maximo: Longitud máxima. None = sin límite.

    Returns:
        El email sin espacios alrededor y en minúsculas.

    Raises:
        TypeError: Si no es ``str``.
        ValueError: Si está vacío, es demasiado largo o no tiene forma de email.
    """
    validar_texto(valor, campo, maximo)
    return validar_patron(valor, r"[^@\s]+@[^@\s]+\.[^@\s]+", campo, "nombre@dominio.es").lower()


def validar_coleccion(valores: Any, tipo: type[T], campo: str) -> tuple[T, ...]:
    """Comprueba que un valor es una colección cuyos elementos son todos de un tipo.

    Un texto suelto no cuenta como colección aunque sea iterable.

    Args:
        valores: Lista, tupla, conjunto u otro iterable.
        tipo: Tipo que debe tener cada elemento.
        campo: Nombre del dato para el mensaje de error.

    Returns:
        Los elementos en una tupla (inmutable).

    Raises:
        TypeError: Si no es iterable, si es un texto o si algún elemento no es del tipo.
    """
    if isinstance(valores, (str, bytes)) or not isinstance(valores, Iterable):
        raise TypeError(f"{campo} debe ser una colección de {tipo.__name__}")
    return tuple(validar_tipo(v, tipo, f"Cada elemento de {campo.lower()}") for v in valores)


def validar_instante(valor: Any, campo: str) -> datetime:
    """Comprueba que un instante lleva zona horaria y lo devuelve en UTC.

    Args:
        valor: Instante.
        campo: Nombre del dato para el mensaje de error.

    Returns:
        El instante en UTC.

    Raises:
        TypeError: Si no es un ``datetime``.
        ValueError: Si no lleva zona horaria (sería ambiguo).
    """
    validar_tipo(valor, datetime, campo)
    if valor.tzinfo is None:
        raise ValueError(f"{campo} debe llevar zona horaria")
    return valor.astimezone(timezone.utc)
