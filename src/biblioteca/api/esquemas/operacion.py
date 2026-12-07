"""Esquemas de la operación diaria: préstamos, reservas, avisos y pagos."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from ...aplicacion.servicio import DIAS_SIN_CONEXION
from ...dominio import limites
from ...dominio.ejemplares import EstadoFisico
from ...dominio.pagos import Pago
from ...dominio.prestamos import Prestamo
from ...dominio.reservas import MAX_DIAS_PLAZO, AjustesReservas, AvisoReserva
from .comunes import Dinero, Esquema, nombres

DESCRIPCION_FECHA = (
    "Solo para operaciones hechas sin conexión con el servidor: su día real (hasta "
    f"{DIAS_SIN_CONEXION} días atrás). Sin ella, hoy en Madrid."
)


class PrestamoCrear(Esquema):
    """Préstamo en el mostrador. La fecha la pone el servidor (hoy en Madrid) salvo si se hizo sin conexión."""

    socio_id: int
    codigo_barras: str = Field(max_length=limites.CODIGO_BARRAS, examples=["QJ-0001"])
    fecha: date | None = Field(default=None, description=DESCRIPCION_FECHA)


class DevolucionCrear(Esquema):
    """Devolución. Si la copia vuelve peor, se indica su estado (dañada = se cobra su reposición)."""

    estado: nombres(EstadoFisico) | None = None  # type: ignore[valid-type]
    fecha: date | None = Field(default=None, description=DESCRIPCION_FECHA)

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
    renovaciones: int = Field(description="Veces que se ha renovado")
    desde_lista: bool = Field(description="Recogida de una copia que se le apartó por su turno en la lista de espera")
    fecha_devolucion: date | None
    estado_al_devolver: nombres(EstadoFisico) | None  # type: ignore[valid-type]
    cargo: Dinero | None = Field(description="Multa o reposición cobrada al devolver")
    motivo_no_renovar: str | None = Field(
        None, description="Solo en los listados del socio: por qué no se puede renovar ahora (vacío = se puede)"
    )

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
        return cls(
            codigo_barras=prestamo.ejemplar.codigo_barras,
            obra_id=prestamo.obra.id,
            titulo=prestamo.obra.titulo,
            socio_id=prestamo.socio.id,
            fecha_salida=prestamo.fecha_salida,
            fecha_limite=prestamo.fecha_limite,
            renovaciones=prestamo.renovaciones,
            desde_lista=prestamo.desde_lista,
            fecha_devolucion=prestamo.fecha_devolucion,
            estado_al_devolver=None if estado is None else estado.name,
            cargo=prestamo.multa,
            motivo_no_renovar=motivo_no_renovar,
        )


class PrestadoSalida(PrestamoSalida):
    """Préstamo abierto en el informe del personal: con el nombre de quien lo tiene."""

    socio_nombre: str
    dias_retraso: int

    @classmethod
    def desde(cls, prestamo: Prestamo, motivo_no_renovar: str | None = None) -> PrestadoSalida:
        """Construye la línea del informe.

        Args:
            prestamo: Préstamo abierto.
            motivo_no_renovar: Por qué no se puede renovar, o None.

        Returns:
            La línea, con el nombre del socio y los días de retraso.
        """
        return cls(
            **PrestamoSalida.desde(prestamo, motivo_no_renovar).model_dump(),
            socio_nombre=prestamo.socio.nombre_completo,
            dias_retraso=prestamo.retraso(),
        )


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
    """Copia apartada para un socio por su turno en la lista de espera."""

    codigo_barras: str
    obra_id: int
    titulo: str
    socio_id: int
    socio_nombre: str
    fecha: date = Field(description="Día en que le tocó")
    estado: Literal["POR_DECIDIR", "ACEPTADO"] = Field(description="Por decidir, o aceptado y pendiente de recoger")
    aceptado_el: date | None
    fecha_limite: date = Field(description="Último día para aceptar o, si ya aceptó, para recoger")
    dias_restantes: int = Field(description="Días que quedan del plazo, contando hoy")
    impedimento: str | None = Field(None, description="Qué tiene que resolver antes de recogerla, si algo")

    @classmethod
    def desde(cls, aviso: AvisoReserva, impedimento: str | None = None) -> AvisoSalida:
        """Construye la salida de un aviso.

        Args:
            aviso: Aviso del dominio.
            impedimento: Por qué no podría recogerla hoy, si lo sabe quien llama.

        Returns:
            El esquema.
        """
        return cls(
            codigo_barras=aviso.ejemplar.codigo_barras,
            obra_id=aviso.ejemplar.obra.id,
            titulo=aviso.ejemplar.obra.titulo,
            socio_id=aviso.socio.id,
            socio_nombre=aviso.socio.nombre_completo,
            fecha=aviso.fecha,
            estado="ACEPTADO" if aviso.aceptado else "POR_DECIDIR",
            aceptado_el=aviso.aceptado_el,
            fecha_limite=aviso.fecha_limite,
            dias_restantes=aviso.dias_restantes(),
            impedimento=impedimento,
        )


class PlazosReservaSalida(Esquema):
    """Plazos de la lista de espera de la biblioteca."""

    dias_para_aceptar: int = Field(description="Días para aceptar, contando el día en que le toca")
    dias_para_recoger: int = Field(description="Días para recogerla tras aceptar")

    @classmethod
    def desde(cls, ajustes: AjustesReservas) -> PlazosReservaSalida:
        """Construye la salida de los plazos."""
        return cls(dias_para_aceptar=ajustes.dias_para_aceptar, dias_para_recoger=ajustes.dias_para_recoger)


class PlazosReservaCambio(Esquema):
    """Cambio de los plazos (solo los campos enviados)."""

    dias_para_aceptar: int | None = Field(None, ge=1, le=MAX_DIAS_PLAZO)
    dias_para_recoger: int | None = Field(None, ge=1, le=MAX_DIAS_PLAZO)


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
