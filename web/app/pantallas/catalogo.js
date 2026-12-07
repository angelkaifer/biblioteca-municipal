/**
 * Catálogo: buscar obras, ver su ficha con las copias y la lista de espera,
 * catalogar (el formulario cambia según el tipo), añadir copias, editar y dar de baja.
 */

import { api } from "../../comun/api.js";
import {
  ESTADOS_FISICOS, TIPOS_OBRA, autoria, chapa, chapaSituacion, euros, fecha, h, poner, vencimiento,
} from "../../comun/formato.js";
import { sugerirSignatura } from "../../comun/signatura.js";
import { cargarVocabularios } from "../../comun/vocabularios.js";
import { avisar, boton, cajaError, campo, casilla, confirmarEscribiendo, dialogoFormulario, paginador, tabla } from "../../comun/ui.js";
import { buscarSocio } from "./comunes.js";

const busqueda = { campo: "titulo", texto: "", desde: 0 }; // Se recuerda al volver de una ficha.
const OPCIONES_ESTADO = Object.entries(ESTADOS_FISICOS);

// ---------------------------------------------------------------- lista

export async function mostrar(contenedor, ctx) {
  const vocab = await cargarVocabularios();
  const nombreRol = (codigo) => vocab.nombre("roles_autoria", codigo);
  const texto = h("input", { name: "texto", value: busqueda.texto, placeholder: "Buscar…", maxlength: 100 });
  const selector = campo("Buscar por", "campo", { opciones: [["titulo", "Título"], ["autor", "Autor"], ["materia", "Materia"]], value: busqueda.campo });
  const resultados = h("div");

  async function cargar() {
    poner(resultados, h("div.vacio", null, "Cargando…"));
    const consulta = { desde: busqueda.desde, limite: 20 };
    if (busqueda.texto) consulta[busqueda.campo] = busqueda.texto;
    try {
      const pagina = await api.get("/obras", consulta);
      poner(resultados,
        tabla(["Obra", "Tipo", "Año", "Copias libres"], pagina.elementos, (o) => [
          h("div", null, h("strong", null, o.titulo), h("div.suave", null, autoria(o, nombreRol))),
          TIPOS_OBRA[o.tipo] || o.tipo,
          o.anio,
          chapa(`${o.disponibilidad.disponibles} de ${o.disponibilidad.total}`, o.disponibilidad.disponibles ? "ok" : "aviso"),
        ], (o) => ctx.ir(`/catalogo/obra/${o.id}`)),
        paginador(pagina, (desde) => { busqueda.desde = desde; cargar(); }));
    } catch (error) {
      poner(resultados, cajaError(error));
    }
  }

  const formulario = h("form.fila", {
    onsubmit: (e) => {
      e.preventDefault();
      Object.assign(busqueda, { campo: selector.querySelector("select").value, texto: texto.value.trim(), desde: 0 });
      cargar();
    },
  }, selector, h("label.crece", null, "Texto", texto), h("button.primario", { type: "submit" }, "Buscar"));

  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Catálogo"),
      h("button", { type: "button", onclick: () => ctx.ir("/catalogo/nueva") }, "+ Catalogar obra")),
    h("div.tarjeta", null, formulario), resultados);
  await cargar();
  setTimeout(() => texto.focus(), 0);
}

// ---------------------------------------------------------------- ficha de obra

function datosObra(obra, vocab) {
  const filas = [
    ["Autoría", autoria(obra, (codigo) => vocab.nombre("roles_autoria", codigo)) || "—"],
    ["Año", obra.anio],
    ["Editorial", obra.editorial || "—"],
    ["Idioma", vocab.nombre("idiomas", obra.idioma)],
    ["Materias", obra.materias.join(", ") || "—"],
  ];
  if (obra.tipo === "libro") filas.push(["ISBN", obra.isbn], ["Páginas", obra.paginas], ["Edición", obra.edicion ?? "—"]);
  if (obra.tipo === "revista") filas.push(["ISSN", obra.issn], ["Número", obra.numero], ["Publicada", fecha(obra.fecha_publicacion)]);
  if (obra.tipo === "audiovisual") filas.push(["EAN", obra.ean], ["Formato", vocab.nombre("formatos", obra.formato)], ["Duración", `${obra.duracion_min} min`]);
  if (obra.edad_minima) filas.push(["Edad mínima", `${obra.edad_minima} años`]);
  filas.push(["Préstamo", `${obra.plazo_prestamo_dias} días · multa ${euros(obra.multa_diaria)}/día`]);
  return h("dl.datos", null, filas.map(([dt, dd]) => [h("dt", null, dt), h("dd", null, String(dd))]));
}

