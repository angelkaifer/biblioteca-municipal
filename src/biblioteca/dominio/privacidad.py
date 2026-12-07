"""Protección de datos (RGPD y LOPDGDD): plazos de conservación y texto informativo.

Cada biblioteca decide sus plazos dentro de unos márgenes; el programa solo aplica lo que
diga esta ficha. Los textos legales los fija el responsable del tratamiento (el
ayuntamiento o la entidad titular): aquí se guarda la versión que se enseña al socio.
"""

from __future__ import annotations

from datetime import date

from . import limites
from .entidad import Editable
from .utilidades import sumar_anios, sumar_meses
from .validaciones import validar_entero, validar_fecha, validar_opcional, validar_texto

MAX_MESES_ANONIMIZAR = 72  # Seis años: el plazo más largo de prescripción que suele pedirse.
MIN_MESES_HISTORIAL = 12  # Menos dejaría sin datos el nivel de fidelidad y las estadísticas del año.
MAX_MESES_HISTORIAL = 240
MAX_ANIOS_CADUCADO = 20
MIN_MESES_AUDITORIA = 6  # Menos no deja ver qué pasó en un problema que se descubre tarde.
MAX_MESES_AUDITORIA = 120
DIAS_CODIGOS = 30  # Un código de acceso se borra cuando lleva este tiempo caducado (se usara o no).
DIAS_AVISO_INACTIVIDAD = 30  # Antelación del aviso antes de la baja por carnet caducado.

TEXTO_INFORMATIVO_POR_DEFECTO = (
    "Responsable del tratamiento: la entidad titular de la biblioteca.\n"
    "Finalidad: gestionar tu inscripción, los préstamos, las reservas, las actividades y los avisos "
    "que pidas.\n"
    "Base jurídica: el cumplimiento de una misión de interés público (servicio público de biblioteca) "
    "y, para los avisos opcionales, tu consentimiento.\n"
    "Conservación: mientras seas socio. Tras la baja, tus datos se anonimizan en el plazo indicado; "
    "el historial de lecturas antiguo deja de estar ligado a ti.\n"
    "Destinatarios: no se ceden datos a terceros salvo obligación legal.\n"
    "Derechos: puedes acceder a tus datos y descargarlos desde el portal, rectificarlos, pedir su "
    "supresión, oponerte o limitar su uso en el mostrador o por escrito. Si no estás conforme, "
    "puedes reclamar ante la Agencia Española de Protección de Datos (www.aepd.es)."
)


