/**
 * Piezas que comparten varias pantallas del portal: préstamos, copias apartadas y textos.
 */

import { api } from "../../comun/api.js";
import { chapa, fecha, h, vencimiento } from "../../comun/formato.js";
import { avisar, boton, dialogoFormulario } from "../../comun/ui.js";

/** "2.º" para posiciones en una lista. */
export const ordinal = (n) => `${n}.º`;

/** Plural sencillo: plural(2, "copia") -> "2 copias". */
export const plural = (n, palabra, otra = `${palabra}s`) => `${n} ${n === 1 ? palabra : otra}`;

/** Tarjeta con título y contenido. */
export function tarjeta(titulo, ...contenido) {
  return h("section.tarjeta.pila", null, titulo ? h("h2", null, titulo) : null, ...contenido);
}

/** Lista de elementos o el mensaje de que no hay ninguno. */
export function lista(elementos, crear, vacio) {
  return elementos.length ? h("div.lista", null, elementos.map(crear)) : h("p.suave", null, vacio);
}

/**
 * Préstamo abierto: cuándo vence y el botón de renovar, o por qué no se puede.
 * @param {object} prestamo Préstamo de la API (con `motivo_no_renovar`).
 * @param {object} ctx Contexto del portal.
 */
export function elementoPrestamo(prestamo, ctx) {
  const v = vencimiento(prestamo.fecha_limite, ctx.biblioteca.hoy);
  return h("div.elemento", null,
    h("span.titulo", null, prestamo.titulo),
    h("div.fila", null, h("span", null, `Devolver antes del ${fecha(prestamo.fecha_limite)}`), chapa(v.texto, v.clase),
      prestamo.renovaciones ? chapa(prestamo.renovaciones === 1 ? "Renovado" : `Renovado ${prestamo.renovaciones} veces`, "info") : null),
    prestamo.desde_lista ? h("span.motivo.suave", null, "Vino de tu turno en la lista de espera.") : null,
    prestamo.motivo_no_renovar
      ? h("span.motivo.suave", null, `No se puede renovar. ${prestamo.motivo_no_renovar}.`)
      : boton("Renovar", async () => {
        const r = await api.post(`/prestamos/${encodeURIComponent(prestamo.codigo_barras)}/renovar`);
        avisar(`Renovado: ahora vence el ${fecha(r.fecha_limite)}`);
        ctx.recargar();
      }, "primario"));
}

/**
 * Copia apartada para el socio por su turno en la lista de espera: aceptarla o renunciar
 * (por decidir), o hasta cuándo puede recogerla (aceptada). Lo que tenga que resolver, también.
 * @param {object} aviso Aviso de la API.
 * @param {object} ctx Contexto del portal.
 */
export function elementoAviso(aviso, ctx) {
  const porDecidir = aviso.estado === "POR_DECIDIR";
  const ultimo = porDecidir && aviso.dias_restantes === 1;
  return h("div.elemento", null,
    h("span.titulo", null, aviso.titulo),
    porDecidir
      ? h(ultimo ? "span.motivo" : "span", null, ultimo ? "Hoy es el último día para aceptarla: " : "Te toca. Acéptala antes del final del ",
        h("strong", null, ultimo ? "si no, perderás tu turno." : fecha(aviso.fecha_limite)), ultimo ? "" : ".")
      : h("span", null, "La aceptaste. Te la guardamos en el mostrador hasta el ", h("strong", null, fecha(aviso.fecha_limite)), "."),
    h("span.suave", null, porDecidir
      ? "Al aceptarla te la guardamos unos días más; el préstamo empieza cuando te la lleves."
      : "Ven con tu carnet a recogerla."),
    aviso.impedimento ? h("span.motivo.suave", null, `Para llevártela tendrás que resolver esto: ${aviso.impedimento}.`) : null,
    h("div.acciones", null,
      porDecidir ? boton("Aceptar", async () => {
        const r = await api.post(`/avisos/${encodeURIComponent(aviso.codigo_barras)}/aceptar`);
        avisar(`Aceptada: recógela antes del final del ${fecha(r.fecha_limite)}`);
        ctx.recargar();
      }, "primario") : null,
      h("button", {
        type: "button",
        onclick: () => dialogoFormulario("¿Ya no la quieres?",
          h("p", null, `La copia de «${aviso.titulo}» pasará a la siguiente persona de la lista. No se puede deshacer.`),
          () => api.post(`/avisos/${encodeURIComponent(aviso.codigo_barras)}/renunciar`),
          { textoBoton: "Sí, ya no la quiero", peligro: true })
          .then((r) => { if (r) { avisar("Has renunciado a la copia apartada"); ctx.recargar(); } }),
      }, "Ya no la quiero")));
}
