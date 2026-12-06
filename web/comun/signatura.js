/**
 * Signatura sugerida para una copia nueva: la parte del tejuelo bajo el código de sección.
 *
 * Criterio habitual en las bibliotecas públicas españolas: 3 letras del primer apellido del
 * autor en mayúsculas y 3 del título (sin el artículo inicial) en minúsculas. «Carlos Ruiz
 * Zafón» + «La sombra del viento» -> «RUI som». Sin autor, el título va en mayúsculas; en las
 * revistas, título y número («MUY 412»). Es solo una propuesta: cada biblioteca la cambia.
 */

const ARTICULOS = new Set(["el", "la", "los", "las", "lo", "un", "una", "unos", "unas", "the", "a", "an", "le", "les", "l", "il", "der", "die", "das"]);
const PARTICULAS = new Set(["de", "del", "la", "las", "los", "y", "i", "van", "von", "der", "da", "di", "du", "le"]);

/** Solo letras, sin tildes: "Saint-Exupéry" -> "SaintExupery". */
const letras = (palabra) => palabra.normalize("NFD").replace(/[^\p{L}]/gu, "");

/** Primer apellido de un nombre escrito "Nombre Apellido1 Apellido2" o "Apellido, Nombre". */
export function primerApellido(nombre) {
  if (nombre.includes(",")) return nombre.split(",")[0].trim().split(/\s+/)[0];
  const palabras = nombre.trim().split(/\s+/)
    .filter((p) => !PARTICULAS.has(p.toLowerCase()) && !/^\p{L}\.$/u.test(p)); // Sin "de" ni iniciales ("J.").
  return palabras.length > 1 ? palabras[1] : palabras[0] || "";
}

/** Primera palabra del título que no es un artículo: "La sombra del viento" -> "sombra". */
export function palabraDelTitulo(titulo) {
  const palabras = titulo.trim().split(/[\s']+/);
  return palabras.find((p) => !ARTICULOS.has(letras(p).toLowerCase())) || palabras[0] || "";
}

/**
 * @param {{titulo: string, tipo: string, numero?: number, contribuciones: Array<{nombre: string}>}} obra
 * @returns {string} La signatura propuesta (p. ej. "RUI som").
 */
export function sugerirSignatura(obra) {
  const titulo = letras(palabraDelTitulo(obra.titulo));
  if (obra.tipo === "revista") return `${titulo.slice(0, 3).toUpperCase()} ${String(obra.numero).padStart(3, "0")}`;
  const autor = obra.contribuciones?.[0]?.nombre;
  if (!autor) return titulo.slice(0, 3).toUpperCase();
  return `${letras(primerApellido(autor)).slice(0, 3).toUpperCase()} ${titulo.slice(0, 3).toLowerCase()}`;
}
