/**
 * Mostrador: se escanea una copia y la pantalla ofrece la acción que toca según su
 * situación (prestar, devolver, renovar, entregar un apartado, marcar reparada).
 *
 * Sin conexión con el servidor, préstamos y devoluciones se apuntan en este equipo y
 * se envían al volver (ver ../sin-conexion.js); los rechazos quedan como conflictos.
 *
 * Atajos: F2 vuelve al campo del código; Esc lo limpia.
 */

import { api, sinServidor } from "../../comun/api.js";
import { ESTADOS_FISICOS, chapa, chapaSituacion, euros, fecha, hora, h, poner, vencimiento } from "../../comun/formato.js";
import { avisar, boton, cajaError, campo, dialogoFormulario, tabla } from "../../comun/ui.js";
import { TIPOS, cola, conexion, sincronizar } from "../sin-conexion.js";
import { buscarSocio, cobrar, resumenSocio } from "./comunes.js";

const SITUACIONES_COLA = {
  PENDIENTE: ["Por enviar", "aviso"], ENVIANDO: ["Enviando", "info"], CONFLICTO: ["Conflicto", "mal"],
};

/** Texto del resultado de una sincronización para el aviso flotante. */
export function resumenEnvio({ hechas, conflictos, pendientes }) {
  const partes = [`${hechas} enviada${hechas === 1 ? "" : "s"}`];
  if (conflictos) partes.push(`${conflictos} con conflicto`);
  if (pendientes) partes.push(`${pendientes} sin enviar`);
  return `Operaciones sin conexión: ${partes.join(", ")}.`;
}

/** Tarjeta con lo apuntado sin conexión: por enviar y conflictos que resolver. */
function tarjetaCola(ctx) {
  const operaciones = cola.operaciones();
  if (!operaciones.length) return null;
  const conflictos = cola.conflictos().length;
  const pendientes = operaciones.length - conflictos;
  const descartar = (op) => dialogoFormulario("Quitar de la cola",
    h("p", null, op.situacion === "CONFLICTO"
      ? "Quítala cuando la hayas resuelto a mano (por ejemplo, desde la ficha de la copia o del socio)."
      : "No se enviará. Quítala solo si se apuntó por error."),
    async () => cola.descartar(op.id), { textoBoton: "Quitar", peligro: true });
  return h("section.tarjeta.pila", { "aria-label": "Operaciones sin conexión" },
    h("div.fila.separada", null, h("h2", null, "Operaciones sin conexión"),
      pendientes && conexion.conectado ? boton("Enviar ahora", async () => avisar(resumenEnvio(await sincronizar()))) : null),
    h("p.suave", null, conflictos
      ? "El servidor no aceptó las marcadas como conflicto: revísalas, hazlas a mano si procede y quítalas de la cola."
      : "Se enviarán solas, con su día real, en cuanto vuelva la conexión."),
    tabla(["Operación", "Copia", "Socio", "Cuándo", "Apuntó", "Estado", ""], operaciones, (op) => {
      const [texto, clase] = SITUACIONES_COLA[op.situacion] || [op.situacion, ""];
      return [
        TIPOS[op.tipo] + (op.estado ? ` (${ESTADOS_FISICOS[op.estado].toLowerCase()})` : ""),
        h("button.enlace.mono", { type: "button", onclick: () => ctx.ir(`/mostrador/${encodeURIComponent(op.codigo)}`) }, op.codigo),
        op.socio || "—",
        `${fecha(op.fecha)} ${hora(op.instante)}`,
        op.quien,
        h("div.pila", null, chapa(texto, clase), op.mensaje ? h("span.texto-mal", null, op.mensaje) : null),
        h("div.fila", null,
          op.situacion === "CONFLICTO" ? h("button", { type: "button", onclick: () => cola.reintentar(op.id) }, "Reintentar") : null,
          h("button", { type: "button", onclick: descartar.bind(null, op) }, "Quitar…")),
      ];
    }));
}

/** Carga la ficha de una copia con la obra (para el plazo y la multa diaria). */
async function cargarCopia(codigo) {
  const copia = await api.get(`/ejemplares/${encodeURIComponent(codigo)}`);
  const obra = await api.get(`/obras/${copia.obra_id}`);
  return { copia, obra };
}

