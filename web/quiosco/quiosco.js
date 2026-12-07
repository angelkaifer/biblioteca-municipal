/**
 * Quiosco de la entrada: buscar una obra y ver si hay copia libre y en qué estantería.
 *
 * - Sin sesión y sin datos de nadie: la API pública nunca dice quién tiene una copia ni quién va a una actividad.
 * - En el inicio, además, las próximas actividades (para apuntarse, en el mostrador o en Mi biblioteca).
 * - Rutas: "#/" inicio, "#/buscar?texto=…&campo=…&tipo=…&disponibles=1" resultados, "#/obra/{id}" ficha.
 *   ``campo`` solo lo ponen los atajos (tema, autor); lo que se escribe busca en título, autor y tema a la vez.
 * - A los 50 segundos sin tocar la pantalla pregunta "¿Sigues ahí?"; a los 60 vuelve al inicio
 *   y quita la letra grande, para que la siguiente persona encuentre el quiosco limpio.
 */

import { api } from "../comun/api.js";
import { datosActividad } from "../comun/actividades.js";
import { sitio, sitiosDe } from "../comun/catalogo.js";
import { SITUACIONES, TIPOS_OBRA, autoria, chapa, h, poner } from "../comun/formato.js";

const AVISO_MS = 50_000;
const CUENTA_ATRAS_S = 10;
const NOVEDADES = 8;
const ACTIVIDADES = 4;
const RELACIONADAS = 6;
const TIPOS = [["", "Todo"], ["libro", "Libros"], ["revista", "Revistas"], ["audiovisual", "Películas"]];
const CAMPOS = { autor: "Autor", materia: "Tema" };
const contenido = document.getElementById("contenido");
let materias = null;

function mensajeError(error) {
  if (error.codigo === "DEMASIADAS_PETICIONES") return "Hay muchas consultas ahora mismo. Espera un momento y vuelve a intentarlo.";
  if (error.codigo === "SIN_CONEXION") return "No hay conexión con el catálogo. Avisa en el mostrador.";
  if (error.estado === 404) return "No hemos encontrado esa obra.";
  return "No se ha podido consultar el catálogo. Pregunta en el mostrador.";
}

const avisoError = (error) => h("div.mensaje.mal.aviso-grande", { role: "alert" }, mensajeError(error));

/** Enlace interno a resultados: solo guarda en la dirección los filtros con valor. */
function irABuscar({ texto = "", campo = "", tipo = "", disponibles = false }) {
  const params = new URLSearchParams();
  if (texto) params.set("texto", texto);
  if (texto && campo) params.set("campo", campo);
  if (tipo) params.set("tipo", tipo);
  if (disponibles) params.set("disponibles", "1");
  location.hash = `#/buscar?${params}`;
}

// ---------------------------------------------------------------- inicio y búsqueda

/** Caja única de búsqueda con los filtros de tipo y disponibilidad. */
function buscador(actual = { texto: "", campo: "", tipo: "", disponibles: false }) {
  const filtros = { ...actual };
  const entrada = h("input", {
    name: "texto", value: actual.texto, placeholder: "Título, autor o tema…", autocomplete: "off",
    "aria-label": "Qué buscas", maxlength: 100, enterkeyhint: "search",
    // Escribir otra cosa vuelve a buscar en todo, no solo en el tema o autor del atajo.
    oninput: () => { filtros.campo = ""; poner(etiquetaCampo); },
  });
  const etiquetaCampo = h("span.campo-activo");
  if (CAMPOS[actual.campo]) poner(etiquetaCampo, chapa(`Buscando por ${CAMPOS[actual.campo].toLowerCase()}`, "info"));
  // Sin texto también se puede mirar, por ejemplo, "todas las películas disponibles".
  const relanzar = () => {
    const texto = entrada.value.trim();
    if (texto || filtros.tipo || filtros.disponibles) irABuscar({ ...filtros, texto });
  };
  const botonesTipo = TIPOS.map(([valor, etiqueta]) => h("button", {
    type: "button", "aria-pressed": String(valor === filtros.tipo),
    onclick: (e) => {
      filtros.tipo = valor;
      for (const b of botonesTipo) b.setAttribute("aria-pressed", String(b === e.currentTarget));
      relanzar();
    },
  }, etiqueta));
  const botonDisponibles = h("button", {
    type: "button", "aria-pressed": String(filtros.disponibles),
    onclick: () => {
      filtros.disponibles = !filtros.disponibles;
      botonDisponibles.setAttribute("aria-pressed", String(filtros.disponibles));
      relanzar();
    },
  }, "Solo disponibles");
  const formulario = h("form.buscador", {
    role: "search",
    onsubmit: (e) => { e.preventDefault(); relanzar(); },
  },
  h("div.caja", null, entrada, h("button.primario", { type: "submit" }, "Buscar")),
  h("div.filtros", { role: "group", "aria-label": "Filtros" }, botonesTipo, botonDisponibles, etiquetaCampo));
  return { formulario, entrada };
}

