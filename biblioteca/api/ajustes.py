"""Configuración de la API, leída de variables de entorno (o de un fichero .env local).

Nada sensible va en el código: el secreto de firma de los tokens es obligatorio y, si
falta o es corto, la aplicación no arranca.
"""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from ..infraestructura.sql.conexion import URL_POR_DEFECTO, VARIABLE_URL


def vacio_a_none(valor: object) -> object:
    """Texto vacío o en blanco -> None.

    Compose pasa las variables no definidas como texto vacío: equivale a no tenerlas.

    Args:
        valor: Valor leído del entorno.

    Returns:
        None si es texto en blanco; si no, el mismo valor.
    """
    return None if isinstance(valor, str) and not valor.strip() else valor


class AjustesBase(BaseSettings):
    """Ajustes que comparten la API y los comandos de administración (sin secretos).

    Cada campo se lee de ``BIBLIOTECA_<CAMPO>``, salvo la URL de la base de datos, que es
    DATABASE_URL como en el resto de la aplicación. También se leen del fichero .env.

    Raises:
        pydantic.ValidationError: Si algún valor no es válido.
    """

    # El .env se lee siempre como UTF-8: en Windows la codificación por defecto (cp1252) convertiría
    # "Pública" en "PÃºblica". Docker Compose también lo lee como UTF-8.
    model_config = SettingsConfigDict(env_prefix="BIBLIOTECA_", env_file=".env", env_file_encoding="utf-8",
                                      extra="ignore")

    database_url: str = Field(URL_POR_DEFECTO, validation_alias=AliasChoices(VARIABLE_URL, "database_url"))
    nombre: str = Field("Biblioteca municipal", min_length=1)
    municipio: str = Field("Municipio", min_length=1)


class AjustesEnvio(AjustesBase):
    """Ajustes de envío de avisos: correo (SMTP), notificaciones push y dirección pública.

    Los usan el proceso de avisos y la API (el código de acceso y el correo de prueba salen
    al momento desde la API). La clave privada VAPID solo la necesita el proceso de avisos.

    Raises:
        pydantic.ValidationError: Si falta un dato obligatorio para el modo elegido.
    """

    # ninguno: no se envían emails; consola: se escriben en el registro (desarrollo); smtp: de verdad.
    correo: Literal["ninguno", "consola", "smtp"] = "ninguno"
    smtp_host: str = ""
    smtp_puerto: int = Field(587, ge=1, le=65535)
    # starttls (587), ssl (465) o ninguna (solo Mailpit u otro servidor de pruebas local).
    smtp_seguridad: Literal["starttls", "ssl", "ninguna"] = "starttls"
    smtp_usuario: str | None = None
    smtp_clave: SecretStr | None = None
    remitente: str = ""  # Dirección del "De:"; su dominio debe tener SPF y DKIM.
    url_publica: str = Field("http://localhost:8000", pattern=r"^https?://\S+$")
    correos_por_minuto: int = Field(30, ge=1, le=1000)
    vapid_publica: str | None = None
    vapid_privada: SecretStr | None = None
    vapid_contacto: str | None = None  # mailto:... para que el servicio push pueda avisar de problemas.

    @field_validator("smtp_usuario", "smtp_clave", "vapid_publica", "vapid_privada", "vapid_contacto", mode="before")
    @classmethod
    def _vacio_es_none(cls, valor: object) -> object:
        return vacio_a_none(valor)

    @model_validator(mode="after")
    def _completos(self) -> AjustesEnvio:
        if self.correo == "smtp" and not (self.smtp_host and self.remitente):
            raise ValueError("Con BIBLIOTECA_CORREO=smtp hacen falta BIBLIOTECA_SMTP_HOST y BIBLIOTECA_REMITENTE")
        if self.vapid_privada is not None and not (self.vapid_publica and self.vapid_contacto):
            raise ValueError("Con la clave VAPID privada hacen falta BIBLIOTECA_VAPID_PUBLICA y _CONTACTO")
        return self


class Ajustes(AjustesEnvio):
    """Ajustes de la API: los comunes, los de envío, la sesión, el límite público y CORS.

    Raises:
        pydantic.ValidationError: Si falta el secreto o algún valor no es válido.
    """

    # Clave para firmar los tokens. Genérala con: python -c "import secrets; print(secrets.token_urlsafe(48))"
    jwt_secreto: SecretStr = Field(min_length=32)
    token_minutos: int = Field(30, ge=1, le=24 * 60)
    # Peticiones por minuto y dirección IP en el catálogo público (quiosco, web). 0 = sin límite.
    limite_publico_por_minuto: int = Field(120, ge=0)
    # Intentos fallidos de entrar (contraseña o código de acceso) cada 15 minutos. 0 = sin límite.
    intentos_por_cuenta: int = Field(5, ge=0)
    intentos_por_ip: int = Field(20, ge=0)
    # Orígenes web que pueden llamar a la API desde el navegador (CORS), separados por comas.
    origenes_cors: str = ""
    # Fuentes para «Rellenar desde ISBN», en orden de preferencia (bne, openlibrary). Vacío = ninguna.
    fuentes_isbn: str = "bne,openlibrary"
    # Email o web de la biblioteca que viaja en el User-Agent de esas consultas (Open Library lo pide).
    contacto_fuentes: str | None = None
    tiempo_fuentes: float = Field(8.0, gt=0, le=30)  # Segundos máximos por consulta.

    @field_validator("contacto_fuentes", mode="before")
    @classmethod
    def _contacto_vacio(cls, valor: object) -> object:
        return vacio_a_none(valor)

    @property
    def lista_origenes_cors(self) -> list[str]:
        """Orígenes CORS como lista, sin vacíos."""
        return [o.strip() for o in self.origenes_cors.split(",") if o.strip()]
