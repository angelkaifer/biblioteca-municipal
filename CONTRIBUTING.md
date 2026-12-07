# Contribuir

## Entorno

Requisitos: Python 3.13 y [uv](https://docs.astral.sh/uv/).

```bash
uv sync                         # entorno con las versiones exactas de uv.lock
uv run pre-commit install       # comprobaciones antes de cada commit
uv run mypy                     # tipos
uv run python -m pytest -q      # pruebas rápidas
```

La guía completa de pruebas (SQLite, Postgres y navegador) está en el [README](README.md#pruebas).

## Convenciones

- **Capas**: el dominio no importa nada de las otras capas; la aplicación habla con la persistencia
  solo a través de los contratos de `aplicacion/puertos.py`; la API y el proceso de avisos solo
  traducen. `tests/test_capas.py` lo comprueba. Ver [docs/arquitectura.md](docs/arquitectura.md).
- **Idioma**: código, mensajes y documentación en español.
- **Docstrings** en estilo Google para todo lo público, con las cabeceras `Args:`, `Returns:` y
  `Raises:`.
- **Tipos**: todo el código pasa `mypy`. Una entidad leída del almacén usa `id_guardado` (nunca
  `None`) en lugar de `id`.
- **Validaciones** comunes en `dominio/validaciones.py`; el código que se repite pasa a una función
  auxiliar.
- **Dinero** en `Decimal` (céntimos enteros en la base de datos). **Fechas de negocio** en la zona
  Europe/Madrid con `hoy()`.
- **Cambios de esquema** con una migración de Alembic nueva; nunca se edita una ya publicada.
- **Dependencias** con `uv add` o `uv lock --upgrade-package`; `uv.lock` va en el mismo commit.

## Pull requests

1. Crea una rama desde `main`.
2. Añade pruebas: casos que funcionan, casos que fallan y algún cálculo hecho a mano.
3. Apunta el cambio en `CHANGELOG.md`, en «Sin publicar».
4. Abre el pull request con la plantilla. `main` está protegida: solo se fusiona con el CI en verde.
