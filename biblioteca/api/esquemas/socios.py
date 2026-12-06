"""Esquemas de socios, contacto y cuenta inicial."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import Field

from ...dominio import limites
from ...dominio.contacto import Contacto, Direccion
from ...dominio.socios import EstadoSocio, Socio, TipoSocio
from .comunes import Dinero, Esquema, nombres


class DireccionEsquema(Esquema):
    """Dirección postal en España."""

    via: str = Field(max_length=limites.VIA)
    numero: str = Field(max_length=limites.NUMERO_VIA)
    cp: str = Field(examples=["28013"])
    municipio: str = Field(max_length=limites.MUNICIPIO)
    provincia: str = Field(max_length=limites.PROVINCIA)


class ContactoEsquema(Esquema):
    """Datos de contacto."""

    email: str = Field(max_length=limites.EMAIL, examples=["ana@ejemplo.es"])
    telefono: str | None = Field(None, examples=["600000000"])
    direccion: DireccionEsquema | None = None

    def a_dominio(self) -> Contacto:
        """Contacto del dominio (valida email, teléfono y código postal)."""
        direccion = None if self.direccion is None else Direccion(**self.direccion.model_dump())
        return Contacto(self.email, self.telefono, direccion)

    @classmethod
    def desde(cls, contacto: Contacto) -> ContactoEsquema:
        """Esquema a partir del contacto del dominio."""
        d = contacto.direccion
        direccion = None if d is None else DireccionEsquema(via=d.via, numero=d.numero, cp=d.cp,
                                                             municipio=d.municipio, provincia=d.provincia)
        return cls(email=contacto.email, telefono=contacto.telefono, direccion=direccion)


class SocioCrear(Esquema):
    """Inscripción de un socio. Su acceso al portal se da después con un código de acceso."""

    nombre: str = Field(max_length=limites.NOMBRE)
    apellidos: str = Field(max_length=limites.APELLIDOS)
    documento: str = Field(examples=["12345678Z"])
    fecha_nacimiento: date
    contacto: ContactoEsquema

    def a_dominio(self) -> Socio:
        """Socio del dominio (valida documento, fechas...)."""
        return Socio(self.nombre, self.apellidos, self.documento, self.fecha_nacimiento, self.contacto.a_dominio())


class SocioCambios(Esquema):
    """Cambios de un socio. Renovar el carnet = enviar una nueva ``caducidad_carnet``."""

    nombre: str | None = Field(None, max_length=limites.NOMBRE)
    apellidos: str | None = Field(None, max_length=limites.APELLIDOS)
    fecha_nacimiento: date | None = None
    contacto: ContactoEsquema | None = None
    caducidad_carnet: date | None = None

    def a_cambios(self) -> dict[str, Any]:
        """Cambios enviados, con tipos del dominio."""
        cambios = self.model_dump(exclude_unset=True)
        if "contacto" in cambios:
            cambios["contacto"] = self.contacto.a_dominio() if self.contacto is not None else None
        return cambios


class SuspensionCrear(Esquema):
    """Suspensión de un socio."""

    hasta: date = Field(description="Último día de la suspensión (incluido)")


class SocioSalida(Esquema):
    """Ficha de un socio. Nunca incluye la contraseña ni su hash."""

    id: int
    numero_carnet: str
    nombre: str
    apellidos: str
    documento: str
    fecha_nacimiento: date
    tipo: nombres(TipoSocio)  # type: ignore[valid-type]
    estado: nombres(EstadoSocio)  # type: ignore[valid-type]
    suspendido_hasta: date | None
    fecha_alta: date
    caducidad_carnet: date
    multas_pendientes: Dinero
    contacto: ContactoEsquema
    recordatorios: bool = Field(description="Si quiere los recordatorios opcionales (vence pronto, recoger mañana)")

    @classmethod
    def desde(cls, socio: Socio) -> SocioSalida:
        """Construye la ficha de un socio (tipo calculado con la edad de hoy).

        Args:
            socio: Socio del dominio.

        Returns:
            El esquema.
        """
        tipo = socio.tipo()
        return cls(id=socio.id, numero_carnet=socio.numero_carnet, nombre=socio.nombre, apellidos=socio.apellidos,
                   documento=socio.documento.valor, fecha_nacimiento=socio.fecha_nacimiento, tipo=tipo.name,
                   estado=socio.estado.name,
                   suspendido_hasta=socio.suspendido_hasta, fecha_alta=socio.fecha_alta,
                   caducidad_carnet=socio.caducidad_carnet, multas_pendientes=socio.multas_pendientes,
                   contacto=ContactoEsquema.desde(socio.contacto), recordatorios=socio.recordatorios)


class SocioResumen(Esquema):
    """Socio en un listado breve (lista de espera, deudores)."""

    id: int
    nombre_completo: str

    @classmethod
    def desde(cls, socio: Socio) -> SocioResumen:
        """Resumen de un socio."""
        return cls(id=socio.id, nombre_completo=socio.nombre_completo)


class ContactoCambio(Esquema):
    """Lo que el socio puede corregir por sí mismo: email y teléfono (la dirección, en el mostrador)."""

    email: str = Field(max_length=limites.EMAIL)
    telefono: str | None = Field(None, max_length=20, description="9 cifras; vacío o null para quitarlo")


class CondicionesSalida(Esquema):
    """Condiciones de préstamo del socio hoy, con los beneficios de su nivel (ver /socios/{id}/fidelidad)."""

    limite_prestamos: int
    prestamos_abiertos: int
    renovaciones: int = Field(description="Renovaciones permitidas por préstamo")
    dias_para_aceptar: int = Field(description="Días para aceptar una copia apartada, contando el día en que toca")
    dias_para_recoger: int = Field(description="Días para recogerla tras aceptarla (con los extra de su nivel)")
    motivo: str = Field(description="De dónde salen, p. ej. 'socio adulto, nivel Gran lector'")
    nivel: str | None = Field(description="Nivel cuyos beneficios incluyen; vacío si no hay o están en pausa por un impedimento")
    plazos: dict[str, int] = Field(description="Días de préstamo por tipo de obra")


class ReservaDeSocioSalida(Esquema):
    """Una lista de espera del socio, con su puesto."""

    obra_id: int
    titulo: str
    tipo: str
    posicion: int
    en_cola: int
