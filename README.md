# Biblioteca Municipal

[![CI](https://github.com/angelkaifer/biblioteca-municipal/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/angelkaifer/biblioteca-municipal/actions/workflows/ci.yml)
[![Licencia: EUPL-1.2](https://img.shields.io/badge/licencia-EUPL--1.2-blue)](LICENSE)
[![Python 3.13](https://img.shields.io/badge/python-3.13-blue)](https://www.python.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

Sistema de gestión para bibliotecas públicas: catálogo, préstamos, socios, lista de espera, multas,
avisos por email y en el móvil, actividades y plan de fidelidad. Incluye una interfaz para el
personal, un portal móvil para los socios y un quiosco de consulta pública. Está pensado para
correr en un servidor de la red local de la biblioteca y sigue funcionando en el mostrador aunque
el servidor no responda.

![Mostrador del personal](docs/capturas/mostrador.png)

<p align="center">
  <img src="docs/capturas/portal-socio.png" alt="Portal del socio en el móvil" width="260">
  &nbsp;&nbsp;
  <img src="docs/capturas/quiosco.png" alt="Quiosco de consulta" width="360">
</p>

## Funcionalidades

- **Catálogo**: obras (libro, revista, audiovisual) separadas de sus ejemplares físicos, secciones y
  plantas configurables, signatura propuesta, «Rellenar desde ISBN» (BNE y Open Library) e importación
  masiva de MARCXML con simulación previa.
- **Mostrador**: préstamo, devolución, renovación y multas con tope en el valor de reposición. Si el
  servidor no responde, las operaciones se guardan en el navegador y se sincronizan al volver, con
  aviso de conflictos.
- **Lista de espera**: la copia se aparta por turno; el socio tiene un plazo para aceptarla y recibe
  recordatorios antes de perder el turno.
- **Portal del socio** (`/mi/`, PWA): préstamos, reservas, historial, multas, avisos, actividades y
  progreso en el plan de fidelidad.
- **Avisos**: email y web push mediante una bandeja de salida idempotente con reintentos; plantillas
  editables.
- **Fidelidad y actividades**: nivel según antigüedad y uso, temporadas trimestrales con retos,
  inscripción a actividades con aforo y lista de espera, asistencia y valoraciones.
- **Quiosco** (`/quiosco/`): búsqueda pública con letra grande y copia local del catálogo para seguir
  buscando sin conexión.
- **Personal y seguridad**: roles administrador y bibliotecario, contraseña provisional con cambio
  obligatorio, JWT y argon2, límites de intentos y registro de auditoría de cada cambio.
- **Protección de datos (RGPD/LOPDGDD)**: exportación de datos del socio, anonimización que conserva
  el histórico, plazos de conservación configurables y plantilla del registro de tratamiento.
- **Operación**: Docker Compose endurecido, HTTPS con Caddy, copias diarias con rotación y
  restauración simulada por defecto.

<p align="center">
  <img src="docs/capturas/mostrador-sin-conexion.png" alt="Mostrador sin conexión con operaciones en cola" width="720">
</p>

## Arquitectura

Arquitectura por capas con puertos y adaptadores: las reglas de negocio no conocen HTTP ni la base de
datos. El paquete vive en `src/biblioteca/` e incluye la interfaz web y las migraciones, de modo que
funciona igual instalado que desde el código.

| Capa | Paquete | Responsabilidad |
|------|---------|-----------------|
| Dominio | `biblioteca/dominio` | Entidades, objetos de valor y reglas propias. Sin dependencias externas. |
| Aplicación | `biblioteca/aplicacion` | Casos de uso y contratos (`Protocol`) de repositorios y unidad de trabajo. |
| Infraestructura | `biblioteca/infraestructura` | Repositorios en memoria y SQL (SQLAlchemy Core), cifrado, canales de aviso, fuentes ISBN. |
| Transporte | `biblioteca/api`, `biblioteca/avisos` | API FastAPI y proceso de avisos. Solo traducen hacia los casos de uso. |
| Interfaz | `biblioteca/web` | HTML, CSS y JavaScript sin compilar, cliente de la API. |

Más detalle, diagrama y decisiones de diseño en [docs/arquitectura.md](docs/arquitectura.md).

## Tecnologías

| Ámbito | Herramientas |
|--------|--------------|
| Lenguaje | Python 3.13 |
| API | FastAPI, pydantic, uvicorn, PyJWT, argon2 (pwdlib) |
| Datos | SQLAlchemy 2.0 Core, Alembic, PostgreSQL 18 (SQLite en desarrollo) |
| Web | JavaScript nativo, Service Worker, IndexedDB, Web Push |
| Operación | Docker Compose, Caddy, GitHub Actions, Dependabot |
| Calidad | pytest, Playwright, ruff, mypy, pre-commit |
| Desarrollo | uv; Claude Code como asistente de programación |

## Puesta en marcha con Docker

Requisitos: Docker con Compose v2.

```bash
cp .env.example .env
# Rellena POSTGRES_PASSWORD, BIBLIOTECA_APP_CLAVE y BIBLIOTECA_JWT_SECRETO, cada una con:
python -c "import secrets; print(secrets.token_urlsafe(32))"

docker compose up -d --build
docker compose run --rm api python -m biblioteca.api crear-personal --nombre "Marta Gil" --email marta@biblioteca.es
docker compose run --rm api python -m biblioteca.api sembrar-demo   # opcional: datos de ejemplo
```

Abre `http://127.0.0.1:8000/` (personal), `/mi/` (socios), `/quiosco/` o `/docs` (OpenAPI).
HTTPS, avisos, copias de seguridad y actualización: [docs/despliegue.md](docs/despliegue.md).

## Desarrollo local

Las dependencias se declaran en `pyproject.toml` y sus versiones exactas, con hashes, en `uv.lock`.
Se gestionan con [uv](https://docs.astral.sh/uv/):

```bash
uv sync                            # crea .venv con las versiones de uv.lock y las de desarrollo
source .venv/bin/activate          # Windows: .venv\Scripts\activate
cp .env.example .env               # rellena BIBLIOTECA_JWT_SECRETO
alembic upgrade head               # SQLite por defecto; DATABASE_URL para Postgres
python -m biblioteca.api crear-personal --nombre "Marta Gil" --email marta@biblioteca.es
uvicorn biblioteca.api.app:create_app --factory --reload
```

## Pruebas

```bash
uv run pre-commit run --all-files            # ruff, formato y ficheros
mypy                                        # tipos
python -m pytest -q                         # reglas en memoria; la API sobre SQLite
python -m pytest -q --almacen sqlite        # las mismas reglas sobre SQLite
# Postgres: cada prueba usa un esquema propio que se borra al terminar
BIBLIOTECA_PRUEBAS_POSTGRES=postgresql+psycopg://USUARIO:CLAVE@localhost:5432/biblioteca_pruebas \
  python -m pytest -q --almacen postgres
uv sync --group navegador && playwright install chromium
python -m pytest tests/navegador            # interfaz con Playwright
```

Para añadir o actualizar una dependencia: `uv add paquete` o `uv lock --upgrade-package paquete`.

El CI de GitHub Actions ejecuta en cada pull request el estilo, los tipos, las pruebas en memoria, SQLite y
Postgres (con migraciones de ida y vuelta), las de navegador y una prueba de humo de la imagen con
Compose. `main` está protegida y solo se cambia por pull request con el CI en verde.

## Documentación

| Documento | Contenido |
|-----------|-----------|
| [Manual de uso](docs/manual.md) | Puesta en marcha, socios, mostrador, actividades y mantenimiento |
| [Arquitectura](docs/arquitectura.md) | Capas, estructura, base de datos, validaciones y decisiones de diseño |
| [Funcionamiento](docs/funcionamiento.md) | Modelo de datos y reglas de negocio |
| [API](docs/api.md) | Autenticación, roles, rutas y errores |
| [Interfaz web](docs/interfaz.md) | Personal, portal del socio, quiosco y modo sin conexión |
| [Despliegue](docs/despliegue.md) | Docker, avisos, HTTPS, copias y actualización |
| [Importación](docs/importacion.md) | Importar catálogos MARCXML y perfiles por fuente |
| [Protección de datos](docs/privacidad.md) | RGPD, plazos de conservación y registro de tratamiento |

## Contribuir y seguridad

Las convenciones y el flujo de trabajo están en [CONTRIBUTING.md](CONTRIBUTING.md). Las
vulnerabilidades se comunican en privado según [SECURITY.md](SECURITY.md). Los cambios de cada versión
están en [CHANGELOG.md](CHANGELOG.md).

## Licencia

[EUPL-1.2](LICENSE) (Licencia Pública de la Unión Europea).
