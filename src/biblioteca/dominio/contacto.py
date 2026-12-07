"""Datos de contacto: objetos de valor inmutables (dataclass frozen) validados al crearse.

Cambiar el email de un socio es sustituir su Contacto por otro, no editar el existente:
así nadie modifica un contacto compartido sin pasar por la propiedad del Socio.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import limites
from .validaciones import validar_email, validar_opcional, validar_patron, validar_texto, validar_tipo


@dataclass(frozen=True, slots=True)
class Direccion:
    """Dirección postal en España.

    Args:
        via: Tipo y nombre de la vía (p. ej. "Calle Mayor").
        numero: Número, piso y puerta tal como se escriben (p. ej. "12, 3º B").
        cp: Código postal de 5 dígitos con provincia válida (01-52).
        municipio: Municipio.
        provincia: Provincia.

    Raises:
        TypeError: Si algún campo no es texto.
        ValueError: Si algún campo está vacío o el código postal no es válido.
    """

    via: str
    numero: str
    cp: str
    municipio: str
    provincia: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "via", validar_texto(self.via, "La vía", limites.VIA))
        object.__setattr__(self, "numero", validar_texto(self.numero, "El número", limites.NUMERO_VIA))
        # CP español: 5 dígitos y provincia 01-52.
        cp = validar_patron(self.cp, r"(0[1-9]|[1-4]\d|5[0-2])\d{3}", "El código postal", "5 dígitos, 01000-52999")
        object.__setattr__(self, "cp", cp)
        object.__setattr__(self, "municipio", validar_texto(self.municipio, "El municipio", limites.MUNICIPIO))
        object.__setattr__(self, "provincia", validar_texto(self.provincia, "La provincia", limites.PROVINCIA))

    def __str__(self) -> str:
        """Devuelve la dirección en una línea.

        Returns:
            Texto "vía número, CP municipio (provincia)".
        """
        return f"{self.via} {self.numero}, {self.cp} {self.municipio} ({self.provincia})"


@dataclass(frozen=True, slots=True)
class Contacto:
    """Datos de contacto de un socio.

    Args:
        email: Correo electrónico; se guarda en minúsculas.
        telefono: Teléfono español de 9 cifras; admite espacios y el prefijo +34,
            que se eliminan al guardarlo. Opcional.
        direccion: Dirección postal. Opcional.

    Raises:
        TypeError: Si un campo no es del tipo esperado.
        ValueError: Si el email o el teléfono no tienen un formato válido.
    """

    email: str
    telefono: str | None = None
    direccion: Direccion | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "email", validar_email(self.email, "El email", limites.EMAIL))
        if self.telefono is not None:
            # Se guarda sin espacios ni prefijo para comparar y buscar sin ambigüedad.
            limpio = validar_texto(self.telefono, "El teléfono").replace(" ", "").removeprefix("+34")
            telefono = validar_patron(limpio, r"[6789]\d{8}", "El teléfono", "9 cifras, empieza por 6, 7, 8 o 9")
            object.__setattr__(self, "telefono", telefono)
        validar_opcional(self.direccion, validar_tipo, Direccion, "La dirección")

    def __str__(self) -> str:
        """Devuelve los datos presentes separados por " · ".

        Returns:
            Email, teléfono y dirección, omitiendo los que falten.
        """
        return " · ".join(str(p) for p in (self.email, self.telefono, self.direccion) if p)
