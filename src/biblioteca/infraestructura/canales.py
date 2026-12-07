"""Adaptadores de envío de avisos: email (SMTP), notificaciones push (Web Push), consola y memoria.

Todos cumplen ``aplicacion.avisos.CanalAviso``. Los errores que lanzan nunca llevan contraseñas
ni claves: el texto acaba en el registro de mensajes que ve el personal.
"""

from __future__ import annotations

import json
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from enum import Enum
from html import escape

import requests
from pywebpush import WebPushException, webpush

from ..aplicacion.avisos import ErrorEnvio, Mensaje, SuscripcionCaducada
from ..dominio.notificaciones import Canal, SuscripcionPush
from ..dominio.validaciones import validar_email, validar_entero, validar_texto, validar_tipo

registro = logging.getLogger("biblioteca.avisos")

LARGO_ERROR = 200  # Lo que se guarda de la respuesta del servidor remoto.


class SeguridadSmtp(Enum):
    """Cómo se protege la conexión con el servidor de correo."""

    STARTTLS = "starttls"  # Puerto 587: conexión normal que pasa a cifrada.
    SSL = "ssl"  # Puerto 465: cifrada desde el principio.
    NINGUNA = "ninguna"  # Solo para un servidor de pruebas local (Mailpit).


def _texto_html(texto: str, enlace: str) -> str:
    """Versión HTML del texto: escapada (ningún dato del socio se interpreta como HTML)."""
    parrafos = "".join(f"<p>{escape(p).replace(chr(10), '<br>')}</p>" for p in texto.split("\n\n"))
    return (
        f'<!DOCTYPE html><html lang="es"><body style="font-family:sans-serif;line-height:1.5">{parrafos}'
        f'<p><a href="{escape(enlace, quote=True)}">Abrir Mi biblioteca</a></p></body></html>'
    )