function tarjetaObra(obra) {
  const { disponibles, total } = obra.disponibilidad;
  return h("button.resultado", { type: "button", onclick: () => { location.hash = `#/obra/${obra.id}`; } },
    h("span.titulo", null, obra.titulo),
    h("span.suave", null, [autoria(obra), obra.anio].filter(Boolean).join(" · ")),
    h("span", null, chapa(TIPOS_OBRA[obra.tipo] || obra.tipo, "info"), " ",
      disponibles ? chapa(`${disponibles} disponible${disponibles > 1 ? "s" : ""}`, "ok")
        : chapa(total ? "Todas prestadas" : "Sin copias", "aviso")));
}

/** Rellena ``zona`` con una fila de tarjetas; si falla o no hay nada, la deja vacía (es un extra). */
async function filaDeObras(zona, titulo, params, excluir = null) {
  try {
    const pagina = await api.get("/obras", params);
    const obras = pagina.elementos.filter((o) => o.id !== excluir).slice(0, RELACIONADAS);
    poner(zona, obras.length ? [h("h2", null, titulo), h("div.resultados", null, obras.map(tarjetaObra))] : null);
  } catch {
    poner(zona);
  }
}

async function inicio() {
  const { formulario, entrada } = buscador();
  const zonaMaterias = h("div.materias");
  const zonaNovedades = h("section.novedades");
  const zonaActividades = h("section.novedades");
  poner(contenido, h("h1.pregunta", null, "¿Qué buscas?"), formulario,
    h("h2.suave", null, "O explora por tema"), zonaMaterias, zonaActividades, zonaNovedades);
  entrada.focus();
  try {
    const [lista, novedades, actividades] = await Promise.all([
      materias ?? api.get("/materias"),
      api.get("/obras", { orden: "recientes", limite: NOVEDADES }),
      api.get("/actividades", { limite: ACTIVIDADES + 4 }),
    ]);
    const proximas = actividades.elementos.filter((a) => !a.terminada && a.estado !== "CANCELADA").slice(0, ACTIVIDADES);
    poner(zonaActividades, proximas.length ? [
      h("h2", null, "Próximas actividades"),
      h("div.resultados", null, proximas.map((a) => h("article.tarjeta.actividad", null,
        h("strong.titulo", null, a.titulo), ...datosActividad(a)))),
      h("p.suave", null, "Son gratis. Apúntate en el mostrador o en Mi biblioteca."),
    ] : null);
    materias = lista;
    poner(zonaMaterias, materias.slice(0, 16).map((m) => h("button", {
      type: "button", onclick: () => irABuscar({ texto: m.materia, campo: "materia" }),
    }, m.materia, " ", h("small", null, `(${m.obras})`))));
    poner(zonaNovedades, novedades.elementos.length
      ? [h("h2", null, "Novedades"), h("div.resultados", null, novedades.elementos.map(tarjetaObra))] : null);
  } catch {
    poner(zonaMaterias); // Sin temas ni novedades se puede seguir buscando.
  }
}

