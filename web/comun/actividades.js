/**
 * Piezas de las actividades compartidas por el portal, el quiosco y la vista del personal:
 * cuándo y dónde es, para quién y cómo van las plazas. Nunca muestra quién se ha apuntado.
 */

import { chapa, diaHora, h, hora } from "./formato.js";

/** "viernes, 13 de marzo, 18:00 – 19:30". */
export const horario = (a) => `${diaHora(a.inicio)} – ${hora(a.fin)}`;

/** Media en estrellas ("★ 4,3 (5 opiniones)"), solo si la API la publica. */
export function media(a) {
  if (a.media === null || a.media === undefined) return null;
  return h("span.estrellas", { "aria-label": `Valoración media ${a.media} de 5` },
    `★ ${String(a.media).replace(".", ",")} (${a.valoraciones} opiniones)`);
}

/** Chapa con cómo van las plazas: cancelada, sin inscripción, quedan N, completa o cerrada. */
export function chapaPlazas(a) {
  if (a.estado === "CANCELADA") return chapa("Cancelada", "mal");
  if (!a.con_inscripcion) return chapa("Entrada libre, sin inscripción", "info");
  const { libres, en_espera: espera } = a.plazas;
  if (!a.inscripcion_abierta) return chapa("Inscripción cerrada", "apagado");
  if (libres === null) return chapa("Plazas libres", "ok");
  if (libres > 0 && espera === 0) return chapa(libres === 1 ? "Queda 1 plaza" : `Quedan ${libres} plazas`, libres <= 3 ? "aviso" : "ok");
  return chapa(espera ? `Completa · ${espera} en lista de espera` : "Completa · lista de espera", "aviso");
}

/** Datos de la ficha: cuándo, dónde, para quién y accesibilidad. */
export function datosActividad(a) {
  return [
    h("span", null, horario(a)),
    h("span.suave", null, a.lugar),
    h("div.fila", null, chapa(a.categoria, "info"), chapaPlazas(a), media(a)),
    h("span.suave", null, a.edad_minima ? `${a.publico} · desde ${a.edad_minima} años` : a.publico),
    a.accesibilidad ? h("span.suave", null, `Accesibilidad: ${a.accesibilidad}`) : null,
    a.estado === "CANCELADA" ? h("span.motivo", null, `Cancelada: ${a.motivo_cancelacion}`) : null,
  ];
}
