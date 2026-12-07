# syntax=docker/dockerfile:1
# Imagen de la API de la biblioteca (también ejecuta las migraciones y los comandos de gestión).
#   docker build -t biblioteca-municipal .
# Sin pruebas ni herramientas de desarrollo dentro: solo lo necesario para ejecutar.

# --- Etapa 1: dependencias exactas de uv.lock (con hashes) en un entorno virtual que luego se copia entero ---
FROM python:3.13-slim AS dependencias
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1
WORKDIR /build
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
# El paquete (con su interfaz web y sus migraciones) se instala aparte: cambiar código no repite las dependencias.
COPY README.md ./
COPY src/ src/
RUN uv sync --locked --no-dev --no-editable

# --- Etapa 2: ejecución ---
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH
# Usuario sin privilegios con uid fijo (10001): nunca root dentro del contenedor.
RUN groupadd --system --gid 10001 biblioteca \
 && useradd --system --uid 10001 --gid biblioteca --no-create-home --shell /usr/sbin/nologin biblioteca
WORKDIR /app
COPY --from=dependencias /opt/venv /opt/venv
# El código (paquete instalado en /opt/venv) es de root y de solo lectura para el usuario de la aplicación.
COPY alembic.ini ./
USER biblioteca
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/salud', timeout=4)"]
# Un solo proceso: el límite de peticiones del catálogo público se lleva en memoria del proceso.
# --proxy-headers: la IP real del cliente llega del proxy de confianza (FORWARDED_ALLOW_IPS).
CMD ["uvicorn", "biblioteca.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--no-server-header"]
