/**
 * Formatos en español y construcción segura del DOM.
 *
 * `h()` crea elementos y pone los datos SIEMPRE como texto (textContent), nunca como
 * HTML: así un título o un nombre con "<script>" se ve tal cual y no se ejecuta.
 */

const EUROS = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR" });

/** "2026-03-31" → "31/03/2026" (sin pasar por Date, para no cambiar de día por la zona horaria). */
export function fecha(iso) {
  if (!iso) return "—";
  const [anio, mes, dia] = iso.slice(0, 10).split("-");
  return `${dia}/${mes}/${anio}`;
}

/** "1.5" → "1,50 €". La API envía el dinero como texto decimal exacto. */
export function euros(importe) {
  if (importe === null || importe === undefined || importe === "") return "—";
  return EUROS.format(Number(importe));
}

/** Instante ISO → "06/12/2026, 14:30" en la hora de la biblioteca (Madrid), sea cual sea la del equipo. */
export function fechaHora(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short", timeZone: "Europe/Madrid" });
}

/** Instante ISO → "viernes, 13 de marzo, 18:00" en hora de Madrid. */
export function diaHora(iso) {
  return new Date(iso).toLocaleString("es-ES", {
    weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Madrid",
  });
}

/** Instante ISO → "19:30" en hora de Madrid. */
export function hora(iso) {
  return new Date(iso).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Madrid" });
}

/** Días entre dos fechas ISO (b - a), sin horas. */
export function diasEntre(a, b) {
  const utc = (iso) => {
    const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
    return Date.UTC(y, m - 1, d);
  };
  return Math.round((utc(b) - utc(a)) / 86400000);
}

/** Texto del vencimiento respecto a hoy: "vence hoy", "en 3 días", "2 días tarde". */
export function vencimiento(fechaLimite, hoy) {
  const dias = diasEntre(hoy, fechaLimite);
  if (dias === 0) return { texto: "vence hoy", clase: "aviso" };
  if (dias > 0) return { texto: dias === 1 ? "vence mañana" : `en ${dias} días`, clase: "ok" };
  const tarde = -dias;
  return { texto: tarde === 1 ? "1 día tarde" : `${tarde} días tarde`, clase: "mal" };
}

export const SITUACIONES = {
  DISPONIBLE: { texto: "Disponible", clase: "ok" },
  PRESTADO: { texto: "Prestado", clase: "aviso" },
  APARTADO: { texto: "Apartado", clase: "info" },
  SOLO_SALA: { texto: "Solo en sala", clase: "info" },
  EN_REPARACION: { texto: "En reparación", clase: "mal" },
  BAJA: { texto: "De baja", clase: "apagado" },
};

export const ESTADOS_FISICOS = { NUEVO: "Nuevo", BUENO: "Bueno", DESGASTADO: "Desgastado", DANADO: "Dañado" };
export const ESTADOS_SOCIO = {
  ACTIVO: { texto: "Activo", clase: "ok" },
  SUSPENDIDO: { texto: "Suspendido", clase: "mal" },
  BAJA: { texto: "De baja", clase: "apagado" },
};
export const TIPOS_SOCIO = { INFANTIL: "Infantil", ADULTO: "Adulto", MAYOR: "Mayor" };
export const TIPOS_OBRA = { libro: "Libro", revista: "Revista", audiovisual: "Audiovisual" };

/**
 * Crea un elemento.
 * @param {string} etiqueta Etiqueta con clases opcionales: "div.tarjeta.grande".
 * @param {object|null} [atributos] Atributos; `on*` con función = escuchador; `dataset` objeto.
 * @param {...(Node|string|number|null|false|Array)} hijos Texto o nodos; null/false se ignoran.
 * @returns {HTMLElement}
 */
export function h(etiqueta, atributos = null, ...hijos) {
  const [nombre, ...clases] = etiqueta.split(".");
  const el = document.createElement(nombre || "div");
  if (clases.length) el.classList.add(...clases);
  for (const [clave, valor] of Object.entries(atributos || {})) {
    if (valor === null || valor === undefined || valor === false) continue;
    if (clave.startsWith("on") && typeof valor === "function") el.addEventListener(clave.slice(2), valor);
    else if (clave === "dataset") Object.assign(el.dataset, valor);
    else if (clave === "clase") el.classList.add(...String(valor).split(" ").filter(Boolean));
    else if (valor === true) el.setAttribute(clave, "");
    else el.setAttribute(clave, String(valor));
  }
  anadir(el, hijos);
  return el;
}

function anadir(el, hijos) {
  for (const hijo of hijos) {
    if (hijo === null || hijo === undefined || hijo === false) continue;
    if (Array.isArray(hijo)) anadir(el, hijo);
    else el.append(hijo instanceof Node ? hijo : document.createTextNode(String(hijo)));
  }
}

/** Etiqueta de color: situación de una copia, estado de un socio… */
export function chapa(texto, clase = "") {
  return h(`span.chapa${clase ? "." + clase : ""}`, null, texto);
}

/** Chapa de la situación de una copia. */
export function chapaSituacion(situacion) {
  const s = SITUACIONES[situacion] || { texto: situacion, clase: "" };
  return chapa(s.texto, s.clase);
}

/** Sustituye el contenido de un elemento. */
export function poner(el, ...hijos) {
  el.replaceChildren();
  anadir(el, hijos);
  return el;
}

/**
 * Autoría de una obra como texto: "Miguel de Cervantes, Ana Pérez (traductor)".
 * @param {object} obra Obra de la API.
 * @param {(codigo: string) => string} [nombreRol] Nombre del papel (de los vocabularios).
 */
export function autoria(obra, nombreRol = (codigo) => codigo.toLowerCase()) {
  return (obra.contribuciones || [])
    .map((c) => (c.rol && c.rol !== "AUTOR" ? `${c.nombre} (${nombreRol(c.rol)})` : c.nombre))
    .join(", ");
}

/**
 * Planta para leer: "Baja" -> "Planta baja", "1" -> "Planta 1"; lo demás ("Sótano") tal cual.
 * @param {string} planta Planta como la escribió la biblioteca.
 */
export function textoPlanta(planta) {
  if (/^\d+$/.test(planta)) return `Planta ${planta}`;
  if (/^(baja|alta)$/i.test(planta)) return `Planta ${planta.toLowerCase()}`;
  return planta;
}

/** Dónde está una sección: "Planta baja · Junto a la entrada". */
export function lugarSeccion(seccion) {
  return [textoPlanta(seccion.planta), seccion.lugar].filter(Boolean).join(" · ");
}
