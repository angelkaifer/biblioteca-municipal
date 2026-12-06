/**
 * Piezas compartidas por varias pantallas: buscar un socio, su resumen y el cobro.
 */

import { api } from "../../comun/api.js";
import { ESTADOS_SOCIO, TIPOS_SOCIO, chapa, euros, h } from "../../comun/formato.js";
import { avisar, campo, dialogoFormulario } from "../../comun/ui.js";

/**
 * Busca un socio por número de carnet (solo cifras) o por DNI/NIE.
 * @returns {Promise<object|null>} El socio, o null si no existe.
 */
export async function buscarSocio(texto) {
  const limpio = texto.trim().toUpperCase();
  if (!limpio) return null;
  if (/^\d{1,6}$/.test(limpio)) {
    try {
      return await api.get(`/socios/${Number(limpio)}`);
    } catch (error) {
      if (error.estado === 404) return null;
      throw error;
    }
  }
  const pagina = await api.get("/socios", { documento: limpio });
  return pagina.elementos[0] || null;
}

/** Chapa del estado de un socio. */
export function chapaSocio(estado) {
  const e = ESTADOS_SOCIO[estado] || { texto: estado, clase: "" };
  return chapa(e.texto, e.clase);
}

/**
 * Resumen de un socio para el mostrador: estado, tipo, nivel, préstamos y deuda.
 * @param {object} socio Socio de la API.
 * @param {object} condiciones Sus condiciones hoy (/socios/{id}/condiciones): límite con los beneficios de su nivel.
 * @param {object} nivel Su puntuación (/socios/{id}/fidelidad).
 * @param {(ruta: string) => void} ir Navegación.
 */
export function resumenSocio(socio, condiciones, nivel, ir) {
  const deuda = Number(socio.multas_pendientes);
  return h("div.socio-encontrado.tarjeta", null,
    h("div.fila", null,
      h("strong", null, `${socio.nombre} ${socio.apellidos}`), chapaSocio(socio.estado),
      h("button.enlace", { type: "button", onclick: () => ir(`/socios/${socio.id}`) }, "Ver ficha")),
    h("span.suave", null,
      `Carnet ${socio.numero_carnet} · ${TIPOS_SOCIO[socio.tipo] || socio.tipo} · ${nivel.nivel.nombre} · `
        + `${condiciones.prestamos_abiertos} de ${condiciones.limite_prestamos} préstamos · `,
      h(`span.${deuda > 0 ? "texto-mal" : "texto-ok"}`, null, deuda > 0 ? `debe ${euros(deuda)}` : "sin deuda")));
}

/**
 * Diálogo para cobrar deuda a un socio (todo o parte).
 * @returns {Promise<object|null>} El pago registrado, o null si se cancela.
 */
export function cobrar(socio) {
  const deuda = Number(socio.multas_pendientes);
  const contenido = h("div.pila", null,
    h("p", null, `${socio.nombre} ${socio.apellidos} debe `, h("strong", null, euros(deuda)), "."),
    campo("Importe (€)", "importe", { type: "number", min: "0.01", step: "0.01", max: deuda, value: deuda.toFixed(2), required: true }),
    campo("Concepto", "concepto", { value: "Multas por retraso", maxlength: 120 }));
  return dialogoFormulario("Cobrar", contenido, async (datos) => {
    const pago = await api.post(`/socios/${socio.id}/pagos`, { importe: datos.importe, concepto: datos.concepto });
    avisar(`Cobrados ${euros(pago.importe)} a ${socio.nombre}`);
    return pago;
  }, { textoBoton: "Cobrar" });
}
