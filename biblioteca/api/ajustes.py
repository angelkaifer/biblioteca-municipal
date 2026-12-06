"""Configuración de la API, leída de variables de entorno (o de un fichero .env local).

Nada sensible va en el código: el secreto de firma de los tokens es obligatorio y, si
falta o es corto, la aplicación no arranca.
"""

from __future__ import annotations

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from ..infraestructura.sql.conexion import URL_POR_DEFECTO, VARIABLE_URL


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


class Ajustes(AjustesBase):
    """Ajustes de la API: los comunes más la sesión, el límite público y CORS.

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

    @property
    def lista_origenes_cors(self) -> list[str]:
        """Orígenes CORS como lista, sin vacíos."""
        return [o.strip() for o in self.origenes_cors.split(",") if o.strip()]
