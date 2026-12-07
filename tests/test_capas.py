"""Arquitectura: cada capa solo importa las de dentro (comprobado leyendo el código)."""

import ast
from pathlib import Path

import pytest

PAQUETE = Path(__file__).resolve().parent.parent / "src" / "biblioteca"
PROHIBIDOS = {
    "dominio": {"aplicacion", "infraestructura", "api", "fastapi", "sqlalchemy", "pydantic", "jwt", "pwdlib"},
    "aplicacion": {"infraestructura", "api", "fastapi", "sqlalchemy", "pydantic", "jwt", "pwdlib"},
    "infraestructura": {"api", "fastapi", "pydantic"},
}


def _importados(fichero: Path) -> set[str]:
    """Nombres de paquete que importa un fichero (relativos y absolutos)."""
    nombres: set[str] = set()
    for nodo in ast.walk(ast.parse(fichero.read_text(encoding="utf-8"))):
        if isinstance(nodo, ast.Import):
            nombres |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            nombres |= set(nodo.module.split("."))
    return nombres


@pytest.mark.parametrize("capa", sorted(PROHIBIDOS))
def test_cada_capa_solo_mira_hacia_dentro(capa):
    malos = {
        f"{f.relative_to(PAQUETE)}: {sorted(_importados(f) & PROHIBIDOS[capa])}"
        for f in (PAQUETE / capa).rglob("*.py")
        if _importados(f) & PROHIBIDOS[capa]
    }
    assert not malos
