"""Errores de negocio con significado propio.

Todos heredan de ValueError: quien ya captura ValueError sigue funcionando, y quien
necesita distinguir (la API, para elegir el código HTTP) mira el tipo, nunca el texto.

- NoEncontrado: se pide algo que no existe (una obra con un id que no hay).
- ReglaIncumplida: los datos son válidos, pero una regla impide la operación ahora
  (la copia ya está prestada, el socio tiene multas...).
- Duplicado: se da de alta algo que ya existe (mismo ISBN, mismo documento).

Un ValueError a secas sigue significando "dato no válido" (ISBN mal escrito, texto vacío).
"""

from __future__ import annotations


class NoEncontrado(ValueError):
    """No existe lo que se pide."""


class ReglaIncumplida(ValueError):
    """Una regla de negocio impide la operación."""


class Duplicado(ValueError):
    """Ya existe un elemento con esa identidad."""
