"""Plan de fidelidad: reglas (las ve cualquier cuenta, las cambia el personal)."""

from __future__ import annotations

from fastapi import APIRouter

from ..dependencias import Bib, Bibliotecario, CuentaActual
from ..esquemas.comunes import errores
from ..esquemas.fidelidad import AjustesFidelidadCambio, AjustesFidelidadSalida

router = APIRouter(prefix="/fidelidad", tags=["Plan de fidelidad"])


@router.get("", response_model=AjustesFidelidadSalida, responses=errores(401))
def ver_reglas(biblioteca: Bib, _: CuentaActual) -> AjustesFidelidadSalida:
    """Cómo se ganan los puntos y qué da cada nivel (para la página «Cómo funciona»)."""
    return AjustesFidelidadSalida.desde(biblioteca.ajustes_fidelidad)


@router.patch("", response_model=AjustesFidelidadSalida, responses=errores(401, 403, 422))
def cambiar_reglas(datos: AjustesFidelidadCambio, biblioteca: Bib, _: Bibliotecario) -> AjustesFidelidadSalida:
    """Cambiar puntos, topes o niveles. Se aplica al momento; los apuntes hechos conservan sus puntos."""
    return AjustesFidelidadSalida.desde(biblioteca.cambiar_fidelidad(**datos.a_cambios()))
