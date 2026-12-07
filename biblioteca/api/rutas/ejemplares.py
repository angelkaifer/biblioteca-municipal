"""Copias físicas: alta, ficha, cambios y baja. Solo el personal."""

from __future__ import annotations

from fastapi import APIRouter, status

from ...aplicacion.servicio import Biblioteca
from ...dominio.ejemplares import Ejemplar, EstadoFisico
from ..dependencias import Bib, Bibliotecario
from ..esquemas.comunes import errores
from ..esquemas.ejemplares import EjemplarCambios, EjemplarCrear, EjemplarSalida
from .operacion import salida_aviso

router = APIRouter(prefix="/ejemplares", tags=["Catálogo"])


def ficha_ejemplar(biblioteca: Biblioteca, ejemplar: Ejemplar) -> EjemplarSalida:
    """Ficha completa de una copia, con su préstamo abierto o su aviso pendiente.

    Args:
        biblioteca: Biblioteca de la petición.
        ejemplar: Copia del catálogo.

    Returns:
        El esquema de salida.
    """
    aviso = salida_aviso(biblioteca, biblioteca.aviso_de_ejemplar(ejemplar)) if biblioteca.esta_apartado(ejemplar) else None
    return EjemplarSalida.desde(ejemplar, biblioteca.situacion(ejemplar), biblioteca.prestamo_activo(ejemplar), aviso)


@router.post("", response_model=EjemplarSalida, status_code=status.HTTP_201_CREATED,
             responses=errores(401, 403, 404, 409, 422))
def dar_de_alta(datos: EjemplarCrear, biblioteca: Bib, _: Bibliotecario) -> EjemplarSalida:
    """Dar de alta una copia. Si su obra tiene lista de espera, pasa al primero de la cola."""
    ejemplar = Ejemplar(datos.codigo_barras, biblioteca.obtener_obra(datos.obra_id),
                        biblioteca.obtener_seccion(datos.seccion), datos.signatura,
                        estado_fisico=EstadoFisico[datos.estado_fisico], solo_sala=datos.solo_sala,
                        valor_reposicion=datos.valor_reposicion)
    biblioteca.agregar_ejemplar(ejemplar)
    return ficha_ejemplar(biblioteca, ejemplar)


@router.get("/{codigo}", response_model=EjemplarSalida, responses=errores(401, 403, 404))
def ver_ejemplar(codigo: str, biblioteca: Bib, _: Bibliotecario) -> EjemplarSalida:
    """Ficha de una copia (lo que sale al pasar el escáner en el mostrador)."""
    ejemplar = biblioteca.obtener_ejemplar(codigo)
    return ficha_ejemplar(biblioteca, ejemplar)


@router.patch("/{codigo}", response_model=EjemplarSalida, responses=errores(401, 403, 404, 409, 422))
def cambiar_ejemplar(codigo: str, datos: EjemplarCambios, biblioteca: Bib, _: Bibliotecario) -> EjemplarSalida:
    """Cambiar sección, signatura, estado, "solo sala" o valor de reposición."""
    ejemplar = biblioteca.obtener_ejemplar(codigo)
    biblioteca.modificar_ejemplar(ejemplar, **datos.a_cambios(biblioteca.obtener_seccion))
    return ficha_ejemplar(biblioteca, ejemplar)


@router.post("/{codigo}/baja", response_model=EjemplarSalida, responses=errores(401, 403, 404, 409))
def dar_de_baja(codigo: str, biblioteca: Bib, _: Bibliotecario) -> EjemplarSalida:
    """Dar de baja una copia perdida o retirada (irreversible)."""
    ejemplar = biblioteca.dar_de_baja_ejemplar(biblioteca.obtener_ejemplar(codigo))
    return ficha_ejemplar(biblioteca, ejemplar)
