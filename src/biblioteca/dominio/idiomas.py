"""Idiomas admitidos en el catálogo: código ISO 639-1 y su nombre en español.

Es la única lista de la aplicación: la API la publica (GET /vocabularios) y la interfaz
la muestra como desplegable, así nadie tiene que saberse los códigos. Para admitir un
idioma nuevo basta con añadirlo aquí.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any

from .validaciones import validar_texto

# Orden de presentación: lenguas de España, las más habituales en una biblioteca pública y el resto.
IDIOMAS = MappingProxyType(
    {
        "es": "Español",
        "ca": "Catalán",
        "gl": "Gallego",
        "eu": "Euskera",
        "en": "Inglés",
        "fr": "Francés",
        "de": "Alemán",
        "it": "Italiano",
        "pt": "Portugués",
        "ar": "Árabe",
        "zh": "Chino",
        "ro": "Rumano",
        "ru": "Ruso",
        "uk": "Ucraniano",
        "pl": "Polaco",
        "nl": "Neerlandés",
        "ja": "Japonés",
        "la": "Latín",
        "el": "Griego",
    }
)


def validar_idioma(valor: Any, campo: str = "El idioma") -> str:
    """Comprueba que el idioma es uno de los admitidos.

    Args:
        valor: Código ISO 639-1 (mayúsculas o minúsculas, con o sin espacios).
        campo: Nombre del campo para el mensaje de error.

    Returns:
        El código en minúsculas.

    Raises:
        TypeError: Si no es texto.
        ValueError: Si está vacío o no es un idioma admitido.
    """
    codigo = validar_texto(valor, campo).lower()
    if codigo not in IDIOMAS:
        raise ValueError(f"{campo} «{codigo}» no está en la lista de idiomas admitidos")
    return codigo
