/**
 * Piezas del catálogo compartidas por el quiosco y el portal del socio: dónde buscar una obra.
 */

import { h, lugarSeccion } from "./formato.js";

/** Un sitio por ubicación distinta, mirando primero las copias que se pueden coger ahora. */
export function sitiosDe(copias) {
  const libres = copias.filter((c) => c.situacion === "DISPONIBLE" || c.situacion === "SOLO_SALA");
  const sitios = new Map();
  for (const c of libres.length ? libres : copias) sitios.set(c.ubicacion, c);
  return [...sitios.values()];
}

/** Bloque "Búscalo en": sección con su planta y lugar, y el tejuelo en grande. */
export const sitio = (copia) => h("div.sitio", null,
  h("strong.seccion", null, copia.seccion.nombre),
  h("span", null, lugarSeccion(copia.seccion)),
  h("span.signatura", { "aria-label": `Tejuelo ${copia.ubicacion}` }, copia.ubicacion));
