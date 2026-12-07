"""Esquemas de los avisos: registro, ajustes, plantillas, recordatorios y notificaciones push."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field

from ...aplicacion.avisos import Mensaje, Resumen
from ...dominio import limites
from ...dominio.notificaciones import (
    AjustesAvisos,
    Canal,
    EstadoAviso,
    Notificacion,
    PlantillaAviso,
    SuscripcionPush,
    TipoAviso,
)
from .comunes import Esquema, nombres


class NotificacionSalida(Esquema):
    """Un aviso del registro (nunca incluye el código de acceso)."""

    id: int
    socio_id: int
    socio_nombre: str
    tipo: nombres(TipoAviso)  # type: ignore[valid-type]
    tipo_etiqueta: str
    canal: nombres(Canal)  # type: ignore[valid-type]
    titulo: str | None = Field(description="Obra a la que se refiere, si la hay")
    destino: str
    estado: nombres(EstadoAviso)  # type: ignore[valid-type]
    creada: datetime
    intentos: int
    proximo_intento: datetime | None
    enviada: datetime | None
    ultimo_error: str | None = Field(description="Último fallo o motivo del descarte")

    @classmethod
    def desde(cls, n: Notificacion) -> NotificacionSalida:
        """Convierte una notificación.

        Args:
            n: Notificación del dominio.

        Returns:
            El esquema.
        """
        return cls(
            id=n.id,
            socio_id=n.socio.id,
            socio_nombre=n.socio.nombre_completo,
            tipo=n.tipo.name,
            tipo_etiqueta=n.tipo.etiqueta,
            canal=n.canal.name,
            titulo=n.datos.get("titulo"),
            destino=n.destino,
            estado=n.estado.name,
            creada=n.creada,
            intentos=n.intentos,
            proximo_intento=n.proximo_intento,
            enviada=n.enviada,
            ultimo_error=n.ultimo_error,
        )


class ResumenSalida(Esquema):
    """Estado general de los avisos."""

    activo: bool
    canales: list[nombres(Canal)]  # type: ignore[valid-type]
    pendientes: int
    fallidas: int
    enviadas_semana: int

    @classmethod
    def desde(cls, r: Resumen) -> ResumenSalida:
        """Convierte el resumen de la aplicación."""
        return cls(
            activo=r.activo,
            canales=[c.name for c in r.canales],
            pendientes=r.pendientes,
            fallidas=r.fallidas,
            enviadas_semana=r.enviadas_semana,
        )


class AjustesAvisosSalida(Esquema):
    """Ajustes de los avisos de la biblioteca."""

    activo: bool
    activo_desde: date | None = Field(description="Solo se avisa de lo ocurrido desde este día")
    hora_envio: int = Field(description="Hora (Madrid) de los recordatorios diarios")
    dias_antes_vencimiento: int
    dias_entre_retrasos: int
    max_avisos_retraso: int
    avisar_recoger: bool
    pie: str
    meses_conservar: int

    @classmethod
    def desde(cls, a: AjustesAvisos) -> AjustesAvisosSalida:
        """Convierte los ajustes."""
        return cls(
            activo=a.activo,
            activo_desde=a.activo_desde,
            hora_envio=a.hora_envio,
            dias_antes_vencimiento=a.dias_antes_vencimiento,
            dias_entre_retrasos=a.dias_entre_retrasos,
            max_avisos_retraso=a.max_avisos_retraso,
            avisar_recoger=a.avisar_recoger,
            pie=a.pie,
            meses_conservar=a.meses_conservar,
        )


class AjustesAvisosCambio(Esquema):
    """Cambios en los ajustes. Solo se tocan los campos enviados."""

    activo: bool | None = Field(None, description="true activa desde hoy; false pausa")
    hora_envio: int | None = None
    dias_antes_vencimiento: int | None = None
    dias_entre_retrasos: int | None = None
    max_avisos_retraso: int | None = None
    avisar_recoger: bool | None = None
    pie: str | None = Field(None, max_length=limites.PIE_AVISOS)
    meses_conservar: int | None = None


class PlantillaSalida(Esquema):
    """Texto de un tipo de aviso y los huecos que admite."""

    tipo: nombres(TipoAviso)  # type: ignore[valid-type]
    etiqueta: str
    desactivable: bool = Field(description="Si el socio puede dejar de recibirlo")
    huecos: list[str]
    asunto: str
    cuerpo: str
    texto_push: str
    activa: bool
    personalizada: bool = Field(description="true si la biblioteca cambió el texto original")

    @classmethod
    def desde(cls, p: PlantillaAviso, personalizada: bool) -> PlantillaSalida:
        """Convierte una plantilla."""
        return cls(
            tipo=p.tipo.name,
            etiqueta=p.tipo.etiqueta,
            desactivable=p.tipo.desactivable,
            huecos=list(p.tipo.huecos),
            asunto=p.asunto,
            cuerpo=p.cuerpo,
            texto_push=p.texto_push,
            activa=p.activa,
            personalizada=personalizada,
        )


class PlantillaCambio(Esquema):
    """Cambios en una plantilla. Solo se tocan los campos enviados."""

    asunto: str | None = Field(None, max_length=limites.ASUNTO_AVISO)
    cuerpo: str | None = Field(None, max_length=limites.CUERPO_AVISO)
    texto_push: str | None = Field(None, max_length=limites.TEXTO_PUSH)
    activa: bool | None = None


class VistaPreviaEntrada(Esquema):
    """Textos que se quieren probar (sin guardarlos)."""

    asunto: str = Field(max_length=limites.ASUNTO_AVISO)
    cuerpo: str = Field(max_length=limites.CUERPO_AVISO)
    texto_push: str = Field(max_length=limites.TEXTO_PUSH)


class MensajeSalida(Esquema):
    """Cómo queda un aviso con datos de ejemplo."""

    asunto: str
    texto: str
    texto_push: str

    @classmethod
    def desde(cls, m: Mensaje) -> MensajeSalida:
        """Convierte un mensaje."""
        return cls(asunto=m.asunto, texto=m.texto, texto_push=m.texto_push)


class PruebaEntrada(Esquema):
    """Destinatario del correo de prueba."""

    para: str = Field(max_length=limites.EMAIL, examples=["marta@biblioteca.es"])


class RecordatoriosCambio(Esquema):
    """Si el socio quiere los recordatorios opcionales (vence pronto, recoger mañana)."""

    activos: bool


class ClavesPush(Esquema):
    """Claves del navegador (las da ``PushSubscription.toJSON()``)."""

    p256dh: str = Field(max_length=limites.CLAVE_PUSH)
    auth: str = Field(max_length=limites.CLAVE_PUSH)


class SuscripcionCrear(Esquema):
    """Suscripción push del navegador del socio."""

    endpoint: str = Field(max_length=limites.ENDPOINT_PUSH)
    keys: ClavesPush
    dispositivo: str = Field(max_length=limites.DISPOSITIVO, examples=["Android · Chrome"])


class SuscripcionSalida(Esquema):
    """Dispositivo con las notificaciones activadas (sin claves)."""

    id: int
    dispositivo: str
    creada: datetime

    @classmethod
    def desde(cls, s: SuscripcionPush) -> SuscripcionSalida:
        """Convierte una suscripción."""
        return cls(id=s.id, dispositivo=s.dispositivo, creada=s.creada)


class ClavePublicaSalida(Esquema):
    """Clave pública VAPID para suscribirse, o null si el servidor no tiene push configurado."""

    clave: str | None
