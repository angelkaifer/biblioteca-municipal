"""Identificadores oficiales con dígito de control: ISBN-13, ISSN, EAN-13 y DNI/NIE.

Objetos de valor: inmutables (dataclass frozen) y validados al crearse en __post_init__,
porque un identificador no cambia; si cambia, es otro identificador. Se normalizan quitando
guiones y espacios, y str() los muestra en su formato habitual.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, TypeVar

from .validaciones import validar_texto, validar_tipo

T = TypeVar("T")


def _normalizar(valor: Any, campo: str) -> str:
    return re.sub(r"[\s-]", "", validar_texto(valor, campo)).upper()


def _control_ean13(doce_digitos: str) -> int:
    """Dígito de control EAN-13 (también el del ISBN-13): pesos 1 y 3 alternos, módulo 10."""
    suma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(doce_digitos))
    return (10 - suma % 10) % 10


def _validar_ean13(codigo: str, campo: str) -> None:
    if not re.fullmatch(r"\d{13}", codigo):
        raise ValueError(f"{campo} debe tener 13 dígitos: {codigo}")
    if int(codigo[-1]) != _control_ean13(codigo[:12]):
        raise ValueError(f"{campo} {codigo} tiene el dígito de control incorrecto")


def como_identificador(valor: Any, clase: type[T], campo: str) -> T:
    """Convierte un texto en identificador, o devuelve el identificador tal cual.

    Permite escribir Libro(isbn="978...") sin construir antes el Isbn.

    Args:
        valor: Instancia de `clase` o su texto.
        clase: Clase del identificador (Isbn, Issn, Ean o Documento).
        campo: Nombre del dato para los mensajes de error.

    Returns:
        Instancia de `clase`.

    Raises:
        TypeError: Si `valor` no es ni `clase` ni texto.
        ValueError: Si el texto no es un identificador válido.
    """
    if isinstance(valor, clase):
        return valor
    validar_tipo(valor, (clase, str), campo)
    return clase(valor)  # type: ignore[call-arg]


@dataclass(frozen=True, slots=True)
class Isbn:
    """ISBN-13 de un libro (978/979 + 9 dígitos + control).

    Args:
        valor: ISBN con o sin guiones ni espacios.

    Raises:
        TypeError: Si `valor` no es texto.
        ValueError: Si no tiene 13 dígitos, no empieza por 978/979 o el control falla.
    """

    valor: str

    def __post_init__(self) -> None:
        codigo = _normalizar(self.valor, "El ISBN")
        _validar_ean13(codigo, "El ISBN")
        if not codigo.startswith(("978", "979")):
            raise ValueError(f"El ISBN debe empezar por 978 o 979: {codigo}")
        object.__setattr__(self, "valor", codigo)  # frozen: único modo de guardar la forma normalizada.

    def __str__(self) -> str:
        return self.valor


def isbn_de(valor: Any) -> Isbn:
    """ISBN-13 a partir de un ISBN-13 o de un ISBN-10 (los libros anteriores a 2007 lo traen así).

    Args:
        valor: ISBN de 10 o 13 caracteres, con o sin guiones ni espacios.

    Returns:
        El Isbn (siempre de 13: el de 10 se convierte con el prefijo 978).

    Raises:
        TypeError: Si `valor` no es texto.
        ValueError: Si no es un ISBN válido.
    """
    codigo = _normalizar(valor, "El ISBN")
    if len(codigo) != 10:
        return Isbn(codigo)
    if not re.fullmatch(r"\d{9}[\dX]", codigo):
        raise ValueError(f"El ISBN-10 tiene 9 cifras y un control (cifra o X): {codigo}")
    suma = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(codigo))
    if suma % 11:
        raise ValueError(f"El dígito de control del ISBN-10 no es correcto: {codigo}")
    doce = "978" + codigo[:9]
    return Isbn(doce + str(_control_ean13(doce)))


@dataclass(frozen=True, slots=True)
class Issn:
    """ISSN de una publicación periódica: 7 dígitos + control (0-9 o X), módulo 11.

    Args:
        valor: ISSN con o sin guion.

    Raises:
        TypeError: Si `valor` no es texto.
        ValueError: Si el formato o el dígito de control no son correctos.
    """

    valor: str

    def __post_init__(self) -> None:
        codigo = _normalizar(self.valor, "El ISSN")
        if not re.fullmatch(r"\d{7}[\dX]", codigo):
            raise ValueError(f"El ISSN debe tener 7 dígitos y un control (dígito o X): {codigo}")
        suma = sum(int(d) * (8 - i) for i, d in enumerate(codigo[:7]))
        control = (11 - suma % 11) % 11
        if codigo[-1] != ("X" if control == 10 else str(control)):
            raise ValueError(f"El ISSN {codigo} tiene el dígito de control incorrecto")
        object.__setattr__(self, "valor", codigo)

    def __str__(self) -> str:
        return f"{self.valor[:4]}-{self.valor[4:]}"


@dataclass(frozen=True, slots=True)
class Ean:
    """EAN-13: código de barras comercial (discos, películas...).

    Args:
        valor: Los 13 dígitos, con o sin espacios.

    Raises:
        TypeError: Si `valor` no es texto.
        ValueError: Si no tiene 13 dígitos o el control falla.
    """

    valor: str

    def __post_init__(self) -> None:
        codigo = _normalizar(self.valor, "El EAN")
        _validar_ean13(codigo, "El EAN")
        object.__setattr__(self, "valor", codigo)

    def __str__(self) -> str:
        return self.valor


@dataclass(frozen=True, slots=True)
class Documento:
    """DNI (8 dígitos + letra) o NIE (X/Y/Z + 7 dígitos + letra) con la letra comprobada.

    Args:
        valor: DNI o NIE, con o sin guion; se guarda en mayúsculas.

    Raises:
        TypeError: Si `valor` no es texto.
        ValueError: Si el formato no es de DNI/NIE o la letra no corresponde.
    """

    valor: str

    LETRAS = "TRWAGMYFPDXBNJZSQVHLCKE"  # Tabla oficial: letra = número módulo 23.

    def __post_init__(self) -> None:
        codigo = _normalizar(self.valor, "El documento")
        if not re.fullmatch(r"(\d{8}|[XYZ]\d{7})[A-Z]", codigo):
            raise ValueError(f"El documento debe ser un DNI (12345678Z) o un NIE (X1234567L): {codigo}")
        # En el NIE la letra inicial vale X=0, Y=1, Z=2 y se antepone a los 7 dígitos.
        digitos = str("XYZ".index(codigo[0])) + codigo[1:8] if codigo[0] in "XYZ" else codigo[:8]
        numero = int(digitos)
        if codigo[-1] != self.LETRAS[numero % 23]:
            raise ValueError(f"La letra del documento {codigo} no es correcta")
        object.__setattr__(self, "valor", codigo)

    @property
    def es_nie(self) -> bool:
        """True si es un NIE (empieza por X, Y o Z); False si es un DNI."""
        return self.valor[0] in "XYZ"

    def __str__(self) -> str:
        return self.valor