class AjustesPrivacidad(Editable):
    """Plazos de conservación y texto informativo de una biblioteca.

    Args:
        meses_anonimizar_baja: Meses tras la baja hasta anonimizar al socio (0 = al día siguiente).
        meses_historial: Meses que un préstamo devuelto sigue ligado al socio. None = sin límite.
        anios_carnet_caducado: Años con el carnet caducado tras los que se le da de baja. None = nunca.
        texto_informativo: Información al socio (art. 13 RGPD). None = el texto por defecto.
        contacto_dpd: Cómo contactar con el delegado de protección de datos. Opcional.
        meses_auditoria: Meses que se guarda el registro de auditoría (quién cambió qué).
        ultima_ejecucion: Último día en que se aplicaron los plazos (lo anota el programa).

    Raises:
        TypeError: Al asignar, si algún valor no es del tipo esperado.
        ValueError: Al asignar, si algún plazo está fuera de su margen o un texto es demasiado largo.
    """

    CAMPOS_EDITABLES = frozenset({"meses_anonimizar_baja", "meses_historial", "anios_carnet_caducado",
                                  "texto_informativo", "contacto_dpd", "meses_auditoria"})

    def __init__(self, meses_anonimizar_baja: int = 12, meses_historial: int | None = 36,
                 anios_carnet_caducado: int | None = None, texto_informativo: str | None = None,
                 contacto_dpd: str | None = None, ultima_ejecucion: date | None = None,
                 meses_auditoria: int = 24) -> None:
        self.meses_anonimizar_baja = meses_anonimizar_baja
        self.meses_historial = meses_historial
        self.anios_carnet_caducado = anios_carnet_caducado
        self.texto_informativo = texto_informativo
        self.contacto_dpd = contacto_dpd
        self.meses_auditoria = meses_auditoria
        self._ultima_ejecucion = validar_opcional(ultima_ejecucion, validar_fecha, "La última ejecución")

    @property
    def meses_anonimizar_baja(self) -> int:
        """Meses entre la baja y la anonimización.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 0 y 72.
        """
        return self._meses_anonimizar_baja

    @meses_anonimizar_baja.setter
    def meses_anonimizar_baja(self, valor: int) -> None:
        self._meses_anonimizar_baja = validar_entero(valor, "Los meses para anonimizar tras la baja", minimo=0,
                                                     maximo=MAX_MESES_ANONIMIZAR)

    @property
    def meses_historial(self) -> int | None:
        """Meses que un préstamo devuelto sigue ligado a su socio, o None (sin límite).

        Raises:
            TypeError: Si se asigna algo que no es un entero ni None.
            ValueError: Si no está entre 12 y 240.
        """
        return self._meses_historial

    @meses_historial.setter
    def meses_historial(self, valor: int | None) -> None:
        self._meses_historial = validar_opcional(valor, validar_entero, "Los meses de historial",
                                                 minimo=MIN_MESES_HISTORIAL, maximo=MAX_MESES_HISTORIAL)

    @property
    def anios_carnet_caducado(self) -> int | None:
        """Años con el carnet caducado y sin renovar tras los que se da de baja, o None (nunca).

        Raises:
            TypeError: Si se asigna algo que no es un entero ni None.
            ValueError: Si no está entre 1 y 20.
        """
        return self._anios_carnet_caducado

    @anios_carnet_caducado.setter
    def anios_carnet_caducado(self, valor: int | None) -> None:
        self._anios_carnet_caducado = validar_opcional(valor, validar_entero, "Los años con el carnet caducado",
                                                       minimo=1, maximo=MAX_ANIOS_CADUCADO)

    @property
    def texto_informativo(self) -> str | None:
        """Texto propio de la biblioteca, o None si usa el de por defecto.

        Raises:
            TypeError: Si se asigna algo que no es texto ni None.
            ValueError: Si está vacío o pasa de 8000 caracteres.
        """
        return self._texto_informativo

    @texto_informativo.setter
    def texto_informativo(self, valor: str | None) -> None:
        self._texto_informativo = validar_opcional(valor, validar_texto, "El texto informativo",
                                                   limites.TEXTO_PRIVACIDAD)

    @property
    def meses_auditoria(self) -> int:
        """Meses que se guarda cada apunte del registro de auditoría.

        Raises:
            TypeError: Si se asigna algo que no es un entero.
            ValueError: Si no está entre 6 y 120.
        """
        return self._meses_auditoria

    @meses_auditoria.setter
    def meses_auditoria(self, valor: int) -> None:
        self._meses_auditoria = validar_entero(valor, "Los meses del registro de auditoría",
                                               minimo=MIN_MESES_AUDITORIA, maximo=MAX_MESES_AUDITORIA)

    @property
    def texto(self) -> str:
        """Texto que se enseña: el propio o, si no hay, el de por defecto."""
        return self._texto_informativo or TEXTO_INFORMATIVO_POR_DEFECTO

    @property
    def contacto_dpd(self) -> str | None:
        """Contacto del delegado de protección de datos, o None.

        Raises:
            TypeError: Si se asigna algo que no es texto ni None.
            ValueError: Si está vacío o pasa de 300 caracteres.
        """
        return self._contacto_dpd

    @contacto_dpd.setter
    def contacto_dpd(self, valor: str | None) -> None:
        self._contacto_dpd = validar_opcional(valor, validar_texto, "El contacto del DPD", limites.CONTACTO_DPD)

    @property
    def ultima_ejecucion(self) -> date | None:
        """Último día en que se aplicaron los plazos, o None."""
        return self._ultima_ejecucion

    def toca_aplicar(self, fecha: date) -> bool:
        """True si hoy aún no se han aplicado los plazos.

        Args:
            fecha: Día de hoy.

        Returns:
            Si toca aplicarlos.
        """
        return self._ultima_ejecucion is None or self._ultima_ejecucion < validar_fecha(fecha, "La fecha")

    def anotar_ejecucion(self, fecha: date) -> None:
        """Anota que los plazos ya se aplicaron ese día.

        Args:
            fecha: Día de la ejecución.
        """
        self._ultima_ejecucion = validar_fecha(fecha, "La fecha")

    # --- fechas de corte ---
    def baja_anterior_a(self, fecha: date) -> date:
        """Último día de baja que ya toca anonimizar en una fecha.

        Con 12 meses, el 07/12/2026 se anonimiza a quien se dio de baja el 07/12/2025 o antes;
        con 0, a quien se dio de baja ayer o antes.

        Args:
            fecha: Día de referencia.

        Returns:
            La fecha de corte (incluida).
        """
        fecha = validar_fecha(fecha, "La fecha")
        if self._meses_anonimizar_baja == 0:
            return date.fromordinal(fecha.toordinal() - 1)
        return sumar_meses(fecha, -self._meses_anonimizar_baja)

    def historial_anterior_a(self, fecha: date) -> date | None:
        """Préstamos devueltos antes de este día dejan de estar ligados al socio.

        Con 36 meses, el 07/12/2026 se desligan los devueltos antes del 07/12/2023.

        Args:
            fecha: Día de referencia.

        Returns:
            La fecha de corte (excluida), o None si el historial no tiene límite.
        """
        if self._meses_historial is None:
            return None
        return sumar_meses(validar_fecha(fecha, "La fecha"), -self._meses_historial)

    def auditoria_anterior_a(self, fecha: date) -> date:
        """Apuntes de auditoría de antes de este día se borran.

        Con 24 meses, el 07/12/2026 se borran los de antes del 07/12/2024.

        Args:
            fecha: Día de referencia.

        Returns:
            La fecha de corte (excluida).
        """
        return sumar_meses(validar_fecha(fecha, "La fecha"), -self._meses_auditoria)

    def caducidad_para_baja(self, fecha: date) -> date | None:
        """Carnets que caducaron este día o antes llevan ya el plazo sin renovar.

        Con 3 años, el 07/12/2026 se da de baja a quien tiene el carnet caducado el 07/12/2023 o antes.

        Args:
            fecha: Día de referencia (el de la baja, o el de la baja prevista para avisar).

        Returns:
            La fecha de corte (incluida), o None si no se da de baja por esto.
        """
        if self._anios_carnet_caducado is None:
            return None
        return sumar_anios(validar_fecha(fecha, "La fecha"), -self._anios_carnet_caducado)

    def baja_prevista(self, caducidad_carnet: date) -> date | None:
        """Día en que se dará de baja a quien tenga el carnet caducado en esa fecha.

        Args:
            caducidad_carnet: Día en que caducó el carnet.

        Returns:
            La fecha, o None si no se da de baja por esto.
        """
        if self._anios_carnet_caducado is None:
            return None
        return sumar_anios(validar_fecha(caducidad_carnet, "La caducidad"), self._anios_carnet_caducado)