class CanalEmailSmtp:
    """Envía los avisos por email a través de un servidor SMTP.

    Abre una conexión por mensaje: los avisos salen en tandas pequeñas y así un corte de red
    no deja una conexión rota a medias.

    Args:
        host: Servidor SMTP.
        puerto: Puerto (587 con STARTTLS, 465 con SSL, 1025 en Mailpit).
        seguridad: Cifrado de la conexión.
        remitente: Dirección del "De:" (p. ej. avisos@biblioteca.ejemplo.es).
        usuario: Usuario del servidor, o None si no pide autenticación.
        clave: Contraseña del servidor, o None.
        tiempo_espera: Segundos máximos de espera por operación.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si algún valor no es válido, o si se pide usuario y contraseña sin cifrado.
    """

    canal = Canal.EMAIL

    def __init__(
        self,
        host: str,
        puerto: int,
        seguridad: SeguridadSmtp,
        remitente: str,
        *,
        usuario: str | None = None,
        clave: str | None = None,
        tiempo_espera: int = 20,
    ) -> None:
        self._host = validar_texto(host, "El servidor SMTP")
        self._puerto = validar_entero(puerto, "El puerto SMTP", 1, 65535)
        self._seguridad = validar_tipo(seguridad, SeguridadSmtp, "La seguridad SMTP")
        self._remitente = validar_email(remitente, "El remitente")
        if (usuario is None) != (clave is None):
            raise ValueError("El usuario y la contraseña SMTP van juntos: los dos o ninguno")
        if usuario is not None and seguridad is SeguridadSmtp.NINGUNA:
            # La contraseña viajaría sin cifrar por la red.
            raise ValueError("Con usuario y contraseña la conexión SMTP debe ir cifrada (starttls o ssl)")
        self._usuario, self._clave = usuario, clave
        self._espera = validar_entero(tiempo_espera, "El tiempo de espera", 1, 120)

    def componer(self, destino: str, mensaje: Mensaje) -> EmailMessage:
        """Construye el email (texto plano y HTML).

        Args:
            destino: Dirección del socio.
            mensaje: Textos ya rellenados.

        Returns:
            El email listo para enviar.
        """
        correo = EmailMessage()
        correo["Subject"] = mensaje.asunto
        correo["From"] = formataddr((mensaje.remitente, self._remitente))
        correo["To"] = destino
        correo["Message-ID"] = make_msgid(domain=self._remitente.rsplit("@", 1)[1])
        correo.set_content(mensaje.texto)
        correo.add_alternative(_texto_html(mensaje.texto, mensaje.enlace), subtype="html")
        return correo

    def _conectar(self) -> smtplib.SMTP:
        contexto = ssl.create_default_context()
        if self._seguridad is SeguridadSmtp.SSL:
            return smtplib.SMTP_SSL(self._host, self._puerto, timeout=self._espera, context=contexto)
        conexion = smtplib.SMTP(self._host, self._puerto, timeout=self._espera)
        if self._seguridad is SeguridadSmtp.STARTTLS:
            conexion.starttls(context=contexto)
        return conexion

    def enviar(self, destino: str | SuscripcionPush, mensaje: Mensaje) -> None:
        """Envía un email.

        Args:
            destino: Dirección del socio.
            mensaje: Textos ya rellenados.

        Raises:
            ErrorEnvio: Si el servidor no lo acepta (definitivo si rechaza la dirección o responde 5xx).
        """
        correo = self.componer(validar_email(destino, "El destino"), mensaje)
        try:
            with self._conectar() as conexion:
                if self._usuario is not None:
                    conexion.login(self._usuario, self._clave or "")
                conexion.send_message(correo)
        except smtplib.SMTPRecipientsRefused as error:
            codigo, respuesta = next(iter(error.recipients.values()))
            raise ErrorEnvio(
                f"El servidor rechaza la dirección ({codigo} {_respuesta(respuesta)})", definitivo=codigo >= 500
            ) from None
        except smtplib.SMTPAuthenticationError as error:
            # No es culpa del socio: se reintenta cuando se corrija la configuración.
            raise ErrorEnvio(f"Usuario o contraseña SMTP incorrectos ({error.smtp_code})") from None
        except smtplib.SMTPResponseException as error:
            raise ErrorEnvio(
                f"El servidor de correo respondió {error.smtp_code} {_respuesta(error.smtp_error)}",
                definitivo=error.smtp_code >= 500,
            ) from None
        except (smtplib.SMTPException, OSError) as error:
            raise ErrorEnvio(f"No se pudo hablar con el servidor de correo: {type(error).__name__}") from None


def _respuesta(texto: bytes | str) -> str:
    if isinstance(texto, bytes):
        texto = texto.decode("utf-8", "replace")
    return texto[:LARGO_ERROR]


