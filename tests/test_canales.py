"""Adaptadores de envío: SMTP (con un servidor falso), Web Push (con webpush simulado) y consola."""

import json
import logging
import smtplib
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pywebpush import WebPushException

import fabricas as f
from biblioteca.aplicacion.avisos import ErrorEnvio, Mensaje, SuscripcionCaducada
from biblioteca.dominio.notificaciones import Canal, SuscripcionPush
from biblioteca.infraestructura import canales
from biblioteca.infraestructura.canales import CanalConsola, CanalEmailSmtp, CanalPush, SeguridadSmtp

MENSAJE = Mensaje(
    "Tu préstamo vence el 22/12/2026",
    "Hola, Ana <script>:\n\nVence pronto.\nUn saludo",
    "Vence pronto",
    "https://biblioteca.ejemplo.es/mi/#/prestamos",
    "Biblioteca del barrio",
)


class ServidorFalso:
    """Sustituye a smtplib.SMTP / SMTP_SSL y apunta lo que se le pide."""

    ultimo: "ServidorFalso | None" = None
    error: Exception | None = None

    def __init__(self, host, puerto, timeout=None, context=None):
        self.host, self.puerto, self.cifrado, self.login_con, self.enviados = (
            host,
            puerto,
            context is not None,
            None,
            [],
        )
        ServidorFalso.ultimo = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context):
        self.cifrado = True

    def login(self, usuario, clave):
        self.login_con = (usuario, clave)

    def send_message(self, correo):
        if ServidorFalso.error is not None:
            raise ServidorFalso.error
        self.enviados.append(correo)


@pytest.fixture
def servidor(monkeypatch):
    ServidorFalso.ultimo, ServidorFalso.error = None, None
    monkeypatch.setattr(smtplib, "SMTP", ServidorFalso)
    monkeypatch.setattr(smtplib, "SMTP_SSL", ServidorFalso)
    return ServidorFalso


def smtp(**cambios):
    datos = {
        "host": "smtp.ejemplo.es",
        "puerto": 587,
        "seguridad": SeguridadSmtp.STARTTLS,
        "remitente": "avisos@biblioteca.ejemplo.es",
        "usuario": "avisos",
        "clave": "secreta",
    } | cambios
    return CanalEmailSmtp(**datos)


# ------------------------------------------------------------ SMTP
def test_email_con_starttls_y_login(servidor):
    smtp().enviar("ana@ejemplo.es", MENSAJE)
    conexion = servidor.ultimo
    assert conexion.cifrado and conexion.login_con == ("avisos", "secreta")
    (correo,) = conexion.enviados
    assert correo["To"] == "ana@ejemplo.es" and correo["Subject"] == MENSAJE.asunto
    assert correo["From"] == "Biblioteca del barrio <avisos@biblioteca.ejemplo.es>"
    texto, html = correo.get_body(("plain",)).get_content(), correo.get_body(("html",)).get_content()
    assert "Hola, Ana <script>:" in texto
    assert "&lt;script&gt;" in html and "<script>" not in html  # Nada del socio se interpreta como HTML.
    assert 'href="https://biblioteca.ejemplo.es/mi/#/prestamos"' in html


def test_mailpit_sin_cifrado_ni_login(servidor):
    smtp(host="mailpit", puerto=1025, seguridad=SeguridadSmtp.NINGUNA, usuario=None, clave=None).enviar(
        "ana@ejemplo.es", MENSAJE
    )
    assert not servidor.ultimo.cifrado and servidor.ultimo.login_con is None


def test_no_se_admite_contrasena_sin_cifrado():
    with pytest.raises(ValueError, match="cifrada"):
        smtp(seguridad=SeguridadSmtp.NINGUNA)
    with pytest.raises(ValueError, match="van juntos"):
        smtp(clave=None)


@pytest.mark.parametrize(
    "error, definitivo, texto",
    [
        (smtplib.SMTPRecipientsRefused({"ana@ejemplo.es": (550, b"No such user")}), True, "rechaza la dirección (550"),
        (smtplib.SMTPRecipientsRefused({"ana@ejemplo.es": (450, b"Mailbox busy")}), False, "(450"),
        (smtplib.SMTPAuthenticationError(535, b"Bad credentials"), False, "contraseña SMTP incorrectos"),
        (smtplib.SMTPDataError(554, b"Spam"), True, "respondió 554 Spam"),
        (smtplib.SMTPDataError(421, b"Try later"), False, "respondió 421"),
        (TimeoutError(), False, "TimeoutError"),
    ],
)
def test_errores_smtp(servidor, error, definitivo, texto):
    servidor.error = error
    with pytest.raises(ErrorEnvio, match=texto.replace("(", r"\(")) as capturado:
        smtp().enviar("ana@ejemplo.es", MENSAJE)
    assert capturado.value.definitivo is definitivo
    assert "secreta" not in str(capturado.value)


# ------------------------------------------------------------ Push
@pytest.fixture
def suscripcion():
    return SuscripcionPush(
        f.socio(), "https://push.ejemplo.es/abc", "BNcR", "c2Vj", "Android", datetime(2026, 12, 1, tzinfo=timezone.utc)
    )


def test_push_envia_titulo_texto_y_enlace(monkeypatch, suscripcion):
    llamadas = []
    monkeypatch.setattr(canales, "webpush", lambda info, **kw: llamadas.append((info, kw)))
    CanalPush("clave-privada", "mailto:avisos@biblioteca.ejemplo.es").enviar(suscripcion, MENSAJE)
    ((info, kw),) = llamadas
    assert info == {"endpoint": "https://push.ejemplo.es/abc", "keys": {"p256dh": "BNcR", "auth": "c2Vj"}}
    assert json.loads(kw["data"]) == {"title": MENSAJE.asunto, "body": "Vence pronto", "url": MENSAJE.enlace}
    assert kw["vapid_claims"] == {"sub": "mailto:avisos@biblioteca.ejemplo.es"} and kw["ttl"] == 86400


def _falla_con(estado):
    def webpush(info, **kw):
        raise WebPushException("fallo", response=SimpleNamespace(status_code=estado) if estado else None)

    return webpush


@pytest.mark.parametrize(
    "estado, error, definitivo",
    [
        (410, SuscripcionCaducada, True),
        (404, SuscripcionCaducada, True),
        (400, ErrorEnvio, True),
        (429, ErrorEnvio, False),
        (503, ErrorEnvio, False),
        (None, ErrorEnvio, False),
    ],
)
def test_errores_push(monkeypatch, suscripcion, estado, error, definitivo):
    monkeypatch.setattr(canales, "webpush", _falla_con(estado))
    with pytest.raises(error) as capturado:
        CanalPush("clave-privada", "mailto:a@b.es").enviar(suscripcion, MENSAJE)
    assert capturado.value.definitivo is definitivo


def test_push_contacto_valido():
    with pytest.raises(ValueError, match="mailto"):
        CanalPush("clave", "avisos@biblioteca.es")


# ------------------------------------------------------------ Consola
def test_consola_escribe_en_el_registro(caplog):
    with caplog.at_level(logging.INFO, logger="biblioteca.avisos"):
        CanalConsola(Canal.EMAIL).enviar("ana@ejemplo.es", MENSAJE)
    assert "ana@ejemplo.es" in caplog.text and MENSAJE.asunto in caplog.text
