/**
 * Piezas de interfaz compartidas por la vista del personal y el portal del socio: avisos flotantes, diálogos,
 * campos de formulario y tablas. Todo el texto entra como texto, nunca como HTML.
 */

import { h, poner } from "./formato.js";

/** Aviso flotante que desaparece solo. */
export function avisar(texto, tipo = "ok") {
  const caja = document.getElementById("avisos-flotantes");
  const aviso = h(`div.flotante.${tipo}`, { role: tipo === "mal" ? "alert" : "status" }, texto);
  caja.append(aviso);
  setTimeout(() => aviso.remove(), tipo === "mal" ? 8000 : 4000);
}

/** Muestra el error de la API como aviso flotante. */
export function avisarError(error) {
  avisar(error?.message || "Error inesperado", "mal");
}

/** Bloque de error para dentro de una pantalla o diálogo. */
export function cajaError(error, titulo = "No se ha podido completar") {
  return h("div.mensaje.mal", { role: "alert" }, h("strong", null, titulo), error?.message || String(error));
}

/**
 * Campo de formulario con su etiqueta.
 * @param {string} etiqueta Texto visible.
 * @param {string} nombre Nombre del campo (clave en los datos del formulario).
 * @param {object} [atributos] Atributos del input; `opciones` (pares [valor, texto]) lo convierte en select.
 */
export function campo(etiqueta, nombre, atributos = {}) {
  const { opciones, ...resto } = atributos;
  let control;
  if (opciones) {
    control = h("select", { name: nombre, ...resto },
      opciones.map(([valor, texto]) => h("option", { value: valor, selected: String(valor) === String(resto.value ?? "") }, texto)));
  } else if (resto.type === "textarea") {
    const { type: _textarea, value, ...atributosTexto } = resto;
    control = h("textarea", { name: nombre, rows: 3, ...atributosTexto });
    control.value = value ?? ""; // Un textarea no tiene atributo value: el texto va como contenido.
  } else {
    control = h("input", { name: nombre, ...resto });
  }
  return h("label", null, etiqueta, control);
}

/** Casilla de verificación con su texto. */
export function casilla(etiqueta, nombre, marcada = false) {
  return h("label.casilla", null, h("input", { type: "checkbox", name: nombre, checked: marcada }), etiqueta);
}

/** Datos de un formulario como objeto; los vacíos se omiten y las casillas son booleanas. */
export function leerFormulario(formulario) {
  const datos = {};
  for (const control of formulario.elements) {
    if (!control.name) continue;
    if (control.type === "checkbox") datos[control.name] = control.checked;
    else if (control.value.trim() !== "") datos[control.name] = control.value.trim();
  }
  return datos;
}

/**
 * Diálogo con formulario. Llama a `alEnviar(datos)`; si lanza un error, se muestra
 * dentro del diálogo sin cerrarlo, para corregir y reintentar.
 * @returns {Promise<any>} Lo que devuelva `alEnviar`, o null si se cancela.
 */
export function dialogoFormulario(titulo, contenido, alEnviar, { textoBoton = "Guardar", peligro = false } = {}) {
  return new Promise((resolver) => {
    const error = h("div");
    const enviar = h(`button.primario${peligro ? ".peligro" : ""}`, { type: "submit" }, textoBoton);
    const cancelar = h("button", { type: "button" }, "Cancelar");
    const formulario = h("form", { method: "dialog" }, h("h2", null, titulo), contenido, error,
      h("div.fila", null, enviar, cancelar));
    const dialogo = h("dialog", null, formulario);
    let resultado = null;
    cancelar.addEventListener("click", () => dialogo.close());
    dialogo.addEventListener("close", () => { dialogo.remove(); resolver(resultado); });
    formulario.addEventListener("submit", async (evento) => {
      evento.preventDefault();
      enviar.disabled = true;
      poner(error);
      try {
        resultado = (await alEnviar(leerFormulario(formulario), formulario)) ?? true;
        dialogo.close();
      } catch (e) {
        poner(error, cajaError(e));
      } finally {
        enviar.disabled = false;
      }
    });
    document.body.append(dialogo);
    dialogo.showModal();
    formulario.querySelector("input, select, textarea")?.focus();
  });
}

/**
 * Confirmación de una acción irreversible: hay que escribir `clave` para activarla.
 * @returns {Promise<any>} Lo que devuelva `accion`, o null si se cancela.
 */
export function confirmarEscribiendo(titulo, explicacion, clave, accion) {
  const entrada = h("input", { name: "confirmacion", autocomplete: "off", placeholder: clave });
  const contenido = h("div.pila", null, h("p", null, explicacion),
    h("label", null, `Escribe ${clave} para confirmar`, entrada));
  return dialogoFormulario(titulo, contenido, async (datos) => {
    if ((datos.confirmacion || "") !== clave) throw new Error(`Escribe exactamente ${clave}`);
    return accion();
  }, { textoBoton: "Confirmar", peligro: true });
}

/**
 * Tabla simple.
 * @param {string[]} cabeceras Títulos de columna.
 * @param {Array} filas Datos.
 * @param {(fila) => Array} celdas Celdas de cada fila (texto o nodos).
 * @param {(fila) => void} [alPulsar] Si se da, la fila es pulsable.
 */
export function tabla(cabeceras, filas, celdas, alPulsar) {
  if (!filas.length) return h("div.vacio", null, "No hay nada que mostrar.");
  return h("div.tabla-scroll", null, h("table", null,
    h("thead", null, h("tr", null, cabeceras.map((c) => h("th", null, c)))),
    h("tbody", null, filas.map((fila) => h(alPulsar ? "tr.clic" : "tr",
      alPulsar ? { onclick: () => alPulsar(fila), tabindex: 0, onkeydown: (e) => e.key === "Enter" && alPulsar(fila) } : null,
      celdas(fila).map((c) => h("td", null, c)))))));
}

/** Botón que se desactiva mientras su acción está en marcha y avisa si falla. */
export function boton(texto, accion, clase = "") {
  const b = h(`button${clase ? "." + clase.split(" ").join(".") : ""}`, { type: "button" }, texto);
  b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      await accion();
    } catch (e) {
      avisarError(e);
    } finally {
      b.disabled = false;
    }
  });
  return b;
}

/** Paginador "anterior / siguiente" para respuestas paginadas de la API. */
export function paginador(pagina, alCambiar) {
  const { desde, limite, total } = pagina;
  if (total <= limite) return null;
  const hasta = Math.min(desde + limite, total);
  return h("div.fila", null,
    h("button", { type: "button", disabled: desde === 0, onclick: () => alCambiar(Math.max(0, desde - limite)) }, "← Anterior"),
    h("span.suave", null, `${desde + 1}–${hasta} de ${total}`),
    h("button", { type: "button", disabled: hasta >= total, onclick: () => alCambiar(desde + limite) }, "Siguiente →"));
}
