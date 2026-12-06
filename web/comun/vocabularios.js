/**
 * Listas cerradas del catálogo (idiomas, papeles de autoría, formatos), tal como las
 * define el dominio. Se piden una vez a la API y se reutilizan.
 */

import { api } from "./api.js";

let pendiente = null;

/**
 * @returns {Promise<{idiomas: Array, roles_autoria: Array, formatos: Array,
 *   nombre: (lista: string, codigo: string) => string}>}
 */
export function cargarVocabularios() {
  pendiente ??= api.get("/vocabularios").then((v) => ({
    ...v,
    /** Nombre para mostrar de un código, o el propio código si no está en la lista. */
    nombre(lista, codigo) {
      return v[lista].find((o) => o.codigo === codigo)?.nombre ?? codigo;
    },
  })).catch((error) => {
    pendiente = null; // Si falla, el siguiente intento vuelve a pedirlo.
    throw error;
  });
  return pendiente;
}