/** Cargo aproximado si se devuelve hoy: días de retraso × multa diaria, con tope en el valor de la copia. */
function cargoPrevisto(copia, obra) {
  const dias = copia.prestamo?.dias_retraso || 0;
  if (dias <= 0) return null;
  const multa = Math.min(dias * Number(obra.multa_diaria), Number(copia.valor_reposicion));
  return { dias, multa, porDia: Number(obra.multa_diaria) };
}

export async function mostrar(contenedor, ctx, { codigo: codigoInicial }) {
  const control = new AbortController();
  window.addEventListener("hashchange", () => control.abort(), { once: true });

  const escaner = h("input.escaner", {
    name: "codigo", placeholder: "Escanea o escribe un código…", autocomplete: "off",
    "aria-label": "Código de barras de la copia", maxlength: 30,
  });
  const ficha = h("div.pila");
  const resultado = h("div", { "aria-live": "polite" });

  const formulario = h("form", { onsubmit: (e) => { e.preventDefault(); abrir(escaner.value); } }, escaner);
  const enLinea = h("div.pila", null, formulario, resultado, ficha);
  const zonaCola = h("div");
  const zonaModo = h("div");
  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Mostrador"),
      h("span.atajos.suave", null, h("kbd", null, "F2"), " ir al código · ", h("kbd", null, "Esc"), " limpiar")),
    zonaModo, zonaCola);

  let conectado = null;
  /** Pone el modo normal o el de sin conexión (solo si cambió: no borra lo que se está escribiendo). */
  function pintarModo() {
    poner(zonaCola, tarjetaCola(ctx));
    if (conectado === conexion.conectado) return;
    conectado = conexion.conectado;
    poner(zonaModo, conectado ? enLinea : panelSinConexion(ctx, escaner.value));
    if (conectado) {
      poner(resultado);
      poner(ficha);
      setTimeout(() => escaner.focus(), 0);
    }
  }
  window.addEventListener("cola-mostrador", pintarModo, { signal: control.signal });
  pintarModo();

  document.addEventListener("keydown", (evento) => {
    if (document.querySelector("dialog[open]")) return;
    if (evento.key === "F2") {
      evento.preventDefault();
      escaner.focus();
      escaner.select();
    } else if (evento.key === "Escape") {
      escaner.value = "";
      poner(ficha);
      poner(resultado);
      escaner.focus();
    }
  }, { signal: control.signal });

  /** Muestra el resultado de una operación y vuelve a cargar la copia. */
  async function hecho(mensaje, extra = null) {
    poner(resultado, h("div.mensaje.ok", { role: "status" }, h("strong", null, mensaje.titulo), mensaje.texto || null, extra));
    await abrir(escaner.value, false);
  }

  function fallo(error, extra = null) {
    if (sinServidor(error)) {
      conexion.perdida(); // Pasa al modo sin conexión con el código ya escrito.
      return;
    }
    poner(resultado, h("div.mensaje.mal", { role: "alert" }, h("strong", null, "No se puede hacer"), error.message, extra));
  }

  async function abrir(texto, limpiarResultado = true) {
    const codigo = texto.trim().toUpperCase();
    escaner.value = codigo;
    if (limpiarResultado) poner(resultado);
    if (!codigo) return;
    poner(ficha, h("div.vacio", null, "Buscando…"));
    try {
      const { copia, obra } = await cargarCopia(codigo);
      poner(ficha, fichaCopia(copia, obra));
    } catch (error) {
      if (sinServidor(error)) {
        conexion.perdida();
        return;
      }
      poner(ficha, error.estado === 404
        ? h("div.mensaje.aviso", null, h("strong", null, `No hay ninguna copia con el código ${codigo}`),
          "Comprueba el código o búscala en el catálogo.")
        : cajaError(error));
    }
    escaner.select();
  }

  function fichaCopia(copia, obra) {
    const cabecera = h("div.tarjeta.ficha-copia", null,
      h("div.fila", null, h("span.titulo", null, copia.titulo), chapaSituacion(copia.situacion)),
      h("dl.datos", null,
        h("dt", null, "Código"), h("dd.mono", null, copia.codigo_barras),
        h("dt", null, "Ubicación"), h("dd", null, h("span.mono", null, copia.ubicacion), ` · ${copia.seccion.nombre}`),
        h("dt", null, "Estado"), h("dd", null, ESTADOS_FISICOS[copia.estado_fisico] || copia.estado_fisico),
        h("dt", null, "Valor"), h("dd", null, euros(copia.valor_reposicion)),
        h("dt", null, "Préstamo"), h("dd", null, `${obra.plazo_prestamo_dias} días · multa ${euros(obra.multa_diaria)}/día`)),
      h("div", null, h("button.enlace", { type: "button", onclick: () => ctx.ir(`/catalogo/obra/${obra.id}`) }, "Ver la obra en el catálogo")));
    const accion = {
      DISPONIBLE: () => panelPrestar(copia, obra),
      PRESTADO: () => panelPrestado(copia, obra),
      APARTADO: () => panelApartado(copia),
      EN_REPARACION: () => panelReparacion(copia),
      SOLO_SALA: () => h("div.mensaje.aviso", null, "Esta copia es solo para consulta en sala: no se presta."),
      BAJA: () => h("div.mensaje.aviso", null, "Esta copia está dada de baja."),
    }[copia.situacion];
    return h("div.pila", null, cabecera, accion ? accion() : null);
  }

  function panelPrestar(copia, obra) {
    const entrada = h("input", { name: "socio", placeholder: "Carnet (000001) o DNI/NIE…", autocomplete: "off", maxlength: 20 });
    const zonaSocio = h("div.pila");
    const formSocio = h("form.fila", { onsubmit: (e) => { e.preventDefault(); elegirSocio(); } },
      h("label.crece", null, "Socio", entrada), h("button", { type: "submit" }, "Buscar"));

    async function elegirSocio() {
      poner(zonaSocio, h("div.vacio", null, "Buscando socio…"));
      try {
        const socio = await buscarSocio(entrada.value);
        if (!socio) {
          poner(zonaSocio, h("div.mensaje.aviso", null, "No hay ningún socio con ese carnet o documento."));
          return;
        }
        const [condiciones, nivel] = await Promise.all([
          api.get(`/socios/${socio.id}/condiciones`), api.get(`/socios/${socio.id}/fidelidad`)]);
        const prestar = boton("Prestar", async () => {
          try {
            const prestamo = await api.post("/prestamos", { socio_id: socio.id, codigo_barras: copia.codigo_barras });
            const dias = vencimiento(prestamo.fecha_limite, ctx.biblioteca.hoy);
            await hecho({ titulo: `Prestado a ${socio.nombre} ${socio.apellidos}`,
              texto: `Devolver antes del ${fecha(prestamo.fecha_limite)} (${dias.texto}).` });
          } catch (error) {
            const deuda = Number(socio.multas_pendientes) > 0;
            fallo(error, deuda ? h("div.acciones", null, boton("Cobrar", async () => {
              if (await cobrar(socio)) await elegirSocio();
            })) : null);
          }
        }, "primario");
        poner(zonaSocio, resumenSocio(socio, condiciones, nivel, ctx.ir), h("div.acciones", null, prestar));
        prestar.focus();
      } catch (error) {
        poner(zonaSocio, cajaError(error));
      }
    }
    setTimeout(() => entrada.focus(), 0);
    return h("div.tarjeta.pila", null, h("h2", null, "Prestar"), formSocio, zonaSocio);
  }

  function panelPrestado(copia, obra) {
    const p = copia.prestamo;
    const plazo = vencimiento(p.fecha_limite, ctx.biblioteca.hoy);
    const cargo = cargoPrevisto(copia, obra);

    async function devolver(estado) {
      const prestamo = await api.post(`/prestamos/${encodeURIComponent(copia.codigo_barras)}/devolver`, estado ? { estado } : {});
      const conCargo = prestamo.cargo && Number(prestamo.cargo) > 0;
      const socio = conCargo ? await api.get(`/socios/${p.socio_id}`) : null;
      await hecho({ titulo: "Devuelto", texto: conCargo ? `Cargo para ${p.socio_nombre}: ${euros(prestamo.cargo)}.` : "Sin cargo." },
        socio ? h("div.acciones", null, boton("Cobrar ahora", async () => { await cobrar(socio); })) : null);
    }

    const devolverConEstado = () => dialogoFormulario("Devolver con otro estado",
      h("div.pila", null,
        h("p", null, "Si la copia vuelve dañada se cobra su valor de reposición (", euros(copia.valor_reposicion), ") en lugar de la multa."),
        campo("Estado al devolver", "estado", { opciones: [["DESGASTADO", "Desgastado"], ["DANADO", "Dañado"]], value: "DESGASTADO" })),
      async (datos) => { await devolver(datos.estado); }, { textoBoton: "Devolver" }).catch(fallo);

    return h("div.tarjeta.pila", null,
      h("h2", null, "Prestado"),
      h("dl.datos", null,
        h("dt", null, "A"), h("dd", null, h("button.enlace", { type: "button", onclick: () => ctx.ir(`/socios/${p.socio_id}`) }, p.socio_nombre)),
        h("dt", null, "Desde"), h("dd", null, fecha(p.fecha_salida)),
        h("dt", null, "Vence"), h("dd", null, `${fecha(p.fecha_limite)} `, chapa(plazo.texto, plazo.clase)),
        h("dt", null, "Renovaciones"), h("dd", null, p.renovaciones ? String(p.renovaciones) : "Ninguna")),
      cargo ? h("div.mensaje.aviso", null,
        `Cargo si se devuelve hoy: ${euros(cargo.multa)} (${cargo.dias} días × ${euros(cargo.porDia)}, con tope en el valor de la copia).`) : null,
      h("div.acciones", null,
        boton("Devolver", () => devolver(null).catch(fallo), "primario"),
        h("button", { type: "button", onclick: devolverConEstado }, "Devolver dañado o desgastado…"),
        boton("Renovar", async () => {
          try {
            const renovado = await api.post(`/prestamos/${encodeURIComponent(copia.codigo_barras)}/renovar`);
            await hecho({ titulo: "Renovado", texto: `Nueva fecha límite: ${fecha(renovado.fecha_limite)}.` });
          } catch (error) {
            fallo(error);
          }
        })));
  }

  function panelApartado(copia) {
    const a = copia.aviso;
    const plazo = vencimiento(a.fecha_limite, ctx.biblioteca.hoy);
    return h("div.tarjeta.pila", null,
      h("h2", null, "Apartado"),
      h("dl.datos", null,
        h("dt", null, "Para"), h("dd", null, h("button.enlace", { type: "button", onclick: () => ctx.ir(`/socios/${a.socio_id}`) }, a.socio_nombre)),
        h("dt", null, "Le tocó el"), h("dd", null, fecha(a.fecha)),
        h("dt", null, "Estado"), h("dd", null, a.estado === "ACEPTADO" ? `Aceptada el ${fecha(a.aceptado_el)}` : "Por decidir"),
        h("dt", null, a.estado === "ACEPTADO" ? "Recoger hasta" : "Aceptar hasta"),
        h("dd", null, `${fecha(a.fecha_limite)} `, chapa(plazo.texto, plazo.clase)),
        h("dt", null, "Para llevársela"), h("dd", null, a.impedimento ?? "Puede llevársela")),
      h("div.acciones", null,
        boton(`Entregar a ${a.socio_nombre}`, async () => {
          try {
            const prestamo = await api.post("/prestamos", { socio_id: a.socio_id, codigo_barras: copia.codigo_barras });
            await hecho({ titulo: `Entregado a ${a.socio_nombre}`, texto: `Devolver antes del ${fecha(prestamo.fecha_limite)}.` });
          } catch (error) {
            fallo(error);
          }
        }, "primario"),
        a.estado === "POR_DECIDIR" ? boton("La quiere (aceptar)", async () => {
          try {
            const aceptado = await api.post(`/avisos/${encodeURIComponent(copia.codigo_barras)}/aceptar`);
            await hecho({ titulo: "Aceptada", texto: `Se la guardamos hasta el ${fecha(aceptado.fecha_limite)}.` });
          } catch (error) {
            fallo(error);
          }
        }) : null,
        h("button", {
          type: "button",
          onclick: () => dialogoFormulario("Renunciar al apartado",
            h("p", null, `${a.socio_nombre} no se lleva la copia: pasa al siguiente de la lista de espera o queda libre.`),
            async () => {
              await api.post(`/avisos/${encodeURIComponent(copia.codigo_barras)}/renunciar`);
              await hecho({ titulo: "Renuncia registrada" });
            }, { textoBoton: "Renunciar", peligro: true }),
        }, "Renunciar…")));
  }

  function panelReparacion(copia) {
    return h("div.tarjeta.pila", null,
      h("h2", null, "En reparación"),
      h("p", null, "La copia está dañada. Cuando vuelva del taller, indica su estado y quedará disponible."),
      h("div.acciones", null, h("button.primario", {
        type: "button",
        onclick: () => dialogoFormulario("Marcar reparada",
          campo("Estado tras la reparación", "estado_fisico", { opciones: [["BUENO", "Bueno"], ["DESGASTADO", "Desgastado"], ["NUEVO", "Nuevo"]], value: "BUENO" }),
          async (datos) => {
            await api.patch(`/ejemplares/${encodeURIComponent(copia.codigo_barras)}`, { estado_fisico: datos.estado_fisico });
            await hecho({ titulo: "Copia reparada" });
          }),
      }, "Marcar reparada…")));
  }

  if (codigoInicial && conexion.conectado) await abrir(decodeURIComponent(codigoInicial));
  if (conexion.conectado) setTimeout(() => escaner.focus(), 0);
}

