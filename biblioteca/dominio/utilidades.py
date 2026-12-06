"""Utilidades compartidas: dinero, zona horaria y fechas.

- El dinero se maneja con ``Decimal``: con ``float``, 0.1 + 0.2 != 0.3 y las multas no cuadran.
- "Hoy" se calcula en la zona de la biblioteca (Europe/Madrid), nunca con el reloj del
  servidor, que casi siempre está en UTC: entre las 00:00 y las 01:00/02:00 de Madrid
  el servidor seguiría en el día anterior y descuadraría plazos y multas.
- Las fechas llegan como parámetro (hoy por defecto) para poder probar retrasos.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from .validaciones import validar_fecha, validar_tipo

CENTIMO = Decimal("0.01")

# Biblioteca municipal: opera en un sitio fijo, así que la zona es una constante del dominio.
# En Windows ZoneInfo necesita el paquete tzdata (ver requirements.txt).
ZONA_HORARIA = ZoneInfo("Europe/Madrid")


def redondear(importe: Decimal) -> Decimal:
    """Redondea un importe a céntimos con el criterio comercial (0,005 → 0,01).

    Args:
        importe: Cantidad de dinero.

    Returns:
        El importe con dos decimales.
    """
    return importe.quantize(CENTIMO, ROUND_HALF_UP)


def formatear_euros(importe: Decimal) -> str:
    """Da formato español a un importe.

    Args:
        importe: Cantidad de dinero.

    Returns:
        El texto con coma decimal y símbolo del euro, p. ej. ``"2,50 €"``.
    """
    return f"{redondear(importe):.2f}".replace(".", ",") + " €"


def fecha_local(instante: datetime) -> date:
    """Convierte un instante a la fecha que corresponde en la biblioteca (Madrid).

    Args:
        instante: Momento con zona horaria (p. ej. en UTC).

    Returns:
        El día de Madrid en ese instante.

    Raises:
        TypeError: Si no es ``datetime``.
        ValueError: Si no lleva zona horaria: sin ella sería ambiguo.
    """
    validar_tipo(instante, datetime, "El instante")
    if instante.tzinfo is None or instante.utcoffset() is None:
        raise ValueError("El instante debe llevar zona horaria (p. ej. timezone.utc)")
    return instante.astimezone(ZONA_HORARIA).date()


def ahora_utc() -> datetime:
    """Lee el reloj. Es el único punto del paquete que lo hace; las pruebas lo sustituyen.

    Returns:
        El instante actual en UTC.
    """
    return datetime.now(timezone.utc)


def hoy() -> date:
    """Fecha de hoy en Madrid, sea cual sea la zona horaria del servidor.

    Returns:
        La fecha actual de la biblioteca.
    """
    return fecha_local(ahora_utc())


def fecha_o_hoy(fecha: date | None) -> date:
    """Normaliza un parámetro de fecha opcional.

    Args:
        fecha: Fecha indicada, o ``None`` para usar hoy (en Madrid).

    Returns:
        La fecha indicada o la de hoy.

    Raises:
        TypeError: Si no es ``date`` o si es ``datetime``.
    """
    if fecha is None:
        return hoy()
    return validar_fecha(fecha, "La fecha")