export async function mostrarObra(contenedor, ctx, { id }) {
  const [obra, copias, espera, vocab, secciones] = await Promise.all([
    api.get(`/obras/${id}`), api.get(`/obras/${id}/ejemplares`), api.get(`/obras/${id}/lista-espera`), cargarVocabularios(),
    api.get("/secciones"),
  ]);
  const recargar = () => mostrarObra(contenedor, ctx, { id });

  const tablaCopias = tabla(["Código", "Ubicación", "Situación", "Estado", "Valor", "Detalle", ""], copias, (c) => [
    h("span.mono", null, c.codigo_barras),
    h("div", null, h("span.mono", null, c.ubicacion), h("div.suave", null, c.seccion.nombre)),
    h("div.fila", null, chapaSituacion(c.situacion), c.solo_sala && c.situacion !== "SOLO_SALA" ? chapa("Solo sala", "info") : null),
    ESTADOS_FISICOS[c.estado_fisico] || c.estado_fisico,
    euros(c.valor_reposicion),
    detalleCopia(c, ctx),
    c.de_baja ? null : h("div.fila", null,
      h("button.enlace", { type: "button", onclick: () => ctx.ir(`/mostrador/${encodeURIComponent(c.codigo_barras)}`) }, "Mostrador"),
      h("button.enlace", { type: "button", onclick: () => editarCopia(c, obra, secciones).then((r) => r && recargar()) }, "Editar"),
      h("button.enlace", {
        type: "button",
        onclick: () => confirmarEscribiendo("Dar de baja la copia",
          "La copia deja de estar en el catálogo para siempre (pérdida o retirada). No se puede deshacer.",
          c.codigo_barras, () => api.post(`/ejemplares/${encodeURIComponent(c.codigo_barras)}/baja`))
          .then((r) => { if (r) { avisar(`${c.codigo_barras} dada de baja`); recargar(); } }),
      }, "Baja")),
  ]);

  const listaEspera = espera.length
    ? h("ol", null, espera.map((s) => h("li", null,
      h("button.enlace", { type: "button", onclick: () => ctx.ir(`/socios/${s.id}`) }, s.nombre_completo), " ",
      h("button.enlace", {
        type: "button",
        onclick: () => dialogoFormulario("Quitar de la lista de espera",
          h("p", null, `${s.nombre_completo} deja de esperar «${obra.titulo}».`),
          () => api.borrar(`/reservas/${obra.id}`, { socio_id: s.id }), { textoBoton: "Quitar", peligro: true })
          .then((r) => r && recargar()),
      }, "(quitar)"))))
    : h("p.suave", null, "Nadie espera esta obra.");

  poner(contenedor,
    h("div", null, h("button.enlace", { type: "button", onclick: () => ctx.ir("/catalogo") }, "← Catálogo")),
    h("div.tarjeta.pila", null,
      h("div.fila.separada", null,
        h("div", null, h("h1", null, obra.titulo), obra.subtitulo ? h("p.suave", null, obra.subtitulo) : null),
        h("div.fila", null, chapa(TIPOS_OBRA[obra.tipo]),
          chapa(`${obra.disponibilidad.disponibles} de ${obra.disponibilidad.total} libres`, obra.disponibilidad.disponibles ? "ok" : "aviso"))),
      datosObra(obra, vocab),
      h("div.acciones", null, h("button", { type: "button", onclick: () => editarObra(obra, vocab).then((r) => r && recargar()) }, "Editar datos"))),
    h("div.tarjeta.pila", null,
      h("div.fila.separada", null, h("h2", null, "Copias"),
        h("button", { type: "button", onclick: () => nuevaCopia(obra, secciones).then((r) => r && recargar()) }, "+ Añadir copia")),
      tablaCopias),
    h("div.tarjeta.pila", null,
      h("div.fila.separada", null, h("h2", null, "Lista de espera"),
        h("button", { type: "button", onclick: () => apuntar(obra).then((r) => r && recargar()) }, "+ Apuntar socio")),
      listaEspera));
}

