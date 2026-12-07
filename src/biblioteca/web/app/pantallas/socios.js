/**
 * Socios: lista y búsqueda por documento, alta (con tutor si es menor de 14), ficha con préstamos,
 * avisos y recibos, y gestión (editar, código de acceso al portal, suspender, cobrar, baja,
 * descargar sus datos y anonimizar).
 */

import { api } from "../../comun/api.js";
import { TIPOS_SOCIO, chapa, euros, fecha, fechaHora, h, poner, vencimiento } from "../../comun/formato.js";
import {
  avisar, boton, cajaError, campo, casilla, confirmarEscribiendo, dialogoFormulario, leerFormulario, paginador, tabla,
} from "../../comun/ui.js";
import { descargarDatos, imprimirInformacion } from "../../comun/privacidad.js";
import { buscarSocio, chapaSocio, cobrar } from "./comunes.js";
import { tablaMensajes } from "./mensajes.js";
import { tarjetaActividadesSocio } from "./actividades.js";

let desdeLista = 0;

// ---------------------------------------------------------------- lista

export async function mostrar(contenedor, ctx) {
  const lista = h("div");
  const buscador = h("input", { name: "buscar", placeholder: "Carnet o DNI/NIE…", autocomplete: "off" });
  const resultado = h("div");

  async function cargar() {
    try {
      const pagina = await api.get("/socios", { desde: desdeLista, limite: 20 });
      poner(lista,
        tabla(["Carnet", "Nombre", "Tipo", "Estado", "Deuda"], pagina.elementos, (s) => [
          h("span.mono", null, s.numero_carnet), `${s.apellidos}, ${s.nombre}`, TIPOS_SOCIO[s.tipo] || s.tipo,
          chapaSocio(s.estado), Number(s.multas_pendientes) > 0 ? h("span.texto-mal", null, euros(s.multas_pendientes)) : "—",
        ], (s) => ctx.ir(`/socios/${s.id}`)),
        paginador(pagina, (desde) => { desdeLista = desde; cargar(); }));
    } catch (error) {
      poner(lista, cajaError(error));
    }
  }

  const formulario = h("form.fila", {
    onsubmit: async (e) => {
      e.preventDefault();
      poner(resultado);
      try {
        const socio = await buscarSocio(buscador.value);
        if (socio) ctx.ir(`/socios/${socio.id}`);
        else poner(resultado, h("div.mensaje.aviso", null, "No hay ningún socio con ese carnet o documento."));
      } catch (error) {
        poner(resultado, cajaError(error));
      }
    },
  }, h("label.crece", null, "Ir a un socio", buscador), h("button.primario", { type: "submit" }, "Buscar"));

  poner(contenedor,
    h("div.fila.separada", null, h("h1", null, "Socios"),
      h("button", { type: "button", onclick: () => ctx.ir("/socios/nuevo") }, "+ Inscribir socio")),
    h("div.tarjeta.pila", null, formulario, resultado), lista);
  await cargar();
  setTimeout(() => buscador.focus(), 0);
}

// ---------------------------------------------------------------- ficha