function leerFiltros(params) {
  return {
    texto: params.get("texto") || "",
    campo: CAMPOS[params.get("campo")] ? params.get("campo") : "",
    tipo: TIPOS.some(([t]) => t && t === params.get("tipo")) ? params.get("tipo") : "",
    disponibles: params.get("disponibles") === "1",
  };
}

async function resultados(params) {
  const filtros = leerFiltros(params);
  const { formulario } = buscador(filtros);
  const lista = h("div", null, h("div.vacio", null, "Buscando…"));
  poner(contenido, formulario, lista);
  const consulta = { limite: 30 };
  if (filtros.texto) consulta[filtros.campo || "q"] = filtros.texto;
  if (filtros.tipo) consulta.tipo = filtros.tipo;
  if (filtros.disponibles) consulta.disponibles = true;
  try {
    const pagina = await api.get("/obras", consulta);
    poner(lista, pagina.elementos.length
      ? h("div.pila", null,
        h("p.suave", null, pagina.total > pagina.elementos.length
          ? `Mostrando ${pagina.elementos.length} de ${pagina.total}. Escribe algo más concreto para afinar.`
          : `${pagina.total} resultado${pagina.total > 1 ? "s" : ""}`),
        h("div.resultados", null, pagina.elementos.map(tarjetaObra)))
      : h("div.mensaje.aviso.aviso-grande", null, filtros.texto ? `No hay resultados para «${filtros.texto}»` : "No hay resultados",
        filtros.tipo || filtros.disponibles ? " con esos filtros. Prueba a quitarlos" : ". Prueba con otra palabra",
        " o pregunta en el mostrador."));
  } catch (error) {
    poner(lista, avisoError(error));
  }
}

// ---------------------------------------------------------------- ficha

async function ficha(id) {
  poner(contenido, h("div.vacio", null, "Cargando…"));
  let obra;
  let copias;
  try {
    [obra, copias] = await Promise.all([api.get(`/obras/${id}`), api.get(`/obras/${id}/ejemplares`)]);
  } catch (error) {
    poner(contenido, avisoError(error));
    return;
  }
  const { disponibles, total } = obra.disponibilidad;
  const sitios = sitiosDe(copias);
  const enSala = copias.some((c) => c.situacion === "SOLO_SALA");
  const autor = obra.contribuciones[0]?.nombre;
  const tema = obra.materias[0];
  const masDelAutor = h("section.relacionadas");
  const masDelTema = h("section.relacionadas");
  poner(contenido,
    h("button.volver", { type: "button", onclick: () => history.back() }, "← Volver"),
    h("article.ficha-obra.tarjeta", null,
      h("div", null, h("h1", null, obra.titulo), obra.subtitulo ? h("p.suave", null, obra.subtitulo) : null,
        h("p.suave", null, [autoria(obra), obra.anio, TIPOS_OBRA[obra.tipo]].filter(Boolean).join(" · "))),
      h("p.disponibilidad", { clase: disponibles ? "texto-ok" : "texto-aviso" },
        total === 0 ? "Aún no hay copias de esta obra."
          : disponibles ? `${disponibles} de ${total} copia${total > 1 ? "s" : ""} disponible${disponibles > 1 ? "s" : ""} para llevar`
            : "Ahora mismo todas las copias están prestadas o apartadas"),
      sitios.length ? h("div.ubicacion", null,
        h("span", null, disponibles || enSala ? "Búscalo en:" : "Normalmente está en:"),
        sitios.map(sitio),
        h("span.suave", null, "En la estantería, busca el tejuelo del lomo: arriba la sección y abajo las letras.")) : null,
      copias.length ? h("div.copias", null, copias.map((c) => {
        const s = SITUACIONES[c.situacion] || { texto: c.situacion_texto, clase: "" };
        return chapa(`${s.texto} · ${c.codigo_barras}`, s.clase);
      })) : null,
      obra.materias.length ? h("p.suave", null, `Temas: ${obra.materias.join(", ")}`) : null,
      h("p", null, disponibles ? "Llévalo al mostrador con tu carnet para el préstamo."
        : "Para apuntarte a la lista de espera, pregunta en el mostrador o entra en tu cuenta.")),
    masDelAutor, masDelTema);
  // Se pide uno más del máximo porque la propia obra saldrá en la lista y se descarta.
  if (autor) filaDeObras(masDelAutor, `Más de ${autor}`, { autor, limite: RELACIONADAS + 1 }, obra.id);
  if (tema) filaDeObras(masDelTema, `Más sobre ${tema}`, { materia: tema, limite: RELACIONADAS + 1 }, obra.id);
}

