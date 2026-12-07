"""Utilidades compartidas: dinero, zona horaria y fechas.

- El dinero se maneja con ``Decimal``: con ``float``, 0.1 + 0.2 != 0.3 y las multas no cuadran.
- "Hoy" se calcula en la zona de la biblioteca (Europe/Madrid), nunca con el reloj del
  servidor, que casi siempre está en UTC: entre las 00:00 y las 01:00/02:00 de Madrid
  el servidor seguiría en el día anterior y descuadraría plazos y multas.
- Las fechas llegan como parámetro (hoy por defecto) para poder probar retrasos.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, time, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from .validaciones import validar_fecha, validar_tipo

CENTIMO = Decimal("0.01")

# Biblioteca municipal: opera en un sitio fijo, así que la zona es una constante del dominio.
# En Windows ZoneInfo necesita el paquete tzdata (dependencia en pyproject.toml).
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


def inicio_del_dia(fecha: date) -> datetime:
    """Primer instante (00:00 en Madrid) de un día, en UTC.

    Args:
        fecha: Día de la biblioteca.

    Returns:
        Ese instante en UTC; sirve para filtrar por día cosas guardadas con hora.

    Raises:
        TypeError: Si no es una fecha.
    """
    return datetime.combine(validar_fecha(fecha, "La fecha"), time(), ZONA_HORARIA).astimezone(timezone.utc)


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


def sumar_meses(fecha: date, meses: int) -> date:
    """Suma (o resta, si es negativo) meses de calendario a una fecha.

    Si el día no existe en el mes de destino se usa el último de ese mes
    (31/03 menos un mes = 28/02 o 29/02; 29/02 más doce meses = 28/02).

    Args:
        fecha: Fecha de partida.
        meses: Meses a sumar; negativo para restar.

    Returns:
        La fecha resultante.
    """
    indice = fecha.year * 12 + fecha.month - 1 + meses
    anio, mes = divmod(indice, 12)
    return fecha.replace(year=anio, month=mes + 1, day=min(fecha.day, calendar.monthrange(anio, mes + 1)[1]))


def sumar_anios(fecha: date, anios: int) -> date:
    """Suma años de calendario a una fecha (el 29 de febrero pasa a 28 en años no bisiestos).

    Args:
        fecha: Fecha de partida.
        anios: Años a sumar; negativo para restar.

    Returns:
        La fecha resultante.
    """
    return sumar_meses(fecha, 12 * anios)


def anios_cumplidos(desde: date, hasta: date) -> int:
    """Años completos entre dos fechas (como la edad: se cumplen el mismo día y mes).

    Args:
        desde: Fecha inicial (nacimiento, alta...).
        hasta: Fecha de referencia.

    Returns:
        Años completos; negativo si `hasta` es anterior a `desde`.
    """
    cumplidos = (hasta.month, hasta.day) >= (desde.month, desde.day)
    return hasta.year - desde.year - (0 if cumplidos else 1)