export async function mostrarSocio(contenedor, ctx, { id }) {
  const [socio, prestamos, avisos, pagos, mensajes, condiciones, nivel, actividades] = await Promise.all([
    api.get(`/socios/${id}`), api.get(`/socios/${id}/prestamos`), api.get(`/socios/${id}/avisos`), api.get(`/socios/${id}/pagos`),
    api.get(`/socios/${id}/mensajes`, { limite: 5 }), api.get(`/socios/${id}/condiciones`), api.get(`/socios/${id}/fidelidad`),
    api.get(`/socios/${id}/actividades`),
  ]);
  const recargar = () => mostrarSocio(contenedor, ctx, { id });
  const deuda = Number(socio.multas_pendientes);
  const abiertos = prestamos.filter((p) => !p.fecha_devolucion);
  const cerrados = prestamos.filter((p) => p.fecha_devolucion).reverse();
  const c = socio.contacto;
  const direccion = c?.direccion ? `${c.direccion.via} ${c.direccion.numero}, ${c.direccion.cp} ${c.direccion.municipio} (${c.direccion.provincia})` : "—";
  const activo = socio.estado !== "BAJA";
  const t = socio.tutor;

  const datosPersonales = socio.anonimizado_el ? null : h("div.acciones", null,
    boton("Descargar sus datos", () => descargarDatos(socio.id, socio.numero_carnet)),
    deuda > 0 || abiertos.length ? null : h("button.peligro", {
      type: "button",
      onclick: () => confirmarEscribiendo("Anonimizar al socio",
        "Se borran su nombre, documento, contacto, tutor, cuenta, avisos, puntos y comentarios. Sus préstamos y pagos "
        + "se quedan sin nombre para las estadísticas. " + (activo ? "Antes se le da de baja. " : "") + "No se puede deshacer.",
        socio.numero_carnet, () => api.post(`/socios/${socio.id}/anonimizar`, { numero_carnet: socio.numero_carnet }))
        .then((r) => { if (r) { avisar("Socio anonimizado"); recargar(); } }),
    }, "Anonimizar…"));

  const acciones = activo ? h("div.acciones", null,
    h("button", { type: "button", onclick: () => editar(socio).then((r) => r && recargar()) }, "Editar"),
    h("button", { type: "button", onclick: () => darCodigoAcceso(socio).then((r) => r && recargar()) }, "Código de acceso…"),
    socio.estado === "SUSPENDIDO"
      ? h("button", {
        type: "button",
        onclick: () => dialogoFormulario("Quitar la suspensión", h("p", null, `${socio.nombre} podrá volver a llevarse préstamos.`),
          () => api.borrar(`/socios/${socio.id}/suspension`), { textoBoton: "Reactivar" }).then((r) => r && recargar()),
      }, "Reactivar")
      : h("button", { type: "button", onclick: () => suspender(socio, ctx).then((r) => r && recargar()) }, "Suspender…"),
    deuda > 0 ? h("button.primario", { type: "button", onclick: () => cobrar(socio).then((r) => r && recargar()) }, `Cobrar ${euros(deuda)}`) : null,
    h("button.peligro", {
      type: "button",
      onclick: () => confirmarEscribiendo("Dar de baja al socio",
        "Sale de las listas de espera, sus copias apartadas pasan al siguiente y su cuenta deja de funcionar. No se puede deshacer. "
        + "Antes debe haber devuelto sus préstamos.",
        socio.numero_carnet, () => api.post(`/socios/${socio.id}/baja`)).then((r) => { if (r) { avisar("Socio dado de baja"); recargar(); } }),
    }, "Dar de baja")) : null;

  poner(contenedor,
    h("div", null, h("button.enlace", { type: "button", onclick: () => ctx.ir("/socios") }, "← Socios")),
    h("div.tarjeta.pila", null,
      h("div.fila", null, h("h1", null, `${socio.nombre} ${socio.apellidos}`), chapaSocio(socio.estado),
        chapa(TIPOS_SOCIO[socio.tipo] || socio.tipo, "info")),
      socio.anonimizado_el ? h("div.mensaje.info", null, h("strong", null, `Anonimizado el ${fecha(socio.anonimizado_el)}. `),
        "Ya no se guardan sus datos personales; sus préstamos y pagos cuentan en las estadísticas sin nombre.") : null,
      socio.necesita_tutor ? h("div.mensaje.aviso", null, h("strong", null, "Falta su tutor. "),
        "Tiene menos de 14 años: completa los datos de su madre, padre o tutor legal en Editar.") : null,
      h("dl.datos", null,
        h("dt", null, "Carnet"), h("dd.mono", null, socio.numero_carnet),
        h("dt", null, "Documento"), h("dd", null, socio.documento || "—"),
        h("dt", null, "Nacimiento"), h("dd", null, socio.fecha_nacimiento ? fecha(socio.fecha_nacimiento) : "—"),
        t ? [h("dt", null, "Tutor"), h("dd", null, `${t.nombre} (${t.relacion}, ${t.documento})`,
          t.email ? h("span.suave", null, ` · avisos a ${t.email}${t.telefono ? ", " + t.telefono : ""}`) : null)] : null,
        h("dt", null, "Préstamos"), h("dd", null, `${abiertos.length} de ${condiciones.limite_prestamos}`),
        h("dt", null, "Nivel"), h("dd", null, `${nivel.nivel.nombre} · ${nivel.total} puntos (${nivel.puntos_antiguedad} por `
          + `${nivel.anios} año(s) de antigüedad + ${nivel.puntos_uso} por uso)`,
          nivel.nivel.beneficios.length ? h("span.suave", null, ` · ${nivel.nivel.beneficios.join(", ")}`
            + (condiciones.nivel ? "" : " (en pausa mientras tenga multas, suspensión o el carnet caducado)")) : null),
        h("dt", null, "Deuda"), h("dd", { clase: deuda > 0 ? "texto-mal" : "texto-ok" }, deuda > 0 ? euros(deuda) : "Sin deuda"),
        socio.suspendido_hasta ? [h("dt", null, "Suspendido hasta"), h("dd", null, fecha(socio.suspendido_hasta))] : null,
        h("dt", null, "Alta"), h("dd", null, fecha(socio.fecha_alta)),
        h("dt", null, "Carnet caduca"), h("dd", null, fecha(socio.caducidad_carnet)),
        h("dt", null, "Email"), h("dd", null, c?.email || "—"),
        h("dt", null, "Teléfono"), h("dd", null, c?.telefono || "—"),
        h("dt", null, "Recordatorios"), h("dd", null, socio.recordatorios ? "Sí" : "No (solo avisos obligatorios)"),
        h("dt", null, "Dirección"), h("dd", null, direccion)),
      acciones, datosPersonales),
    h("div.tarjeta.pila", null, h("h2", null, "Préstamos en curso"),
      tabla(["Copia", "Obra", "Salida", "Vence", ""], abiertos, (p) => {
        const v = vencimiento(p.fecha_limite, ctx.biblioteca.hoy);
        return [h("span.mono", null, p.codigo_barras), p.titulo, fecha(p.fecha_salida),
          h("div.fila", null, fecha(p.fecha_limite), chapa(v.texto, v.clase)),
          h("button.enlace", { type: "button", onclick: () => ctx.ir(`/mostrador/${encodeURIComponent(p.codigo_barras)}`) }, "Mostrador")];
      })),
    h("div.tarjeta.pila", null, h("h2", null, "Copias apartadas para recoger"),
      tabla(["Copia", "Obra", "Recoger antes de", ""], avisos, (a) => [
        h("span.mono", null, a.codigo_barras), a.titulo, fecha(a.fecha_limite),
        h("button.enlace", { type: "button", onclick: () => ctx.ir(`/mostrador/${encodeURIComponent(a.codigo_barras)}`) }, "Entregar"),
      ])),
    h("div.tarjeta.pila", null, h("h2", null, "Historial de préstamos"),
      tabla(["Copia", "Obra", "Salida", "Devuelto", "Cargo"], cerrados, (p) => [
        h("span.mono", null, p.codigo_barras), p.titulo, fecha(p.fecha_salida), fecha(p.fecha_devolucion),
        p.cargo && Number(p.cargo) > 0 ? h("span.texto-mal", null, euros(p.cargo)) : "—",
      ])),
    tarjetaActividadesSocio(actividades, ctx),
    h("div.tarjeta.pila", null, h("h2", null, "Recibos"),
      tabla(["Fecha", "Concepto", "Importe"], [...pagos].reverse(), (p) => [fecha(p.fecha), p.concepto, euros(p.importe)])),
    h("div.tarjeta.pila", null,
      h("h2", null, "Últimos mensajes", mensajes.total > 5 ? h("span.suave", null, ` (5 de ${mensajes.total})`) : null),
      tablaMensajes(mensajes.elementos, ctx, recargar, false)));
}