class CanalPush:
    """Envía notificaciones push a los navegadores suscritos (Web Push con claves VAPID).

    Args:
        clave_privada: Clave privada VAPID (base64url, la que genera ``claves-push``).
        contacto: "mailto:..." o "https://..." para que el servicio push pueda avisar de problemas.
        caducidad_horas: Cuánto guarda el servicio push el aviso si el móvil está apagado.
        tiempo_espera: Segundos máximos de espera.

    Raises:
        TypeError: Si algún argumento no es del tipo esperado.
        ValueError: Si la clave está vacía o el contacto no empieza por mailto: o https://.
    """

    canal = Canal.PUSH

    def __init__(
        self, clave_privada: str, contacto: str, *, caducidad_horas: int = 24, tiempo_espera: int = 10
    ) -> None:
        self._clave = validar_texto(clave_privada, "La clave privada VAPID")
        self._contacto = validar_texto(contacto, "El contacto VAPID")
        if not self._contacto.startswith(("mailto:", "https://")):
            raise ValueError("El contacto VAPID debe empezar por mailto: o https://")
        self._ttl = validar_entero(caducidad_horas, "La caducidad", 1, 672) * 3600
        self._espera = validar_entero(tiempo_espera, "El tiempo de espera", 1, 60)

    @staticmethod
    def contenido(mensaje: Mensaje) -> str:
        """Lo que recibe el service worker del navegador.

        Args:
            mensaje: Textos ya rellenados.

        Returns:
            JSON con title, body y url.
        """
        return json.dumps(
            {"title": mensaje.asunto, "body": mensaje.texto_push, "url": mensaje.enlace}, ensure_ascii=False
        )

    def enviar(self, destino: str | SuscripcionPush, mensaje: Mensaje) -> None:
        """Envía una notificación a un dispositivo.

        Args:
            destino: Suscripción del dispositivo.
            mensaje: Textos ya rellenados.

        Raises:
            SuscripcionCaducada: Si el servicio push dice que el dispositivo ya no existe (404/410).
            ErrorEnvio: Si no se pudo entregar.
        """
        suscripcion = validar_tipo(destino, SuscripcionPush, "El destino")
        try:
            webpush(
                {"endpoint": suscripcion.endpoint, "keys": {"p256dh": suscripcion.p256dh, "auth": suscripcion.auth}},
                data=self.contenido(mensaje),
                vapid_private_key=self._clave,
                vapid_claims={"sub": self._contacto},  # Diccionario nuevo: webpush le añade aud y exp.
                ttl=self._ttl,
                timeout=self._espera,
            )
        except WebPushException as error:
            estado = error.response.status_code if error.response is not None else None
            if estado in (404, 410):
                raise SuscripcionCaducada() from None
            definitivo = estado is not None and 400 <= estado < 500 and estado not in (408, 429)
            raise ErrorEnvio(f"El servicio push respondió {estado or 'con un error'}", definitivo=definitivo) from None
        except requests.RequestException as error:
            raise ErrorEnvio(f"No se pudo hablar con el servicio push: {type(error).__name__}") from None


class CanalConsola:
    """Escribe los avisos en el registro en vez de enviarlos (desarrollo).

    Ojo: el registro incluye el texto completo, también los códigos de acceso.

    Args:
        canal: Canal que simula (por defecto, email).
    """

    def __init__(self, canal: Canal = Canal.EMAIL) -> None:
        self.canal = validar_tipo(canal, Canal, "El canal")

    def enviar(self, destino: str | SuscripcionPush, mensaje: Mensaje) -> None:
        """Escribe el mensaje en el registro.

        Args:
            destino: Email o suscripción.
            mensaje: Textos ya rellenados.
        """
        para = destino.dispositivo if isinstance(destino, SuscripcionPush) else destino
        registro.info("[%s] Para: %s | %s\n%s", self.canal.value, para, mensaje.asunto, mensaje.texto)


class CanalEnMemoria:
    """Guarda los mensajes en una lista (pruebas). Puede simular fallos.

    Args:
        canal: Canal que simula.

    Attributes:
        enviados: Pares (destino, mensaje) entregados, en orden.
        fallo: Error que lanzará cada envío mientras no sea None.
        fallos: Error para un destino concreto (email o endpoint).
    """

    def __init__(self, canal: Canal = Canal.EMAIL) -> None:
        self.canal = validar_tipo(canal, Canal, "El canal")
        self.enviados: list[tuple[str | SuscripcionPush, Mensaje]] = []
        self.fallo: ErrorEnvio | None = None
        self.fallos: dict[str, ErrorEnvio] = {}

    def enviar(self, destino: str | SuscripcionPush, mensaje: Mensaje) -> None:
        """Guarda el mensaje o lanza el fallo configurado.

        Args:
            destino: Email o suscripción.
            mensaje: Textos ya rellenados.

        Raises:
            ErrorEnvio: El fallo configurado, si lo hay.
        """
        clave = destino.endpoint if isinstance(destino, SuscripcionPush) else destino
        fallo = self.fallos.get(clave, self.fallo)
        if fallo is not None:
            raise fallo
        self.enviados.append((destino, mensaje))
