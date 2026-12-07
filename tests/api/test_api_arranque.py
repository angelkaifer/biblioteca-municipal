"""Arranque: configuración por entorno y comando para crear el primer bibliotecario."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from biblioteca.api.__main__ import crear_personal, main, restablecer_contrasena
from biblioteca.api.ajustes import Ajustes
from biblioteca.dominio.utilidades import hoy
from biblioteca.infraestructura.sql import UnidadDeTrabajoSql, aplicar_migraciones, crear_motor


def test_sin_secreto_no_arranca(monkeypatch):
    monkeypatch.delenv("BIBLIOTECA_JWT_SECRETO", raising=False)
    with pytest.raises(ValidationError, match="jwt_secreto"):
        Ajustes(_env_file=None)


def test_secreto_corto_no_vale(monkeypatch):
    monkeypatch.setenv("BIBLIOTECA_JWT_SECRETO", "corto")
    with pytest.raises(ValidationError):
        Ajustes(_env_file=None)


def test_el_fichero_env_se_lee_como_utf8(monkeypatch, tmp_path):
    for variable in ("BIBLIOTECA_NOMBRE", "BIBLIOTECA_MUNICIPIO"):
        monkeypatch.delenv(variable, raising=False)
    env = tmp_path / ".env"
    env.write_bytes(
        "BIBLIOTECA_JWT_SECRETO={}\nBIBLIOTECA_NOMBRE=Biblioteca Pública José Saramago\n"
        "BIBLIOTECA_MUNICIPIO=Mairena del Aljarafe\n".format("s" * 40).encode("utf-8")
    )
    ajustes = Ajustes(_env_file=env)
    assert ajustes.nombre == "Biblioteca Pública José Saramago" and ajustes.municipio == "Mairena del Aljarafe"
    assert Ajustes.model_config["env_file_encoding"] == "utf-8"


def test_ajustes_desde_el_entorno(monkeypatch):
    monkeypatch.setenv("BIBLIOTECA_JWT_SECRETO", "s" * 40)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///otra.db")
    monkeypatch.setenv("BIBLIOTECA_MUNICIPIO", "Getafe")
    monkeypatch.setenv("BIBLIOTECA_ORIGENES_CORS", "https://quiosco.local, ,https://web.local")
    ajustes = Ajustes(_env_file=None)
    assert ajustes.database_url == "sqlite:///otra.db" and ajustes.municipio == "Getafe"
    assert ajustes.lista_origenes_cors == ["https://quiosco.local", "https://web.local"]
    assert "s" * 40 not in repr(ajustes)  # El secreto no sale en logs ni trazas.


@pytest.fixture
def base(tmp_path):
    """Base SQLite en un fichero con las migraciones aplicadas."""
    url = f"sqlite:///{tmp_path / 'biblioteca.db'}"
    aplicar_migraciones(url)
    return url


def test_crear_personal(base):
    respuestas = iter(["clave de marta 1", "clave de marta 1"])
    id_cuenta = crear_personal("marta@biblioteca.es", base, pedir=lambda _: next(respuestas))
    motor = crear_motor(base)
    uow = UnidadDeTrabajoSql(motor)
    try:
        cuenta = uow.cuentas.obtener(id_cuenta)
        assert (cuenta.email, cuenta.nombre, cuenta.rol.name) == ("marta@biblioteca.es", "marta", "ADMINISTRADOR")
    finally:
        uow.cerrar()
        motor.dispose()


def test_contrasenas_distintas(base):
    respuestas = iter(["clave de marta 1", "otra clave 1234"])
    with pytest.raises(SystemExit, match="no coinciden"):
        crear_personal("marta@biblioteca.es", base, pedir=lambda _: next(respuestas))


def test_contrasena_corta(base):
    with pytest.raises(SystemExit, match="entre 10 y 128"):
        crear_personal("marta@biblioteca.es", base, pedir=lambda _: "corta")


def test_restablecer_contrasena_desde_la_consola(base):
    respuestas = iter(["clave de marta 1", "clave de marta 1"])
    id_cuenta = crear_personal("marta@biblioteca.es", base, nombre="Marta Gil", pedir=lambda _: next(respuestas))

    provisional = restablecer_contrasena("Marta@Biblioteca.es", base)

    assert len(provisional) == 14 and provisional.count("-") == 2
    motor = crear_motor(base)
    uow = UnidadDeTrabajoSql(motor)
    try:
        cuenta = uow.cuentas.obtener(id_cuenta)
        assert cuenta.debe_cambiar_contrasena and cuenta.nombre == "Marta Gil"
    finally:
        uow.cerrar()
        motor.dispose()
    with pytest.raises(SystemExit, match="Ninguna cuenta del personal|ninguna cuenta del personal"):
        restablecer_contrasena("nadie@biblioteca.es", base)


def test_el_comando_exige_email():
    with pytest.raises(SystemExit):
        main(["crear-personal"])


def test_sembrar_demo_en_base_vacia_y_no_repetir(base, monkeypatch):
    from biblioteca.api.__main__ import sembrar_demo
    from biblioteca.aplicacion.servicio import Biblioteca

    monkeypatch.setenv("BIBLIOTECA_NOMBRE", "Biblioteca del barrio")
    resumen = sembrar_demo(base)
    # Préstamos abiertos: Quijote (Luis, con retraso), Cien años (Ana), El principito (Leo).
    # Alien vuelve con Eva en la cola, pero Eva debe dinero: se le aparta con aviso.
    assert (
        resumen.secciones,
        resumen.obras,
        resumen.ejemplares,
        resumen.socios,
        resumen.prestamos_abiertos,
        resumen.avisos,
        resumen.actividades,
        resumen.temporadas,
    ) == (8, 20, 30, 6, 3, 1, 5, 1)
    motor = crear_motor(base)
    uow = UnidadDeTrabajoSql(motor)
    try:
        bib = Biblioteca("Biblioteca del barrio", "Madrid", uow=uow)
        assert [p.retraso() > 0 for p in bib.prestados_por_vencimiento()] == [True, False, False]
        assert {s.nombre: s.multas_pendientes for s in bib.deudores()} == {
            "Eva": Decimal("7.50"),
            "Luis": Decimal("4.00"),
        }
        assert uow.cuentas.por_email("ana@ejemplo.es") is None  # Sin cuentas ni contraseñas fijas.
        assert bib.obtener_ejemplar("BH-0001").ubicacion == "5 HAW bre"
        assert bib.obtener_seccion("5").nombre == "Ciencias"
        # La tertulia de hace una semana: Ana vino (+20) y la valoró (+5).
        ana = bib.buscar_socio_por_documento("12345678Z")
        assert [m.motivo.name for m in bib.movimientos_de(ana) if m.motivo.name != "RUTA"][-2:] == [
            "ASISTENCIA",
            "VALORACION",
        ]
        # La ruta del trimestre de hoy, con su ruta infantil y la general.
        temporada = uow.temporadas.en_curso(hoy())
        assert [r.nombre for r in temporada.rutas] == ["Ruta infantil", "Ruta general"]
        assert temporada.inicio <= hoy() <= temporada.fin and temporada.inicio.day == 1
    finally:
        uow.cerrar()
        motor.dispose()
    with pytest.raises(SystemExit, match="ya tiene secciones, obras o socios"):
        sembrar_demo(base)