function detalleCopia(copia, ctx) {
  if (copia.prestamo) {
    const v = vencimiento(copia.prestamo.fecha_limite, ctx.biblioteca.hoy);
    return h("div", null, h("span", null, copia.prestamo.socio_nombre), h("div", null, chapa(v.texto, v.clase)));
  }
  if (copia.aviso) return h("span", null, `Para ${copia.aviso.socio_nombre} hasta ${fecha(copia.aviso.fecha_limite)}`);
  return copia.de_baja ? null : h("span.suave", null, `Alta ${fecha(copia.fecha_alta)}`);
}

/**
 * Sección (desplegable de las activas) + signatura con la propuesta de autor y título, y
 * cómo quedará el tejuelo. Una copia que sigue en una sección ya retirada la conserva en la lista.
 */
function camposCopia(obra, secciones, copia = {}) {
  const propuesta = sugerirSignatura(obra);
  const opciones = secciones.map((s) => [s.codigo, `${s.codigo} · ${s.nombre}`]);
  if (copia.seccion && !secciones.some((s) => s.codigo === copia.seccion.codigo)) {
    opciones.push([copia.seccion.codigo, `${copia.seccion.codigo} · ${copia.seccion.nombre} (retirada)`]);
  }
  const seccion = campo("Sección", "seccion", {
    opciones: [["", "Elige la sección…"], ...opciones], value: copia.seccion?.codigo || "", required: true,
  });
  const signatura = campo("Signatura", "signatura", {
    value: copia.signatura ?? propuesta, required: true, maxlength: 24, autocomplete: "off", "aria-describedby": "ayuda-signatura",
  });
  const tejuelo = h("strong.mono");
  const actualizar = () => {
    const codigo = seccion.querySelector("select").value;
    tejuelo.textContent = codigo ? `${codigo} ${signatura.querySelector("input").value.trim()}` : "—";
  };
  seccion.addEventListener("change", actualizar);
  signatura.addEventListener("input", actualizar);
  actualizar();
  return [
    secciones.length ? null : h("div.mensaje.aviso", null, "No hay secciones activas: créalas antes en la pantalla Secciones."),
    seccion,
    signatura,
    h("p.suave.ayuda", { id: "ayuda-signatura" },
      `Propuesta: ${propuesta} (3 letras del primer apellido del autor y 3 del título). Cámbiala si vuestro criterio es otro. Tejuelo: `,
      tejuelo),
    campo("Estado", "estado_fisico", { opciones: OPCIONES_ESTADO, value: copia.estado_fisico || "BUENO" }),
    campo("Valor de reposición (€)", "valor_reposicion", {
      type: "number", min: "0", step: "0.01", value: copia.valor_reposicion ?? "",
      placeholder: copia.valor_reposicion ? "" : "Por defecto, el del tipo de obra",
    }),
    casilla("Solo consulta en sala (no se presta)", "solo_sala", Boolean(copia.solo_sala)),
  ];
}

function nuevaCopia(obra, secciones) {
  return dialogoFormulario(`Añadir copia de «${obra.titulo}»`,
    h("div.pila", null, campo("Código de barras", "codigo_barras", { required: true, maxlength: 30, autocomplete: "off" }),
      camposCopia(obra, secciones)),
    async (datos) => {
      const copia = await api.post("/ejemplares", { ...datos, obra_id: obra.id, codigo_barras: datos.codigo_barras.toUpperCase() });
      avisar(copia.situacion === "APARTADO" ? `${copia.codigo_barras} añadida y apartada para el primero de la lista` : `${copia.codigo_barras} añadida`);
      return copia;
    });
}

function editarCopia(copia, obra, secciones) {
  return dialogoFormulario(`Editar ${copia.codigo_barras}`, h("div.pila", null, camposCopia(obra, secciones, copia)), async (datos) => {
    const r = await api.patch(`/ejemplares/${encodeURIComponent(copia.codigo_barras)}`, datos);
    avisar("Copia actualizada");
    return r;
  });
}

function apuntar(obra) {
  return dialogoFormulario(`Apuntar a la lista de espera de «${obra.titulo}»`,
    campo("Socio (carnet o DNI/NIE)", "socio", { required: true, autocomplete: "off" }),
    async (datos) => {
      const socio = await buscarSocio(datos.socio);
      if (!socio) throw new Error("No hay ningún socio con ese carnet o documento.");
      const r = await api.post("/reservas", { obra_id: obra.id, socio_id: socio.id });
      avisar(`${socio.nombre} apuntado en el puesto ${r.posicion}`);
      return r;
    }, { textoBoton: "Apuntar" });
}

// ---------------------------------------------------------------- alta y edición de obras

