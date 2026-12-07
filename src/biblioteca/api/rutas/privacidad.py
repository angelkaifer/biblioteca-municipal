"""Protección de datos (RGPD y LOPDGDD).

- Cualquiera lee la información sobre el tratamiento de datos (portal, hoja de inscripción).
- El personal ve y cambia los plazos de conservación, y puede aplicarlos al momento.
- El socio (o el personal) descarga todos sus datos en JSON: /socios/{id}/datos.
- Solo el personal anonimiza a un socio, escribiendo su número de carnet para confirmarlo.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Response

from ...dominio.errores import ReglaIncumplida
from ..dependencias import Bib, Bibliotecario, CuentaActual, LimitePublico, Privacidad, exigir_propio
from ..esquemas.comunes import errores
from ..esquemas.privacidad import (
    AjustesPrivacidadCambio,
    AjustesPrivacidadSalida,
    AnonimizarEntrada,
    InformacionSalida,
    PrivacidadSalida,
    ResultadoPlazosSalida,
)
from ..esquemas.socios import SocioSalida

router = APIRouter(prefix="/privacidad", tags=["Protección de datos"])


@router.get("/informacion", response_model=InformacionSalida, dependencies=[LimitePublico], responses=errores(429))
def informacion(privacidad: Privacidad, biblioteca: Bib) -> InformacionSalida:
    """Información sobre el tratamiento de datos para el socio (primera capa, art. 13 RGPD)."""
    return InformacionSalida.desde(biblioteca.nombre, privacidad.ajustes())


@router.get("", response_model=PrivacidadSalida, responses=errores(401, 403))
def ver(privacidad: Privacidad, _: Bibliotecario) -> PrivacidadSalida:
    """Plazos, socios anonimizados en los últimos 30 días, bajas pendientes y menores sin tutor."""
    return PrivacidadSalida.desde(privacidad.estado())


@router.patch("", response_model=AjustesPrivacidadSalida, responses=errores(401, 403, 409, 422))
def cambiar(datos: AjustesPrivacidadCambio, privacidad: Privacidad, _: Bibliotecario) -> AjustesPrivacidadSalida:
    """Cambiar plazos o textos. El historial no puede ser más corto que el uso que cuenta el plan de fidelidad."""
    return AjustesPrivacidadSalida.desde(privacidad.cambiar_ajustes(**datos.a_cambios()))


@router.post("/aplicar", response_model=ResultadoPlazosSalida, responses=errores(401, 403))
def aplicar(privacidad: Privacidad, _: Bibliotecario) -> ResultadoPlazosSalida:
    """Aplicar los plazos ahora (el proceso de avisos ya lo hace solo una vez al día)."""
    return ResultadoPlazosSalida.desde(privacidad.aplicar_plazos(forzar=True))


del_socio = APIRouter(prefix="/socios", tags=["Protección de datos"])


@del_socio.get(
    "/{id_socio}/datos",
    responses=errores(401, 403, 404)
    | {200: {"content": {"application/json": {}}, "description": "Todos los datos del socio, como fichero JSON"}},
)
def descargar_datos(id_socio: int, privacidad: Privacidad, biblioteca: Bib, cuenta: CuentaActual) -> Response:
    """Descargar todo lo que la biblioteca guarda del socio (derechos de acceso y portabilidad). Un socio, lo suyo."""
    socio = biblioteca.obtener_socio(id_socio)
    exigir_propio(cuenta, socio)
    cuerpo = json.dumps(privacidad.exportar(socio), ensure_ascii=False, indent=2)
    nombre = f"datos-socio-{socio.numero_carnet}.json"
    return Response(
        cuerpo,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"', "Cache-Control": "no-store"},
    )


@del_socio.post("/{id_socio}/anonimizar", response_model=SocioSalida, responses=errores(401, 403, 404, 409, 422))
def anonimizar(
    id_socio: int, datos: AnonimizarEntrada, privacidad: Privacidad, biblioteca: Bib, _: Bibliotecario
) -> SocioSalida:
    """Anonimizar a petición del socio (derecho de supresión). Irreversible: si sigue activo, se le da de baja.

    Hay que escribir su número de carnet para confirmarlo. No se puede con préstamos sin devolver ni con deuda.
    """
    socio = biblioteca.obtener_socio(id_socio)
    if datos.numero_carnet.strip().lstrip("0") != (socio.numero_carnet or "").lstrip("0"):
        raise ReglaIncumplida("El número de carnet no coincide: no se ha anonimizado nada")
    return SocioSalida.desde(privacidad.anonimizar(socio))
