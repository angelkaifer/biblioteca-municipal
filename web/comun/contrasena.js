/**
 * Cambiar la propia contraseña: lo usan el portal del socio y la vista del personal (también
 * para cambiar la provisional que da un administrador antes de poder seguir).
 */

import { api, sesion } from "./api.js";
import { h } from "./formato.js";
import { campo, dialogoFormulario } from "./ui.js";

/**
 * Diálogo para cambiar la contraseña. La API cierra todas las sesiones y devuelve una nueva,
 * que se guarda para seguir aquí.
 * @param {object} [opciones]
 * @param {string} [opciones.titulo] Título del diálogo.
 * @param {string} [opciones.explicacion] Texto bajo los campos.
 * @param {string} [opciones.etiquetaActual] Etiqueta del campo de la contraseña actual.
 * @returns {Promise<boolean|null>} true si se cambió; null si se canceló.
 */
export function cambiarContrasena({
  titulo = "Cambiar contraseña",
  explicacion = "Se cerrará la sesión en tus otros dispositivos.",
  etiquetaActual = "Contraseña actual",
} = {}) {
  return dialogoFormulario(titulo,
    h("div.pila", null,
      campo(etiquetaActual, "actual", { type: "password", required: true, autocomplete: "current-password" }),
      campo("Contraseña nueva (mínimo 10 caracteres)", "nueva",
        { type: "password", required: true, minlength: 10, maxlength: 128, autocomplete: "new-password" }),
      campo("Repite la nueva", "repetida",
        { type: "password", required: true, minlength: 10, maxlength: 128, autocomplete: "new-password" }),
      h("p.suave", null, explicacion)),
    async (datos) => {
      if (datos.nueva !== datos.repetida) throw new Error("Las dos contraseñas nuevas no coinciden.");
      const token = await api.post("/auth/contrasena", { actual: datos.actual, nueva: datos.nueva });
      sesion.guardar(token.access_token);
      return true;
    }, { textoBoton: "Cambiar" });
}
