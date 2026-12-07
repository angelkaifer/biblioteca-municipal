/**
 * Service worker del quiosco: guarda la aplicación para abrirla sin conexión con el
 * servidor y seguir buscando en la copia local del catálogo (ver ../comun/sw-guardar.js).
 */

importScripts("../comun/sw-guardar.js");
guardarAplicacion("biblioteca-quiosco-v1");
