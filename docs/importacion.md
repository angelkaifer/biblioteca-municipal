# Importar el catálogo


Dos maneras de no teclear fichas:

- **Rellenar desde ISBN** (pantalla Catalogar): busca el libro en la Biblioteca Nacional (SRU) y en Open Library,
  rellena el formulario y el personal lo revisa antes de pulsar «Catalogar». No guarda nada por sí solo.
  Fuentes y orden en `BIBLIOTECA_FUENTES_ISBN` (vacío = ninguna); `BIBLIOTECA_CONTACTO_FUENTES` pone el email
  o la web de la biblioteca en el User-Agent. API: `GET /api/v1/catalogo/isbn/{isbn}` (solo personal;
  404 si nadie lo tiene, 503 `FUENTE_NO_DISPONIBLE` si no responde ninguna).
- **Importar un fichero MARC 21** (MARCXML o ISO 2709 en UTF-8, también `.gz`) desde la consola. Por defecto
  **simula**: valida todo, cuenta lo que pasaría y no guarda nada.

```bash
# 1. Simular (no cambia la base). El perfil dice dónde vienen las copias; sin perfil, solo fichas.
python -m biblioteca.api importar BN_MON_07_22_MARCXML.xml --perfil docs/importacion/perfil-bne.json --prefijo bne: --rechazos rechazos.csv
# 2. Revisa el informe y rechazos.csv. Haz una COPIA DE SEGURIDAD de la base y entonces:
python -m biblioteca.api importar BN_MON_07_22_MARCXML.xml --perfil docs/importacion/perfil-bne.json --aplicar
# Con Docker (el contenedor no ve tus carpetas: monta la del fichero en solo lectura):
docker compose run --rm -v "$PWD/datos:/datos:ro" api python -m biblioteca.api importar /datos/catalogo.xml
```

> **Cuidado**: `--aplicar` da de alta obras y copias de verdad. No borra ni cambia nada de lo que ya hay, pero
> deshacer una importación grande es trabajo: copia antes la base (`cp biblioteca.db biblioteca.db.bak`, o el
> `pg_dump` de [despliegue.md](despliegue.md)) y simula siempre primero.

- **Reglas**: solo libros (revistas y vídeo se rechazan con su motivo). Un registro sin ISBN, año, páginas o con
  un idioma que el catálogo no tiene **se rechaza** (no se inventan datos); el informe los cuenta por motivo.
  Los ISBN-10 se convierten a 13. Un ISBN que ya está no se repite: solo se añaden sus copias nuevas. Volver a
  importar el mismo fichero no duplica nada. Se guarda por lotes (`--lote 200`): si falla a mitad, lo anterior queda.
- **Perfil** (JSON, ver [importacion/](importacion/)): campo MARC de las copias (p. ej. `949`) y sus subcampos (código,
  signatura, ubicación, biblioteca), qué bibliotecas de origen interesan y a qué **sección nuestra** va cada
  ubicación de origen. Las secciones tienen que existir antes. Sin signatura válida se propone la habitual
  (`CER qui`).
- **Catálogos abiertos para probar**:
  - *Bibliografía Española. Monografías* (BNE, CC BY 4.0: cita la fuente y la fecha, no alteres el contenido):
    `https://www.bne.es/media/datosgob/bibliografia/monografias/BN_MON_07_22_MARCXML.xml` (también `.mrc`).
    Solo fichas: úsalo con `perfil-bne.json`.
  - *Bibliotecas Públicas de Madrid. Catálogo de libros* (datos.madrid.es, mensual, MARC XML con ejemplares):
    `catalogoAAAAMMDD.gz`. Revisa sus condiciones de uso y mira en el fichero en qué campo vienen las copias antes
    de adaptar `perfil-red-con-copias.json`.
