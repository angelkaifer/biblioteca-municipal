"""Escenario común de pruebas y opción --almacen.

El paquete se prueba instalado (``uv sync`` lo instala en modo editable desde ``src/``); las ayudas
de ``tests/`` (fabricas, apoyo...) se importan gracias a ``pythonpath`` en pyproject.toml.
"""

from types import SimpleNamespace

import pytest

import fabricas as f


def pytest_addoption(parser):
    """Opción --almacen: con qué almacén se crean las bibliotecas de las pruebas.

    Args:
        parser: Parser de opciones de pytest.
    """
    parser.addoption(
        "--almacen",
        choices=("memoria", "sqlite", "postgres"),
        default="memoria",
        help="Almacén de las pruebas de reglas: memoria (rápido), sqlite o postgres (base de "
        "datos real; postgres necesita BIBLIOTECA_PRUEBAS_POSTGRES). Las pruebas que "
        "siempre usan base de datos van contra SQLite salvo con postgres.",
    )


def pytest_configure(config):
    """Aplica la opción --almacen a las fábricas.

    Args:
        config: Configuración de pytest.
    """
    f.ALMACEN = config.getoption("--almacen")


@pytest.fixture(autouse=True)
def secciones_limpias():
    """Cada prueba empieza sin secciones "actuales" en las fábricas (ver fabricas.preparar_secciones)."""
    f.SECCIONES.clear()


@pytest.fixture(autouse=True)
def bases_limpias():
    """Al terminar cada prueba cierra sus motores y borra sus esquemas de Postgres (ver fabricas.limpiar)."""
    yield
    f.limpiar()


@pytest.fixture
def esc():
    """Escenario común de las pruebas.

    Returns:
        Biblioteca con El Quijote (2 copias), una revista y una película para mayores
        de 16 (1 copia cada una) y tres socios adultos sin deudas, con cada objeto
        accesible por nombre (esc.bib, esc.qj1, esc.ana...).
    """
    bib = f.biblioteca()
    quijote, muy, alien = f.libro(isbn=f.ISBN_QUIJOTE), f.revista(), f.audiovisual("Alien", 1979, edad_minima=16)
    bib.agregar_obras(quijote, muy, alien)
    qj1 = f.ejemplar(quijote, "QJ-0001", ubicacion="N CER qui")
    qj2 = f.ejemplar(quijote, "QJ-0002", ubicacion="N CER qui")
    muy1 = f.ejemplar(muy, "MI-0001")
    alien1 = f.ejemplar(alien, "AL-0001")
    bib.agregar_ejemplares(qj1, qj2, muy1, alien1)
    ana = f.socio("Ana", "García López")
    luis = f.socio("Luis", "Martín Ruiz")
    eva = f.socio("Eva", "Sánchez Gil")
    for s in (ana, luis, eva):
        bib.registrar_socio(s)
    return SimpleNamespace(
        bib=bib,
        quijote=quijote,
        muy=muy,
        alien=alien,
        qj1=qj1,
        qj2=qj2,
        muy1=muy1,
        alien1=alien1,
        ana=ana,
        luis=luis,
        eva=eva,
    )


def foto(bib):
    """Captura el estado observable completo, para comprobar que un error no cambia nada.

    Args:
        bib: Biblioteca a fotografiar.

    Returns:
        Tupla comparable con histórico, avisos, pagos, deudas, estados y colas.
    """
    return (
        bib.historico,
        str(bib),
        bib.avisos,
        bib.pagos,
        tuple((s.id, s.multas_pendientes) for s in bib.socios),
        tuple((e.codigo_barras, e.estado_fisico) for e in bib.ejemplares),
        tuple((o.id, bib.lista_espera(o)) for o in bib.obras),
    )


@pytest.fixture
def estado():
    """Da acceso a `foto` desde las pruebas.

    Returns:
        La función `foto`.
    """
    return foto