/**
 * Mostrador sin servidor: préstamos y devoluciones se apuntan en la cola de este equipo.
 * No se pueden comprobar las reglas (multas, límites, reservas): lo hará el servidor al enviarlas.
 */
function panelSinConexion(ctx, codigoInicial) {
  const resultado = h("div", { "aria-live": "polite" });
  const formulario = h("form.pila", { onsubmit: apuntar },
    campo("Código de la copia", "codigo", { value: codigoInicial, autocomplete: "off", maxlength: 30, class: "escaner" }),
    campo("Carnet o DNI/NIE del socio (para prestar)", "socio", { autocomplete: "off", maxlength: 20 }),
    campo("Estado al devolver", "estado", {
      opciones: [["", "Como salió"], ["DESGASTADO", "Desgastado"], ["DANADO", "Dañado"]], value: "" }),
    h("div.acciones", null,
      h("button.primario", { type: "submit", value: "PRESTAMO" }, "Prestar sin conexión"),
      h("button", { type: "submit", value: "DEVOLUCION" }, "Devolver sin conexión")),
    resultado);

  function apuntar(evento) {
    evento.preventDefault();
    const f = formulario.elements;
    // Con Intro: si hay socio es un préstamo; si no, hay que elegir.
    const tipo = evento.submitter?.value || (f.socio.value.trim() ? "PRESTAMO" : null);
    try {
      if (!tipo) throw new Error("Pulsa «Devolver sin conexión», o escribe el socio para prestar.");
      const op = cola.anotar({ tipo, codigo: f.codigo.value, socio: f.socio.value, estado: f.estado.value },
        ctx.cuenta.nombre || ctx.cuenta.email);
      poner(resultado, h("div.mensaje.ok", { role: "status" },
        h("strong", null, `Apuntado: ${TIPOS[op.tipo].toLowerCase()} de ${op.codigo}${op.socio ? ` al socio ${op.socio}` : ""}`),
        "Se enviará cuando vuelva la conexión."));
      formulario.reset();
      f.codigo.value = "";
    } catch (error) {
      poner(resultado, cajaError(error, "No se ha apuntado"));
    }
    f.codigo.focus();
  }

  setTimeout(() => formulario.elements.codigo.focus(), 0);
  return h("div.pila", null,
    h("div.mensaje.mal", { role: "alert" }, h("strong", null, "Sin conexión con el servidor"),
      "Sigue prestando y devolviendo: se apunta en este equipo y se envía sola, con su día real, en cuanto vuelva. ",
      "Hasta entonces no se comprueban multas, límites ni reservas."),
    h("div.tarjeta.pila", null, formulario,
      h("div", null, boton("Comprobar la conexión", async () => {
        if (!(await conexion.comprobar())) avisar("Sigue sin conexión con el servidor", "mal");
      }))));
}
