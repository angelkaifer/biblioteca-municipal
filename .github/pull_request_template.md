## Qué cambia

<!-- Qué hace este PR y por qué. -->

## Cómo se ha probado

- [ ] `python -m pytest -q` (y `--almacen sqlite` / `--almacen postgres` si toca la base de datos)
- [ ] `uv run pre-commit run --all-files` (ruff, formato y ficheros) y `uv run mypy`
- [ ] Pruebas de navegador si cambia la interfaz web

## Revisión

- [ ] Sin secretos ni datos reales (`.env`, `*.db`, copias)
- [ ] Si cambia el esquema: migración de Alembic nueva, probada de ida y vuelta
- [ ] README o docs/ actualizados si cambia cómo se usa o se despliega
- [ ] Cambio apuntado en `CHANGELOG.md`