/** Email al que van sus avisos: el del tutor si es menor de 14 y lo tiene. */
function emailAvisos(socio) {
  return socio.tipo === "INFANTIL" && socio.tutor?.email ? socio.tutor.email : socio.contacto.email;
}

/**
 * Crea un código de un solo uso para que el socio entre en el portal (o recupere su contraseña)
 * y lo enseña UNA vez: la biblioteca no lo guarda en claro.
 */
function darCodigoAcceso(socio) {
  return dialogoFormulario("Código de acceso al portal",
    h("div.pila", null,
      h("p", null, `${socio.nombre} podrá crear su cuenta, o poner contraseña nueva si la olvidó, en ${location.origin}/mi/.`),
      h("p.suave", null, "Sirve una sola vez durante 72 horas. Si ya tenía uno sin usar, deja de valer."),
      casilla(`Enviarlo también por email a ${emailAvisos(socio)}`, "enviar_email", false)),
    (datos) => api.post(`/socios/${socio.id}/codigo-acceso`, { enviar_email: datos.enviar_email }), { textoBoton: "Crear código" })
    .then((r) => r && mostrarCodigo(r, socio));
}

function mostrarCodigo({ codigo, caduca, numero_carnet, email_enviado, error_email }, socio) {
  const email = email_enviado
    ? h("div.mensaje.ok", null, `Enviado también a ${emailAvisos(socio)}.`)
    : error_email ? h("div.mensaje.aviso", null, h("strong", null, "No se ha podido enviar el email. "), error_email,
      " El código vale igual: entrégaselo en mano.") : null;
  return dialogoFormulario("Entrégale estos datos",
    h("div.pila", null,
      h("dl.datos", null,
        h("dt", null, "Carnet"), h("dd.mono", null, numero_carnet),
        h("dt", null, "Código"), h("dd.mono.codigo-acceso", null, codigo),
        h("dt", null, "Válido hasta"), h("dd", null, fechaHora(caduca))),
      email,
      h("p.suave", null, "No se volverá a mostrar. Apúntalo o imprímelo para el socio.")),
    () => true, { textoBoton: "Hecho" });
}

