"""Informes: funciones puras que reciben datos y devuelven datos ordenados o texto.

Separadas de la Biblioteca para que el formato de salida pueda cambiar (texto en consola,
JSON en la API, CSV...) sin tocar las reglas de negocio. Cada informe tiene una función
que ordena y filtra los datos y otra que los pasa a texto. Nunca imprimen.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from ..dominio.pagos import Pago
from ..dominio.prestamos import Prestamo
from ..dominio.reservas import AvisoReserva
from ..dominio.socios import Socio
from ..dominio.utilidades import formatear_euros


def multa_total(historico: Iterable[Prestamo]) -> Decimal:
    """Suma todos los cargos generados, pagados o no.

    Args:
        historico: Préstamos a sumar; los que no tienen cargo no cuentan.

    Returns:
        Total de cargos en euros.
    """
    return sum((p.multa for p in historico if p.multa is not None), Decimal("0.00"))


def total_cobrado(pagos: Iterable[Pago]) -> Decimal:
    """Suma lo cobrado en los pagos.

    Args:
        pagos: Recibos a sumar.

    Returns:
        Total cobrado en euros.
    """
    return sum((p.importe for p in pagos), Decimal("0.00"))


def por_vencimiento(activos: Iterable[Prestamo]) -> tuple[Prestamo, ...]:
    """Ordena los préstamos abiertos: primero los que vencen antes.

    Args:
        activos: Préstamos sin devolver.

    Returns:
        Préstamos ordenados por fecha límite.
    """
    return tuple(sorted(activos, key=lambda p: p.fecha_limite))


def deudores(socios: Iterable[Socio]) -> tuple[Socio, ...]:
    """Socios con multas pendientes, de mayor a menor deuda.

    Args:
        socios: Socios a revisar; los que no deben nada no aparecen.

    Returns:
        Deudores ordenados por deuda (empates por apellidos y nombre).
    """
    # Empates por deuda resueltos por apellidos y nombre para que el informe sea determinista.
    return tuple(sorted((s for s in socios if s.tiene_multas),
                        key=lambda s: (-s.multas_pendientes, s.apellidos, s.nombre)))


def por_caducidad(avisos: Iterable[AvisoReserva]) -> tuple[AvisoReserva, ...]:
    """Ordena los avisos: primero los que caducan antes.

    Args:
        avisos: Avisos sin resolver.

    Returns:
        Avisos ordenados por fecha límite.
    """
    return tuple(sorted(avisos, key=lambda a: a.fecha_limite))


def _lista(titulo: str, vacio: str, lineas: list[str]) -> str:
    """Formato común de todos los informes: título y una línea por elemento, o mensaje de vacío."""
    return "\n".join([titulo, *(f"  - {linea}" for linea in lineas)]) if lineas else vacio


def informe_prestados(activos: Iterable[Prestamo]) -> str:
    """Lista los ejemplares prestados, primero los que vencen antes.

    Args:
        activos: Préstamos sin devolver.

    Returns:
        Informe en texto, o un mensaje si no hay préstamos.
    """
    return _lista(
        "Ejemplares prestados ahora:",
        "No hay ejemplares prestados.",
        [f"{p.ejemplar} -> {p.socio.nombre_completo} (límite {p.fecha_limite:%d/%m/%Y})"
         for p in por_vencimiento(activos)],
    )


def informe_deudores(socios: Iterable[Socio]) -> str:
    """Lista los socios con multas pendientes, de mayor a menor deuda.

    Args:
        socios: Socios a revisar; los que no deben nada no aparecen.

    Returns:
        Informe en texto, o un mensaje si nadie debe nada.
    """
    return _lista(
        "Socios con deuda:",
        "No hay socios con deuda.",
        [f"{s.nombre_completo}: {formatear_euros(s.multas_pendientes)}" for s in deudores(socios)],
    )


def informe_avisos(avisos: Iterable[AvisoReserva]) -> str:
    """Lista los avisos de reserva pendientes, primero los que caducan antes.

    Args:
        avisos: Avisos sin resolver.

    Returns:
        Informe en texto, o un mensaje si no hay avisos.
    """
    return _lista("Avisos de reserva pendientes:", "No hay avisos pendientes.",
                  [str(a) for a in por_caducidad(avisos)])


def informe_multa_total(historico: Iterable[Prestamo], pagos: Iterable[Pago] = ()) -> str:
    """Resume los cargos generados y lo cobrado.

    Args:
        historico: Préstamos cerrados.
        pagos: Recibos de pago. Por defecto, ninguno.

    Returns:
        Línea con el total de cargos y el total cobrado.
    """
    return (
        f"Cargos acumulados: {formatear_euros(multa_total(historico))} · "
        f"cobrado: {formatear_euros(total_cobrado(pagos))}"
    )
