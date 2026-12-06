"""Esquemas de socios, contacto y cuenta inicial."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import Field, SecretStr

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
    """Inscripción de un socio y, si se da contraseña, su cuenta de acceso."""

    nombre: str = Field(max_length=limites.NOMBRE)
    apellidos: str = Field(max_length=limites.APELLIDOS)
    documento: str = Field(examples=["12345678Z"])
    fecha_nacimiento: date
    contacto: ContactoEsquema
    contrasena_inicial: SecretStr | None = Field(
        None, min_length=limites.CONTRASENA_MINIMA, max_length=limites.CONTRASENA_MAXIMA,
        description="Si se indica, se crea su cuenta para consultar y renovar desde casa")
    email_acceso: str | None = Field(None, max_length=limites.EMAIL,
                                     description="Email de la cuenta. Por defecto, el de contacto")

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
    limite_prestamos: int
    estado: nombres(EstadoSocio)  # type: ignore[valid-type]
    suspendido_hasta: date | None
    fecha_alta: date
    caducidad_carnet: date
    multas_pendientes: Dinero
    contacto: ContactoEsquema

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
                   limite_prestamos=tipo.limite_prestamos, estado=socio.estado.name,
                   suspendido_hasta=socio.suspendido_hasta, fecha_alta=socio.fecha_alta,
                   caducidad_carnet=socio.caducidad_carnet, multas_pendientes=socio.multas_pendientes,
                   contacto=ContactoEsquema.desde(socio.contacto))


class SocioResumen(Esquema):
    """Socio en un listado breve (lista de espera, deudores)."""

    id: int
    nombre_completo: str

    @classmethod
    def desde(cls, socio: Socio) -> SocioResumen:
        """Resumen de un socio."""
        return cls(id=socio.id, nombre_completo=socio.nombre_completo)
