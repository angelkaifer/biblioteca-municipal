"""Esquemas de socios, contacto y cuenta inicial."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import Field

from ...dominio import limites
from ...dominio.contacto import Contacto, Direccion
from ...dominio.identificadores import Documento
from ...dominio.socios import EstadoSocio, Socio, TipoSocio, Tutor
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
        direccion = (
            None
            if d is None
            else DireccionEsquema(via=d.via, numero=d.numero, cp=d.cp, municipio=d.municipio, provincia=d.provincia)
        )
        return cls(email=contacto.email, telefono=contacto.telefono, direccion=direccion)


class TutorEsquema(Esquema):
    """Madre, padre o tutor legal de un socio menor de 14 años (art. 7 LOPDGDD).

    Si tiene email, los avisos del menor le llegan a él hasta que el menor cumple 14 años.
    """

    nombre: str = Field(max_length=limites.NOMBRE_TUTOR, examples=["Marta Gil Romero"])
    documento: str = Field(examples=["20000000M"])
    relacion: str = Field(max_length=limites.RELACION, examples=["Madre"])
    email: str | None = Field(None, max_length=limites.EMAIL)
    telefono: str | None = Field(None, examples=["600000000"])

    def a_dominio(self) -> Tutor:
        """Tutor del dominio (valida el documento, el email y el teléfono)."""
        if self.telefono and not self.email:
            raise ValueError("El teléfono del tutor va con su email")
        contacto = Contacto(self.email, self.telefono or None) if self.email else None
        return Tutor(self.nombre, Documento(self.documento), self.relacion, contacto)

    @classmethod
    def desde(cls, tutor: Tutor | None) -> TutorEsquema | None:
        """Esquema a partir del tutor del dominio, o None."""
        if tutor is None:
            return None
        contacto = tutor.contacto
        return cls(
            nombre=tutor.nombre,
            documento=tutor.documento.valor,
            relacion=tutor.relacion,
            email=contacto.email if contacto else None,
            telefono=contacto.telefono if contacto else None,
        )


class SocioCrear(Esquema):
    """Inscripción de un socio. Su acceso al portal se da después con un código de acceso."""

    nombre: str = Field(max_length=limites.NOMBRE)
    apellidos: str = Field(max_length=limites.APELLIDOS)
    documento: str = Field(examples=["12345678Z"])
    fecha_nacimiento: date
    contacto: ContactoEsquema
    tutor: TutorEsquema | None = Field(None, description="Obligatorio si tiene menos de 14 años")

    def a_dominio(self) -> Socio:
        """Socio del dominio (valida documento, fechas...)."""
        tutor = None if self.tutor is None else self.tutor.a_dominio()
        return Socio(
            self.nombre, self.apellidos, self.documento, self.fecha_nacimiento, self.contacto.a_dominio(), tutor=tutor
        )


class SocioCambios(Esquema):
    """Cambios de un socio. Renovar el carnet = enviar una nueva ``caducidad_carnet``."""

    nombre: str | None = Field(None, max_length=limites.NOMBRE)
    apellidos: str | None = Field(None, max_length=limites.APELLIDOS)
    fecha_nacimiento: date | None = None
    contacto: ContactoEsquema | None = None
    caducidad_carnet: date | None = None
    tutor: TutorEsquema | None = Field(None, description="null lo quita (no a un menor de 14 años)")

    def a_cambios(self) -> dict[str, Any]:
        """Cambios enviados, con tipos del dominio."""
        cambios = self.model_dump(exclude_unset=True)
        if "contacto" in cambios:
            cambios["contacto"] = self.contacto.a_dominio() if self.contacto is not None else None
        if "tutor" in cambios:
            cambios["tutor"] = self.tutor.a_dominio() if self.tutor is not None else None
        return cambios


class SuspensionCrear(Esquema):
    """Suspensión de un socio."""

    hasta: date = Field(description="Último día de la suspensión (incluido)")


class SocioSalida(Esquema):
    """Ficha de un socio. Nunca incluye la contraseña ni su hash.

    Un socio anonimizado no tiene documento, nacimiento, contacto ni tutor: su tipo es el tramo
    de edad que tenía al anonimizarlo.
    """

    id: int
    numero_carnet: str
    nombre: str
    apellidos: str
    documento: str | None
    fecha_nacimiento: date | None
    tipo: nombres(TipoSocio)  # type: ignore[valid-type]
    estado: nombres(EstadoSocio)  # type: ignore[valid-type]
    suspendido_hasta: date | None
    fecha_alta: date
    caducidad_carnet: date
    multas_pendientes: Dinero
    contacto: ContactoEsquema | None
    recordatorios: bool = Field(description="Si quiere los recordatorios opcionales (vence pronto, recoger mañana)")
    tutor: TutorEsquema | None
    necesita_tutor: bool = Field(description="Menor de 14 años sin tutor registrado (alta anterior a exigirlo)")
    baja_el: date | None
    anonimizado_el: date | None

    @classmethod
    def desde(cls, socio: Socio) -> SocioSalida:
        """Construye la ficha de un socio (tipo calculado con la edad de hoy).

        Args:
            socio: Socio del dominio.

        Returns:
            El esquema.
        """
        contacto = socio.contacto
        return cls(
            id=socio.id,
            numero_carnet=socio.numero_carnet,
            nombre=socio.nombre,
            apellidos=socio.apellidos,
            documento=socio.documento.valor if socio.documento else None,
            fecha_nacimiento=socio.fecha_nacimiento,
            tipo=socio.tipo().name,
            estado=socio.estado.name,
            suspendido_hasta=socio.suspendido_hasta,
            fecha_alta=socio.fecha_alta,
            caducidad_carnet=socio.caducidad_carnet,
            multas_pendientes=socio.multas_pendientes,
            contacto=None if contacto is None else ContactoEsquema.desde(contacto),
            recordatorios=socio.recordatorios,
            tutor=TutorEsquema.desde(socio.tutor),
            necesita_tutor=socio.necesita_tutor(),
            baja_el=socio.baja_el,
            anonimizado_el=socio.anonimizado_el,
        )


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
    nivel: str | None = Field(
        description="Nivel cuyos beneficios incluyen; vacío si no hay o están en pausa por un impedimento"
    )
    plazos: dict[str, int] = Field(description="Días de préstamo por tipo de obra")


class ReservaDeSocioSalida(Esquema):
    """Una lista de espera del socio, con su puesto."""

    obra_id: int
    titulo: str
    tipo: str
    posicion: int
    en_cola: int
