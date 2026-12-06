/**
 * Mensajes: avisos al socio por email y en el móvil.
 *
 * - Cabecera: si están activos, canales del servidor y cifras (pendientes, fallidos, enviados).
 * - Registro: cada aviso con su estado; los fallidos se pueden reintentar.
 * - Textos: plantilla de cada tipo de aviso, con vista previa y "Restaurar".
 * - Ajustes: hora de los recordatorios, plazos, pie de los emails y correo de prueba.
 */

import { api } from "../../comun/api.js";
import { chapa, fecha, fechaHora, h, poner } from "../../comun/formato.js";
import { avisar, boton, cajaError, campo, casilla, dialogoFormulario, paginador, tabla } from "../../comun/ui.js";

export const ESTADOS_MENSAJE = {
  PENDIENTE: ["En cola", "info"], ENVIADA: ["Enviado", "ok"], FALLIDA: ["Fallido", "mal"], DESCARTADA: ["Descartado", "apagado"],
};
const CANALES = { EMAIL: "Email", PUSH: "Móvil" };

/** Chapa del estado de un aviso. */
export function chapaMensaje(estado) {
  const [texto, clase] = ESTADOS_MENSAJE[estado] || [estado, ""];
  return chapa(texto, clase);
}

let pestana = "registro";
let filtro = "";
let desde = 0;

export async function mostrar(contenedor, ctx) {
  const resumen = await api.get("/mensajes/resumen");
  const cuerpo = h("div.pila");
  const pestanas = h("div.fila.pestanas-personal", { role: "tablist" },
    [["registro", "Registro"], ["textos", "Textos"], ["ajustes", "Ajustes"]].map(([clave, texto]) =>
      h("button", {
        type: "button", role: "tab", "aria-selected": String(clave === pestana), clase: clave === pestana ? "activa" : "",
        onclick: () => { pestana = clave; mostrar(contenedor, ctx); },
      }, texto)));
  poner(contenedor, h("h1", null, "Mensajes"), cabecera(resumen, () => mostrar(contenedor, ctx)), pestanas, cuerpo);
  const pantallas = { registro, textos, ajustes };
  try {
    await pantallas[pestana](cuerpo, ctx, () => mostrar(contenedor, ctx));
  } catch (error) {
    poner(cuerpo, cajaError(error));
  }
}

function cabecera(resumen, recargar) {
  const canales = resumen.canales.map((c) => CANALES[c] || c).join(" y ");
  const estado = resumen.activo
    ? h("div.mensaje.ok", null, h("strong", null, "Los avisos están activos. "),
      canales ? `Se envían por ${canales.toLowerCase()}.` : "Pero el servidor no tiene ningún canal configurado: no sale nada.")
    : h("div.mensaje.aviso", null, h("strong", null, "Los avisos están en pausa. "),
      "No se apunta ni se envía nada. Al activarlos solo se avisa de lo que ocurra desde hoy.");
  const accion = resumen.activo
    ? boton("Pausar avisos", async () => { await api.patch("/mensajes/ajustes", { activo: false }); avisar("Avisos en pausa"); recargar(); })
    : boton("Activar avisos", async () => { await api.patch("/mensajes/ajustes", { activo: true }); avisar("Avisos activados"); recargar(); },
      "primario");
  return h("div.tarjeta.pila", null, h("div.fila.separada", null, estado, accion),
    h("div.cifras", null,
      cifra(resumen.pendientes, "en cola"), cifra(resumen.fallidas, "fallidos", resumen.fallidas ? "texto-mal" : ""),
      cifra(resumen.enviadas_semana, "enviados en 7 días"),
      h("div.cifra", null, h("strong", null, canales || "—"), h("span.suave", null, "canales del servidor"))));
}

function cifra(numero, texto, clase = "") {
  return h("div.cifra", null, h("strong", { clase }, String(numero)), h("span.suave", null, texto));
}

// ---------------------------------------------------------------- registro