/**
 * Editor de autoría: una fila por persona con su nombre y su papel, para añadir y quitar.
 * @returns {{elemento: HTMLElement, leer: () => Array<{nombre: string, rol: string}>}}
 */
function editorAutoria(roles, contribuciones = []) {
  const opciones = roles.map((r) => [r.codigo, r.nombre.charAt(0).toUpperCase() + r.nombre.slice(1)]);
  const filas = h("div.pila.filas-autoria");

  function fila({ nombre = "", rol = "AUTOR" } = {}) {
    const el = h("div.fila-autoria", null,
      h("input", { "aria-label": "Nombre de la persona", value: nombre, maxlength: 100, placeholder: "Nombre y apellidos" }),
      h("select", { "aria-label": "Papel" }, opciones.map(([v, t]) => h("option", { value: v, selected: v === rol }, t))),
      h("button.enlace", {
        type: "button", "aria-label": "Quitar esta persona",
        onclick: () => {
          el.remove();
          if (!filas.children.length) filas.append(fila());
        },
      }, "Quitar"));
    return el;
  }

  (contribuciones.length ? contribuciones : [{}]).forEach((c) => filas.append(fila(c)));
  const anadir = h("button", {
    type: "button",
    onclick: () => {
      const nueva = fila();
      filas.append(nueva);
      nueva.querySelector("input").focus();
    },
  }, "+ Añadir persona");
  return {
    elemento: h("fieldset", null, h("legend", null, "Autoría"), filas, anadir),
    leer: () => [...filas.querySelectorAll(".fila-autoria")]
      .map((f) => ({ nombre: f.querySelector("input").value.trim(), rol: f.querySelector("select").value }))
      .filter((c) => c.nombre),
  };
}

const leerMaterias = (texto) => (texto || "").split(",").map((m) => m.trim()).filter(Boolean);

const ENTEROS = ["anio", "paginas", "edicion", "numero", "duracion_min", "edad_minima"];

/** Convierte los datos del formulario al JSON de la API (números, listas). */
function aJson(datos, editor) {
  const json = { ...datos, contribuciones: editor.leer() };
  for (const clave of ENTEROS) if (clave in json) json[clave] = Number(json[clave]);
  if ("materias" in json) json.materias = leerMaterias(json.materias);
  return json;
}

/** Campos comunes a todos los tipos. Devuelve también el editor de autoría para leerlo al enviar. */
function camposComunes(vocab, obra = {}) {
  const editor = editorAutoria(vocab.roles_autoria, obra.contribuciones);
  const campos = [
    campo("Título", "titulo", { required: true, value: obra.titulo || "", maxlength: 200 }),
    campo("Subtítulo", "subtitulo", { value: obra.subtitulo || "", maxlength: 200 }),
    h("div.rejilla", null,
      campo("Editorial", "editorial", { value: obra.editorial || "", maxlength: 100 }),
      campo("Idioma", "idioma", { opciones: vocab.idiomas.map((i) => [i.codigo, i.nombre]), value: obra.idioma || "es" })),
    editor.elemento,
    campo("Materias separadas por comas", "materias", { value: (obra.materias || []).join(", "), placeholder: "Novela, Clásicos" }),
  ];
  return { campos, editor };
}

function camposDeTipo(tipo, vocab, obra = {}, alta = true) {
  const anio = campo("Año", "anio", { type: "number", required: true, value: obra.anio ?? "", min: 1400, max: 2100 });
  if (tipo === "libro") {
    return [alta ? campo("ISBN", "isbn", { required: true, value: obra.isbn || "" }) : null, anio,
      campo("Páginas", "paginas", { type: "number", min: 1, required: true, value: obra.paginas ?? "" }),
      campo("Edición", "edicion", { type: "number", min: 1, value: obra.edicion ?? "" })];
  }
  if (tipo === "revista") {
    return alta ? [campo("ISSN", "issn", { required: true }), campo("Número", "numero", { type: "number", min: 1, required: true }),
      campo("Fecha de publicación", "fecha_publicacion", { type: "date", required: true })] : [];
  }
  return [alta ? campo("EAN", "ean", { required: true }) : null, anio,
    campo("Formato", "formato", { opciones: vocab.formatos.map((f) => [f.codigo, f.nombre]), value: obra.formato || "DVD" }),
    campo("Duración (min)", "duracion_min", { type: "number", min: 1, required: true, value: obra.duracion_min ?? "" }),
    campo("Edad mínima", "edad_minima", { type: "number", min: 0, max: 18, value: obra.edad_minima ?? 0 })];
}

