"""Perfiles de importación en ficheros JSON (uno por fuente; ver docs/importacion/)."""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path

from ...aplicacion.importacion import PerfilImportacion

CLAVES = frozenset(campo.name for campo in fields(PerfilImportacion))


def perfil_desde_json(ruta: Path) -> PerfilImportacion:
    """Lee un perfil de importación.

    Args:
        ruta: Fichero JSON con las claves de ``PerfilImportacion`` (las que falten toman su valor
            por defecto; las que empiezan por "_" son comentarios).

    Returns:
        El perfil.

    Raises:
        ValueError: Si el JSON no es válido o trae claves desconocidas.
    """
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"El perfil {ruta} no es JSON válido: {error}") from error
    if not isinstance(datos, dict):
        raise ValueError("El perfil tiene que ser un objeto JSON")
    datos = {k: v for k, v in datos.items() if not k.startswith("_")}
    desconocidas = set(datos) - CLAVES
    if desconocidas:
        raise ValueError(f"Claves desconocidas en el perfil: {', '.join(sorted(desconocidas))}")
    if "bibliotecas" in datos:
        datos["bibliotecas"] = frozenset(datos["bibliotecas"])
    return PerfilImportacion(**datos)
