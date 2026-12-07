# Política de seguridad

## Versiones con soporte

Solo la última versión publicada recibe correcciones de seguridad.

## Informar de una vulnerabilidad

No abras una incidencia pública. Usa el aviso privado de GitHub: pestaña **Security** →
**Report a vulnerability** de este repositorio. Incluye:

- qué componente está afectado (API, interfaz web, proceso de avisos, imagen Docker...);
- cómo reproducirlo, con la versión o el commit;
- el impacto que crees que tiene.

Recibirás respuesta en un plazo de 7 días. Una vez corregido, el aviso se publica con la versión que
lo resuelve y, si quieres, con tu nombre.

## Alcance

El programa trata datos personales de los socios de una biblioteca. Interesan especialmente los fallos
de autenticación o de permisos (un socio que ve datos de otro, personal sin rol de administrador que
gestiona cuentas), la exposición de datos personales y cualquier forma de saltarse el registro de
auditoría.
