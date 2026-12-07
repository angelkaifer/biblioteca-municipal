/**
 * Mostrador: se escanea una copia y la pantalla ofrece la acción que toca según su
 * situación (prestar, devolver, renovar, entregar un apartado, marcar reparada).
 *
 * Atajos: F2 vuelve al campo del código; Esc lo limpia.
 */

import { api } from "../../comun/api.js";
import { ESTADOS_FISICOS, chapa, chapaSituacion, euros, fecha, h, poner, vencimiento } from "../../comun/formato.js";
import { avisar, boton, cajaError, campo, dialogoFormulario } from "../../comun/ui.js";
import { buscarSocio, cobrar, resumenSocio } from "./comunes.js";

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
  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Mostrador"),
      h("span.atajos.suave", null, h("kbd", null, "F2"), " ir al código · ", h("kbd", null, "Esc"), " limpiar")),
    formulario, resultado, ficha);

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

  if (codigoInicial) await abrir(decodeURIComponent(codigoInicial));
  setTimeout(() => escaner.focus(), 0);
}