function suspender(socio, ctx) {
  return dialogoFormulario(`Suspender a ${socio.nombre}`,
    h("div.pila", null, h("p", null, "Mientras esté suspendido no podrá llevarse préstamos."),
      campo("Hasta (incluido)", "hasta", { type: "date", required: true, min: ctx.biblioteca.hoy })),
    (datos) => api.post(`/socios/${socio.id}/suspension`, { hasta: datos.hasta }), { textoBoton: "Suspender", peligro: true });
}

function editar(socio) {
  const c = socio.contacto;
  const tutor = camposTutor(socio.tutor, socio.tipo === "INFANTIL");
  const contenido = h("div.pila", null,
    h("div.rejilla", null,
      campo("Nombre", "nombre", { value: socio.nombre, required: true }),
      campo("Apellidos", "apellidos", { value: socio.apellidos, required: true }),
      campo("Fecha de nacimiento", "fecha_nacimiento", { type: "date", value: socio.fecha_nacimiento, required: true }),
      campo("Carnet caduca", "caducidad_carnet", { type: "date", value: socio.caducidad_carnet, required: true }),
      campo("Email", "email", { type: "email", value: c.email, required: true }),
      campo("Teléfono", "telefono", { value: c.telefono || "" })),
    camposDireccion(c.direccion), tutor.bloque);
  vigilarEdad(contenido, tutor);
  return dialogoFormulario("Editar socio", contenido, async (datos) => {
    const r = await api.patch(`/socios/${socio.id}`, {
      nombre: datos.nombre, apellidos: datos.apellidos, fecha_nacimiento: datos.fecha_nacimiento,
      caducidad_carnet: datos.caducidad_carnet, contacto: contacto(datos), tutor: tutorDe(datos),
    });
    avisar("Socio actualizado");
    return r;
  });
}

// ---------------------------------------------------------------- tutor (art. 7 LOPDGDD)

/** Años cumplidos el día `hoy` (ISO) por quien nació el día `nacimiento` (ISO). */
function edad(nacimiento, hoy) {
  const [an, mn, dn] = nacimiento.split("-").map(Number);
  const [ah, mh, dh] = hoy.split("-").map(Number);
  return ah - an - (mh < mn || (mh === mn && dh < dn) ? 1 : 0);
}

/**
 * Datos de la madre, padre o tutor legal. Obligatorios si el socio tiene menos de 14 años.
 * @returns {{bloque: HTMLElement, obligar: (si: boolean) => void}}
 */
function camposTutor(t = null, obligatorio = false) {
  const nota = h("p.suave", null, "Con menos de 14 años la inscripción la consiente su madre, padre o tutor legal. "
    + "Si das su email, los avisos del menor le llegarán a él.");
  const obligatorios = [
    campo("Nombre y apellidos", "tutor_nombre", { value: t?.nombre || "", maxlength: 200 }),
    campo("DNI o NIE", "tutor_documento", { value: t?.documento || "", maxlength: 12, autocomplete: "off" }),
    campo("Relación", "tutor_relacion", { value: t?.relacion || "", maxlength: 40, placeholder: "Madre, padre, tutor legal…" }),
  ];
  const bloque = h("fieldset", null, h("legend", null, "Madre, padre o tutor legal"), nota,
    h("div.rejilla", null, obligatorios,
      campo("Email (recibe los avisos)", "tutor_email", { type: "email", value: t?.email || "" }),
      campo("Teléfono", "tutor_telefono", { value: t?.telefono || "" })));
  const obligar = (si) => {
    for (const etiqueta of obligatorios) etiqueta.querySelector("input").required = si;
    bloque.querySelector("legend").textContent = `Madre, padre o tutor legal${si ? " (obligatorio: menor de 14)" : " (opcional)"}`;
  };
  obligar(obligatorio);
  return { bloque, obligar };
}

