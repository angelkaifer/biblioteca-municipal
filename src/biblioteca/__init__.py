"""Biblioteca municipal: catálogo de obras y ejemplares, socios, préstamos, reservas y pagos.

API pública del paquete. Uso: ``from biblioteca import Biblioteca, Libro, Ejemplar, Socio``.

Capas: ``dominio`` (entidades y reglas propias), ``aplicacion`` (Biblioteca y contratos del
almacén), ``infraestructura`` (almacenes que cumplen esos contratos) y ``api`` (transporte
HTTP con FastAPI; no se importa aquí para que el núcleo no dependa del framework).
Cada una solo depende de las de dentro: api / infraestructura -> aplicacion -> dominio.
"""

from .aplicacion import informes, puertos
from .aplicacion.servicio import Biblioteca, SituacionEjemplar
from .dominio import utilidades
from .dominio.contacto import Contacto, Direccion
from .dominio.cuentas import Cuenta, Rol
from .dominio.ejemplares import Ejemplar, EstadoFisico
from .dominio.errores import Duplicado, NoEncontrado, ReglaIncumplida
from .dominio.historico import Historico
from .dominio.identificadores import Documento, Ean, Isbn, Issn
from .dominio.obras import Audiovisual, Contribucion, FormatoAudiovisual, Libro, Obra, Revista, RolAutoria
from .dominio.pagos import Pago
from .dominio.prestamos import Prestamo
from .dominio.reservas import AvisoReserva
from .dominio.secciones import Seccion
from .dominio.socios import EstadoSocio, Socio, TipoSocio, Tutor
from .dominio.utilidades import formatear_euros
from .infraestructura.memoria import UnidadDeTrabajoEnMemoria

__all__ = [
    "Audiovisual",
    "AvisoReserva",
    "Biblioteca",
    "Contacto",
    "Contribucion",
    "Cuenta",
    "Direccion",
    "Documento",
    "Duplicado",
    "Ean",
    "Ejemplar",
    "EstadoFisico",
    "EstadoSocio",
    "FormatoAudiovisual",
    "Historico",
    "Isbn",
    "Issn",
    "Libro",
    "NoEncontrado",
    "Obra",
    "Pago",
    "Prestamo",
    "ReglaIncumplida",
    "Revista",
    "Rol",
    "RolAutoria",
    "Seccion",
    "SituacionEjemplar",
    "Socio",
    "TipoSocio",
    "Tutor",
    "UnidadDeTrabajoEnMemoria",
    "formatear_euros",
    "informes",
    "puertos",
    "utilidades",
]