export async function mostrarNueva(contenedor, ctx) {
  const vocab = await cargarVocabularios();
  const especificos = h("div.rejilla");
  const comunes = h("div.pila");
  const selector = campo("Tipo", "tipo", { opciones: Object.entries(TIPOS_OBRA), value: "libro" });
  const tipo = selector.querySelector("select");
  let editor;
  // Pinta los campos vacíos o con los datos propuestos por una fuente externa (que el personal revisa).
  const pintar = (datos = {}) => {
    const comun = camposComunes(vocab, datos);
    editor = comun.editor;
    poner(comunes, comun.campos);
    poner(especificos, camposDeTipo(tipo.value, vocab, datos));
  };
  const buscador = buscadorIsbn((propuesta) => pintar(propuesta));
  tipo.addEventListener("change", () => {
    buscador.hidden = tipo.value !== "libro";
    pintar();
  });
  pintar();
  const error = h("div");
  const formulario = h("form.tarjeta.pila", null, selector, buscador, comunes, especificos, error,
    h("div.acciones", null, h("button.primario", { type: "submit" }, "Catalogar"),
      h("button", { type: "button", onclick: () => ctx.ir("/catalogo") }, "Cancelar")));
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    poner(error);
    const datos = Object.fromEntries([...new FormData(formulario)].filter(([k, v]) => k !== "isbn_buscar" && String(v).trim() !== "").map(([k, v]) => [k, String(v).trim()]));
    try {
      const obra = await api.post("/obras", aJson(datos, editor));
      avisar(`«${obra.titulo}» catalogada. Añade ahora sus copias.`);
      ctx.ir(`/catalogo/obra/${obra.id}`);
    } catch (e) {
      poner(error, cajaError(e));
    }
  });
  poner(contenedor, h("h1", null, "Catalogar obra"), formulario);
}

/**
 * Caja «Rellenar desde ISBN»: pregunta a las fuentes que configure la biblioteca y entrega
 * la ficha propuesta. No guarda nada: el formulario se rellena para revisarlo.
 * @param {(propuesta: object) => void} alEncontrar
 */
function buscadorIsbn(alEncontrar) {
  const entrada = h("input", { name: "isbn_buscar", "aria-label": "ISBN a buscar", placeholder: "ISBN (10 o 13 cifras)", autocomplete: "off", maxlength: 20 });
  const estado = h("p.suave", { role: "status" }, "Trae la ficha de catálogos externos para no teclearla; luego revísala.");
  const buscar = async () => {
    const isbn = entrada.value.trim();
    if (!isbn) return entrada.focus();
    poner(estado, "Buscando…");
    try {
      const propuesta = await api.get(`/catalogo/isbn/${encodeURIComponent(isbn)}`);
      alEncontrar(propuesta);
      const faltan = [["anio", "año"], ["paginas", "páginas"], ["idioma", "idioma"]].filter(([k]) => propuesta[k] == null).map(([, t]) => t);
      poner(estado, `Datos de ${propuesta.fuente}: revísalos antes de catalogar.${faltan.length ? ` Falta: ${faltan.join(", ")}.` : ""}`);
    } catch (e) {
      poner(estado, e.estado === 404 ? "Ninguna fuente tiene ese ISBN: rellena la ficha a mano." : e.message);
    }
  };
  entrada.addEventListener("keydown", (evento) => {
    if (evento.key === "Enter") {
      evento.preventDefault(); // Enter busca; no envía el formulario de catalogar.
      buscar();
    }
  });
  return h("fieldset.buscador-isbn", null, h("legend", null, "Rellenar desde ISBN"),
    h("div.acciones", null, entrada, h("button", { type: "button", onclick: buscar }, "Buscar")), estado);
}

function editarObra(obra, vocab) {
  const { campos, editor } = camposComunes(vocab, obra);
  const contenido = h("div.pila", null, campos, h("div.rejilla", null, camposDeTipo(obra.tipo, vocab, obra, false)));
  return dialogoFormulario("Editar datos de la obra", contenido, async (datos) => {
    const json = aJson(datos, editor);
    // Vaciar un campo opcional = borrarlo.
    for (const clave of ["subtitulo", "editorial"]) if (!(clave in json)) json[clave] = null;
    if (!("materias" in json)) json.materias = [];
    const r = await api.patch(`/obras/${obra.id}`, json);
    avisar("Obra actualizada");
    return r;
  });
}