async function registro(cuerpo, ctx, recargar) {
  const pagina = await api.get("/mensajes", { estado: filtro || undefined, desde, limite: 20 });
  const selector = h("select", { name: "estado", onchange: (e) => { filtro = e.target.value; desde = 0; recargar(); } },
    h("option", { value: "" }, "Todos"),
    Object.entries(ESTADOS_MENSAJE).map(([valor, [texto]]) => h("option", { value: valor, selected: valor === filtro }, texto)));
  poner(cuerpo,
    h("div.fila", null, h("label", null, "Estado", selector)),
    h("div.tarjeta", null, tablaMensajes(pagina.elementos, ctx, recargar, true)),
    paginador(pagina, (nuevo) => { desde = nuevo; recargar(); }));
}

/**
 * Tabla de avisos (pantalla Mensajes y ficha del socio).
 * @param {Array} mensajes Avisos de la API.
 * @param {object} ctx Contexto de la aplicación.
 * @param {() => void} recargar Qué hacer tras reintentar.
 * @param {boolean} conSocio Si se muestra la columna del socio.
 */
export function tablaMensajes(mensajes, ctx, recargar, conSocio) {
  const cabeceras = ["Apuntado", conSocio ? "Socio" : null, "Aviso", "Por", "Estado", ""].filter((c) => c !== null);
  return tabla(cabeceras, mensajes, (m) => [
    fechaHora(m.creada),
    conSocio ? h("button.enlace", { type: "button", onclick: () => ctx.ir(`/socios/${m.socio_id}`) }, m.socio_nombre) : null,
    h("div", null, m.tipo_etiqueta, m.titulo ? h("div.suave", null, m.titulo) : null),
    h("div", null, CANALES[m.canal] || m.canal, m.canal === "EMAIL" ? h("div.suave", null, m.destino) : null),
    h("div", null, chapaMensaje(m.estado),
      m.estado === "ENVIADA" && m.enviada ? h("div.suave", null, fechaHora(m.enviada)) : null,
      m.estado === "PENDIENTE" && m.intentos ? h("div.suave", null, `Reintento ${fechaHora(m.proximo_intento)}`) : null,
      m.ultimo_error ? h("div.suave", null, m.ultimo_error) : null),
    m.estado === "FALLIDA" && m.tipo !== "CODIGO_ACCESO"
      ? boton("Reintentar", async () => { await api.post(`/mensajes/${m.id}/reintentar`); avisar("Vuelve a la cola"); recargar(); })
      : "",
  ].filter((c) => c !== null));
}

// ---------------------------------------------------------------- textos

async function textos(cuerpo, ctx, recargar) {
  const plantillas = await api.get("/mensajes/plantillas");
  poner(cuerpo,
    h("p.suave", null, "Cada aviso tiene un asunto, el texto del email y un texto corto para el móvil. ",
      "Los huecos entre llaves, como {titulo}, se rellenan con los datos de cada socio."),
    h("div.tarjeta", null, tabla(["Aviso", "Asunto", "Estado", ""], plantillas, (p) => [
      h("div", null, p.etiqueta, p.desactivable ? h("div.suave", null, "El socio puede desactivarlo") : null),
      p.asunto,
      h("div.fila", null, p.activa ? chapa("Se envía", "ok") : chapa("Desactivado", "apagado"),
        p.personalizada ? chapa("Texto propio", "info") : null),
      h("button", { type: "button", onclick: () => editarPlantilla(p).then((r) => r && recargar()) }, "Editar…"),
    ])));
}

