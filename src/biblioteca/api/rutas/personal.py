"""Personal de la biblioteca: lista, altas, cambios, bajas y contraseñas provisionales.

Solo para administradores. La contraseña provisional se devuelve una sola vez: el administrador la
entrega en persona y quien la recibe tiene que cambiarla al entrar.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from ...dominio.cuentas import Rol
from ..dependencias import Administrador, Personal
from ..esquemas.comunes import errores
from ..esquemas.personal import ContrasenaProvisionalSalida, PersonalCambios, PersonalCrear, PersonalSalida

router = APIRouter(prefix="/personal", tags=["Personal"])


def _provisional(resultado: tuple) -> ContrasenaProvisionalSalida:
    """Salida de una operación que devuelve (contraseña provisional, cuenta)."""
    contrasena, cuenta = resultado
    return ContrasenaProvisionalSalida(contrasena=contrasena, cuenta=PersonalSalida.desde(cuenta))


@router.get("", response_model=list[PersonalSalida], responses=errores(401, 403))
def listar(personal: Personal, _: Administrador) -> list[PersonalSalida]:
    """Cuentas del personal, activas y desactivadas, por nombre."""
    return [PersonalSalida.desde(c) for c in personal.listar()]


@router.post(
    "",
    response_model=ContrasenaProvisionalSalida,
    status_code=status.HTTP_201_CREATED,
    responses=errores(401, 403, 409, 422),
)
def dar_de_alta(datos: PersonalCrear, personal: Personal, admin: Administrador) -> ContrasenaProvisionalSalida:
    """Dar de alta a una persona del personal. Devuelve su contraseña provisional (solo esta vez)."""
    return _provisional(personal.dar_de_alta(admin, datos.nombre, datos.email, datos.rol_dominio()))


@router.patch("/{id_cuenta}", response_model=PersonalSalida, responses=errores(401, 403, 404, 409, 422))
def cambiar(id_cuenta: int, datos: PersonalCambios, personal: Personal, admin: Administrador) -> PersonalSalida:
    """Cambiar el nombre, el email o el rol. Nadie cambia su propio rol y siempre queda un administrador."""
    rol = None if datos.rol is None else Rol[datos.rol]
    return PersonalSalida.desde(personal.cambiar(admin, id_cuenta, nombre=datos.nombre, email=datos.email, rol=rol))


@router.post("/{id_cuenta}/desactivar", response_model=PersonalSalida, responses=errores(401, 403, 404, 409))
def desactivar(id_cuenta: int, personal: Personal, admin: Administrador) -> PersonalSalida:
    """Dar de baja: ya no puede entrar y se cierran sus sesiones. La cuenta se conserva."""
    return PersonalSalida.desde(personal.desactivar(admin, id_cuenta))


@router.post(
    "/{id_cuenta}/reactivar", response_model=ContrasenaProvisionalSalida, responses=errores(401, 403, 404, 409)
)
def reactivar(id_cuenta: int, personal: Personal, admin: Administrador) -> ContrasenaProvisionalSalida:
    """Volver a dar acceso, con una contraseña provisional nueva."""
    return _provisional(personal.reactivar(admin, id_cuenta))


@router.post(
    "/{id_cuenta}/contrasena-provisional",
    response_model=ContrasenaProvisionalSalida,
    responses=errores(401, 403, 404, 409),
)
def restablecer_contrasena(id_cuenta: int, personal: Personal, admin: Administrador) -> ContrasenaProvisionalSalida:
    """Contraseña olvidada: crea una provisional nueva y cierra sus sesiones."""
    return _provisional(personal.restablecer_contrasena(admin, id_cuenta))
