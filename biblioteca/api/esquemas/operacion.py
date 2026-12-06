"""Esquemas de la operación diaria: préstamos, reservas, avisos y pagos."""

from __future__ import annotations

from datetime import date

from pydantic import Field

from ...dominio import limites
from ...dominio.ejemplares import EstadoFisico
from ...dominio.pagos import Pago
from ...dominio.prestamos import Prestamo
from ...dominio.reservas import AvisoReserva
from .comunes import Dinero, Esquema, nombres


class PrestamoCrear(Esquema):
    """Préstamo en el mostrador. La fecha la pone el servidor (hoy en Madrid)."""

    socio_id: int
    codigo_barras: str = Field(max_length=limites.CODIGO_BARRAS, examples=["QJ-0001"])


class DevolucionCrear(Esquema):
    """Devolución. Si la copia vuelve peor, se indica su estado (dañada = se cobra su reposición)."""

    estado: nombres(EstadoFisico) | None = None  # type: ignore[valid-type]

    def a_dominio(self) -> EstadoFisico | None:
        """Estado del dominio, o None si no cambia."""
        return None if self.estado is None else EstadoFisico[self.estado]


class PrestamoSalida(Esquema):
    """Préstamo, abierto o cerrado."""

    codigo_barras: str
    obra_id: int
    titulo: str
    socio_id: int
    fecha_salida: date
    fecha_limite: date
    renovado: bool
    desde_lista: bool = Field(description="Prestado solo al quedar libre, por ser el primero de la lista de espera")
    fecha_devolucion: date | None
    estado_al_devolver: nombres(EstadoFisico) | None  # type: ignore[valid-type]
    cargo: Dinero | None = Field(description="Multa o reposición cobrada al devolver")
    motivo_no_renovar: str | None = Field(
        None, description="Solo en los listados del socio: por qué no se puede renovar ahora (vacío = se puede)")

    @classmethod
    def desde(cls, prestamo: Prestamo, motivo_no_renovar: str | None = None) -> PrestamoSalida:
        """Construye la salida de un préstamo.

        Args:
            prestamo: Préstamo del dominio.
            motivo_no_renovar: Por qué no se puede renovar, si se ha calculado.

        Returns:
            La salida.
        """
        estado = prestamo.estado_al_devolver
        return cls(codigo_barras=prestamo.ejemplar.codigo_barras, obra_id=prestamo.obra.id,
                   titulo=prestamo.obra.titulo, socio_id=prestamo.socio.id, fecha_salida=prestamo.fecha_salida,
                   fecha_limite=prestamo.fecha_limite, renovado=prestamo.renovado, desde_lista=prestamo.desde_lista,
                   fecha_devolucion=prestamo.fecha_devolucion, estado_al_devolver=None if estado is None else estado.name,
                   cargo=prestamo.multa, motivo_no_renovar=motivo_no_renovar)


class PrestadoSalida(PrestamoSalida):
    """Préstamo abierto en el informe del personal: con el nombre de quien lo tiene."""

    socio_nombre: str
    dias_retraso: int

    @classmethod
    def desde(cls, prestamo: Prestamo) -> PrestadoSalida:
        """Construye la línea del informe."""
        return cls(**PrestamoSalida.desde(prestamo).model_dump(), socio_nombre=prestamo.socio.nombre_completo,
                   dias_retraso=prestamo.retraso())


class ReservaCrear(Esquema):
    """Apuntarse a la lista de espera de una obra. Un socio se apunta a sí mismo."""

    obra_id: int
    socio_id: int | None = Field(None, description="Obligatorio para el personal; un socio no lo envía")


class ReservaSalida(Esquema):
    """Puesto en la lista de espera."""

    obra_id: int
    socio_id: int
    posicion: int


class AvisoSalida(Esquema):
    """Copia apartada para un socio, pendiente de que decida."""

    codigo_barras: str
    obra_id: int
    titulo: str
    socio_id: int
    socio_nombre: str
    fecha: date
    fecha_limite: date
    motivo: str

    @classmethod
    def desde(cls, aviso: AvisoReserva) -> AvisoSalida:
        """Construye la salida de un aviso."""
        return cls(codigo_barras=aviso.ejemplar.codigo_barras, obra_id=aviso.ejemplar.obra.id,
                   titulo=aviso.ejemplar.obra.titulo, socio_id=aviso.socio.id,
                   socio_nombre=aviso.socio.nombre_completo, fecha=aviso.fecha,
                   fecha_limite=aviso.fecha_limite, motivo=aviso.motivo)


class PagoCrear(Esquema):
    """Cobro de deuda (total o parcial)."""

    importe: Dinero = Field(gt=0)
    concepto: str = Field("Multas por retraso", max_length=limites.CONCEPTO)


class PagoSalida(Esquema):
    """Recibo."""

    socio_id: int
    importe: Dinero
    fecha: date
    concepto: str

    @classmethod
    def desde(cls, pago: Pago) -> PagoSalida:
        """Construye la salida de un recibo."""
        return cls(socio_id=pago.socio.id, importe=pago.importe, fecha=pago.fecha, concepto=pago.concepto)