function editarPlantilla(p) {
  const previa = h("div.pila.vista-previa");
  const contenido = h("div.pila", null,
    h("p.suave", null, "Huecos disponibles: ", p.huecos.map((x) => `{${x}}`).join(" ")),
    campo("Asunto", "asunto", { value: p.asunto, required: true, maxlength: 150 }),
    campo("Texto del email", "cuerpo", { type: "textarea", value: p.cuerpo, rows: 10, required: true, maxlength: 4000 }),
    campo("Texto en el móvil", "texto_push", { value: p.texto_push, required: true, maxlength: 120 }),
    casilla("Se envía (si se desactiva, nadie lo recibe)", "activa", p.activa),
    h("div.fila", null,
      boton("Vista previa", async () => {
        const f = contenido.closest("form");
        try {
          const m = await api.post(`/mensajes/plantillas/${p.tipo}/vista-previa`,
            { asunto: f.asunto.value, cuerpo: f.cuerpo.value, texto_push: f.texto_push.value });
          poner(previa, h("strong", null, m.asunto), h("pre.texto-email", null, m.texto),
            h("div.suave", null, "Móvil: ", m.texto_push));
        } catch (error) {
          poner(previa, cajaError(error, "El texto no es válido"));
        }
      }),
      p.personalizada ? boton("Restaurar el original", async () => {
        await api.post(`/mensajes/plantillas/${p.tipo}/restaurar`);
        avisar("Texto original restaurado");
        contenido.closest("dialog").close();
      }) : null),
    previa);
  // Los textarea no llevan "value": se pone el texto como contenido.
  contenido.querySelector("textarea").value = p.cuerpo;
  return dialogoFormulario(p.etiqueta, contenido, async (datos) => {
    await api.patch(`/mensajes/plantillas/${p.tipo}`,
      { asunto: datos.asunto, cuerpo: datos.cuerpo, texto_push: datos.texto_push, activa: datos.activa });
    avisar("Texto guardado");
  }).then((r) => r ?? true);
}

// ---------------------------------------------------------------- ajustes

async function ajustes(cuerpo, ctx, recargar) {
  const a = await api.get("/mensajes/ajustes");
  const error = h("div");
  const formulario = h("form.tarjeta.pila", null,
    h("div.rejilla", null,
      campo("Hora de los recordatorios (Madrid)", "hora_envio", { type: "number", min: 0, max: 23, value: a.hora_envio, required: true }),
      campo("Avisar del vencimiento (días antes)", "dias_antes_vencimiento", { type: "number", min: 1, max: 30, value: a.dias_antes_vencimiento, required: true }),
      campo("Días entre avisos de retraso", "dias_entre_retrasos", { type: "number", min: 1, max: 30, value: a.dias_entre_retrasos, required: true }),
      campo("Avisos de retraso como mucho", "max_avisos_retraso", { type: "number", min: 0, max: 10, value: a.max_avisos_retraso, required: true }),
      campo("Guardar el registro (meses)", "meses_conservar", { type: "number", min: 1, max: 60, value: a.meses_conservar, required: true })),
    casilla("Recordar el día antes que acaba el plazo para recoger una copia apartada", "avisar_recoger", a.avisar_recoger),
    campo("Pie de los emails (dirección, horario…)", "pie", { type: "textarea", maxlength: 500 }),
    a.activo_desde ? h("p.suave", null, `Activos desde el ${fecha(a.activo_desde)}: no se avisa de lo anterior.`) : null,
    error,
    h("div.acciones", null, h("button.primario", { type: "submit" }, "Guardar"),
      h("button", { type: "button", onclick: () => correoPrueba(ctx) }, "Enviar un correo de prueba…")));
  formulario.pie.value = a.pie;
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    poner(error);
    const f = formulario;
    try {
      await api.patch("/mensajes/ajustes", {
        hora_envio: Number(f.hora_envio.value), dias_antes_vencimiento: Number(f.dias_antes_vencimiento.value),
        dias_entre_retrasos: Number(f.dias_entre_retrasos.value), max_avisos_retraso: Number(f.max_avisos_retraso.value),
        meses_conservar: Number(f.meses_conservar.value), avisar_recoger: f.avisar_recoger.checked, pie: f.pie.value,
      });
      avisar("Ajustes guardados");
      recargar();
    } catch (e) {
      poner(error, cajaError(e));
    }
  });
  poner(cuerpo, formulario);
}

function correoPrueba(ctx) {
  return dialogoFormulario("Correo de prueba",
    h("div.pila", null, h("p", null, "Comprueba que el servidor de correo está bien configurado."),
      campo("Enviar a", "para", { type: "email", required: true, value: ctx.cuenta?.email || "" })),
    async (datos) => { await api.post("/mensajes/prueba", { para: datos.para }); avisar(`Correo enviado a ${datos.para}`); },
    { textoBoton: "Enviar" });
}