/** Pide el tutor en cuanto la fecha de nacimiento dice que tiene menos de 14 años. */
function vigilarEdad(formulario, tutor, hoy = new Date().toISOString().slice(0, 10)) {
  const nacimiento = formulario.querySelector('[name="fecha_nacimiento"]');
  const revisar = () => tutor.obligar(Boolean(nacimiento.value) && edad(nacimiento.value, hoy) < 14);
  nacimiento.addEventListener("change", revisar);
  nacimiento.addEventListener("input", revisar);
}

/** Tutor para la API, o null si no se rellenó su nombre. */
function tutorDe(datos) {
  if (!datos.tutor_nombre) return null;
  return {
    nombre: datos.tutor_nombre, documento: (datos.tutor_documento || "").toUpperCase(), relacion: datos.tutor_relacion || "",
    email: datos.tutor_email || null, telefono: datos.tutor_telefono || null,
  };
}

// ---------------------------------------------------------------- alta

function camposDireccion(d = null) {
  return h("fieldset", null, h("legend", null, "Dirección (opcional)"), h("div.rejilla", null,
    campo("Vía", "via", { value: d?.via || "" }), campo("Número", "numero", { value: d?.numero || "" }),
    campo("Código postal", "cp", { value: d?.cp || "", maxlength: 5 }),
    campo("Municipio", "municipio", { value: d?.municipio || "" }), campo("Provincia", "provincia", { value: d?.provincia || "" })));
}

/** Contacto para la API; la dirección solo si se rellenó algún campo (si falta alguno, la API lo dirá). */
function contacto(datos) {
  const partes = ["via", "numero", "cp", "municipio", "provincia"];
  const direccion = partes.some((p) => datos[p]) ? Object.fromEntries(partes.map((p) => [p, datos[p] || ""])) : null;
  return { email: datos.email, telefono: datos.telefono || null, direccion };
}

export async function mostrarNuevo(contenedor, ctx) {
  const error = h("div");
  const tutor = camposTutor();
  const formulario = h("form.tarjeta.pila", null,
    h("div.rejilla", null,
      campo("Nombre", "nombre", { required: true, maxlength: 60 }),
      campo("Apellidos", "apellidos", { required: true, maxlength: 100 }),
      campo("DNI o NIE", "documento", { required: true, maxlength: 12, autocomplete: "off" }),
      campo("Fecha de nacimiento", "fecha_nacimiento", { type: "date", required: true, max: ctx.biblioteca.hoy }),
      campo("Email", "email", { type: "email", required: true }),
      campo("Teléfono", "telefono", {})),
    camposDireccion(),
    tutor.bloque,
    h("p.suave", null, "Entrega al socio la información sobre protección de datos: ",
      boton("Imprimir hoja informativa", imprimirInformacion, "enlace")),
    error,
    h("div.acciones", null, h("button.primario", { type: "submit" }, "Inscribir"),
      h("button", { type: "button", onclick: () => ctx.ir("/socios") }, "Cancelar")));
  vigilarEdad(formulario, tutor, ctx.biblioteca.hoy);
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    poner(error);
    const datos = leerFormulario(formulario);
    try {
      const socio = await api.post("/socios", {
        nombre: datos.nombre, apellidos: datos.apellidos, documento: datos.documento.toUpperCase(),
        fecha_nacimiento: datos.fecha_nacimiento, contacto: contacto(datos), tutor: tutorDe(datos),
      });
      avisar(`Inscrito con el carnet ${socio.numero_carnet}. Dale un código de acceso si quiere usar el portal.`);
      ctx.ir(`/socios/${socio.id}`);
    } catch (e) {
      poner(error, cajaError(e));
    }
  });
  poner(contenedor, h("h1", null, "Inscribir socio"), formulario);
}