// ---------------------------------------------------------------- letra grande

const botonLetra = document.getElementById("letra");

function letraGrande(activa) {
  document.documentElement.classList.toggle("letra-grande", activa);
  // El texto dice lo que hará al pulsarlo (sin aria-pressed: cambiar también la etiqueta lo haría confuso).
  botonLetra.querySelector(".icono").textContent = activa ? "A−" : "A+";
  botonLetra.lastChild.textContent = activa ? " Letra normal" : " Letra más grande";
}

// ---------------------------------------------------------------- inactividad

let temporizador;
let cuentaAtras;
let aviso = null;

function quitarAviso() {
  clearInterval(cuentaAtras);
  aviso?.remove();
  aviso = null;
}

function volverAlInicio() {
  quitarAviso();
  letraGrande(false);
  if (location.hash && location.hash !== "#/") location.hash = "#/";
  else inicio(); // Ya en el inicio: limpia lo escrito.
  reiniciarTemporizador();
}

function preguntarSiSigue() {
  let quedan = CUENTA_ATRAS_S;
  const segundos = h("strong", null, String(quedan));
  aviso = h("div.velo", null, h("div.aviso-inactividad.tarjeta", {
    role: "alertdialog", "aria-modal": "true", "aria-labelledby": "titulo-inactividad",
  },
  h("h2", { id: "titulo-inactividad" }, "¿Sigues ahí?"),
  h("p", null, "Volvemos al inicio en ", segundos, " segundos."),
  h("button.primario", { type: "button", onclick: reiniciarTemporizador }, "Sigo aquí")));
  document.body.append(aviso);
  aviso.querySelector("button").focus();
  cuentaAtras = setInterval(() => {
    quedan -= 1;
    segundos.textContent = String(quedan);
    if (quedan <= 0) volverAlInicio();
  }, 1000);
}

function reiniciarTemporizador() {
  quitarAviso();
  clearTimeout(temporizador);
  temporizador = setTimeout(preguntarSiSigue, AVISO_MS);
}

// ---------------------------------------------------------------- router y arranque

function enrutar() {
  const ruta = location.hash.replace(/^#/, "") || "/";
  const [camino, consulta = ""] = ruta.split("?");
  const obra = camino.match(/^\/obra\/(\d+)$/);
  window.scrollTo(0, 0);
  if (obra) ficha(obra[1]);
  else if (camino === "/buscar") resultados(new URLSearchParams(consulta));
  else inicio();
}

async function iniciar() {
  try {
    const biblioteca = await api.get("/biblioteca");
    document.getElementById("nombre-biblioteca").textContent = biblioteca.nombre;
    document.getElementById("municipio").textContent = biblioteca.municipio;
    document.title = `Catálogo · ${biblioteca.nombre}`;
  } catch {
    // La cabecera se queda con el texto por defecto.
  }
  botonLetra.addEventListener("click", () => letraGrande(!document.documentElement.classList.contains("letra-grande")));
  for (const evento of ["pointerdown", "keydown", "touchstart", "scroll"]) {
    // Mientras se pregunta "¿Sigues ahí?" solo el botón cuenta, para que un roce no lo cierre sin querer.
    window.addEventListener(evento, () => { if (!aviso) reiniciarTemporizador(); }, { passive: true });
  }
  window.addEventListener("hashchange", enrutar);
  reiniciarTemporizador();
  enrutar();
}

iniciar();
