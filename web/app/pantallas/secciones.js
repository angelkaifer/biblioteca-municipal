/**
 * Secciones: las zonas de la biblioteca (código del tejuelo, nombre, planta y lugar).
 *
 * Son datos de cada biblioteca: aquí se dan de alta, se cambian (una mudanza se edita una
 * vez y la ven todas sus copias) y se retiran cuando se quedan vacías. Nada se borra.
 */

import { api } from "../../comun/api.js";
import { chapa, h, poner, textoPlanta } from "../../comun/formato.js";
import { avisar, boton, campo, dialogoFormulario, tabla } from "../../comun/ui.js";

const CODIGO_MAXIMO = 5;

function camposSeccion(seccion = {}) {
  return [
    campo("Nombre para el público", "nombre", { value: seccion.nombre || "", required: true, maxlength: 60, placeholder: "Ej.: Narrativa adultos" }),
    campo("Planta", "planta", { value: seccion.planta || "", required: true, maxlength: 20, placeholder: "Ej.: Baja, 1, Sótano" }),
    campo("Lugar (opcional)", "lugar", { value: seccion.lugar || "", maxlength: 80, placeholder: "Ej.: Junto a la entrada" }),
    campo("Orden en las listas", "orden", { type: "number", min: "0", step: "1", value: seccion.orden ?? 0, required: true }),
  ];
}

function nuevaSeccion(siguienteOrden) {
  return dialogoFormulario("Nueva sección", h("div.pila", null,
    campo("Código del tejuelo", "codigo", {
      required: true, maxlength: CODIGO_MAXIMO, autocomplete: "off", placeholder: "Ej.: N, I, DVD, 5",
      pattern: `[A-Za-z0-9]{1,${CODIGO_MAXIMO}}`, title: `De 1 a ${CODIGO_MAXIMO} letras sin tildes o cifras`,
      "aria-describedby": "ayuda-codigo",
    }),
    h("p.suave.ayuda", { id: "ayuda-codigo" },
      "Lo que va impreso arriba en el tejuelo. No se puede cambiar después, porque habría que reetiquetar las copias."),
    camposSeccion({ orden: siguienteOrden })), async (datos) => {
    const seccion = await api.post("/secciones", { ...datos, codigo: datos.codigo.toUpperCase(), orden: Number(datos.orden) });
    avisar(`Sección ${seccion.codigo} creada`);
    return seccion;
  });
}

function editarSeccion(seccion) {
  return dialogoFormulario(`Editar sección ${seccion.codigo}`, h("div.pila", null, camposSeccion(seccion)), async (datos) => {
    // Un lugar vacío se borra (el formulario no envía los campos vacíos).
    const r = await api.patch(`/secciones/${encodeURIComponent(seccion.codigo)}`,
      { ...datos, lugar: datos.lugar ?? null, orden: Number(datos.orden) });
    avisar(`Sección ${r.codigo} actualizada: sus ${r.copias} copias ya lo muestran`);
    return r;
  });
}

export async function mostrar(contenedor, ctx) {
  const secciones = await api.get("/secciones", { todas: true });
  const recargar = () => mostrar(contenedor, ctx);
  const siguienteOrden = secciones.length ? Math.max(...secciones.map((s) => s.orden)) + 10 : 0;
  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Secciones"),
      h("button", { type: "button", onclick: () => nuevaSeccion(siguienteOrden).then((r) => r && recargar()) }, "+ Nueva sección")),
    h("p.suave", null, "Zonas de la biblioteca. La ubicación de cada copia es el código de su sección más su signatura "
      + "(N + RUI som = N RUI som). El quiosco muestra el nombre, la planta y el lugar."),
    h("div.tarjeta", null, tabla(["Código", "Nombre", "Planta", "Lugar", "Orden", "Copias", "Estado", ""], secciones, (s) => [
      h("span.mono", null, s.codigo),
      s.nombre,
      textoPlanta(s.planta),
      s.lugar || "—",
      s.orden,
      s.copias,
      s.activa ? chapa("Activa", "ok") : chapa("Retirada", "aviso"),
      h("div.fila", null,
        h("button.enlace", { type: "button", onclick: () => editarSeccion(s).then((r) => r && recargar()) }, "Editar"),
        s.activa
          ? boton("Retirar", async () => {
            await api.post(`/secciones/${encodeURIComponent(s.codigo)}/retirar`);
            avisar(`Sección ${s.codigo} retirada`);
            await recargar();
          }, "enlace")
          : boton("Reactivar", async () => {
            await api.post(`/secciones/${encodeURIComponent(s.codigo)}/reactivar`);
            avisar(`Sección ${s.codigo} activa otra vez`);
            await recargar();
          }, "enlace")),
    ])));
}
