/**
 * Protección de datos, común al personal y al portal: descargar los datos de un socio y la hoja
 * informativa (art. 13 RGPD) para leer o imprimir.
 */

import { api } from "./api.js";
import { h } from "./formato.js";

/**
 * Descarga como fichero JSON todo lo que la biblioteca guarda de un socio.
 * @param {number} idSocio Id del socio.
 * @param {string} numeroCarnet Para el nombre del fichero.
 */
export async function descargarDatos(idSocio, numeroCarnet) {
  const datos = await api.get(`/socios/${idSocio}/datos`);
  const fichero = new Blob([JSON.stringify(datos, null, 2)], { type: "application/json" });
  const enlace = h("a", { href: URL.createObjectURL(fichero), download: `datos-socio-${numeroCarnet}.json` });
  document.body.append(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(enlace.href), 1000);
}

/**
 * Bloque con el texto informativo: un párrafo por línea, la primera palabra de cada una en negrita
 * ("Responsable:", "Finalidad:"...).
 * @param {{biblioteca: string, texto: string, contacto_dpd: string|null}} info Respuesta de /privacidad/informacion.
 */
export function bloqueInformacion(info) {
  const lineas = info.texto.split("\n").filter((l) => l.trim());
  return h("div.pila.informacion-privacidad", null,
    lineas.map((linea) => {
      const [titulo, ...resto] = linea.split(":");
      return resto.length ? h("p", null, h("strong", null, `${titulo}:`), resto.join(":")) : h("p", null, linea);
    }),
    info.contacto_dpd ? h("p", null, h("strong", null, "Delegado de protección de datos:"), ` ${info.contacto_dpd}`) : null);
}

/** Abre una ventana con la hoja informativa lista para imprimir (para entregarla con la inscripción). */
export async function imprimirInformacion() {
  const info = await api.get("/privacidad/informacion");
  const ventana = window.open("", "_blank", "width=800,height=900");
  if (!ventana) throw new Error("El navegador ha bloqueado la ventana: permite las ventanas emergentes de esta web");
  const doc = ventana.document;
  doc.title = `Protección de datos · ${info.biblioteca}`;
  const estilo = doc.createElement("style");
  estilo.textContent = "body{font:15px/1.5 system-ui,sans-serif;max-width:42rem;margin:2rem auto;padding:0 1rem}"
    + "h1{font-size:1.3rem}.firma{margin-top:3rem;display:flex;gap:2rem}.firma div{flex:1;border-top:1px solid #000;padding-top:.3rem}";
  doc.head.append(estilo);
  const titulo = doc.createElement("h1");
  titulo.textContent = `${info.biblioteca}: información sobre protección de datos`;
  const firma = doc.createElement("div");
  firma.className = "firma";
  for (const texto of ["Nombre y firma del socio (o de su madre, padre o tutor si es menor de 14 años)", "Fecha"]) {
    const linea = doc.createElement("div");
    linea.textContent = texto;
    firma.append(linea);
  }
  doc.body.append(titulo, doc.importNode(bloqueInformacion(info), true), firma);
  ventana.focus();
  ventana.print();
}
