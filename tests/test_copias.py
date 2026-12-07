"""Copias de seguridad: rotación del script docker/copias/copias.sh.

La copia y la restauración de verdad se prueban en el CI con Docker (trabajo «Imagen y Compose»).
Aquí se ejecuta solo la rotación, que no necesita Postgres, sobre ficheros vacíos.
"""

import os
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "docker" / "copias" / "copias.sh"


def _date_gnu() -> bool:
    """Indica si hay bash y un date de GNU (Linux, el contenedor de Postgres, el CI)."""
    if shutil.which("bash") is None or shutil.which("date") is None:
        return False
    salida = subprocess.run(["date", "-d", "20261207", "+%G-%V"], capture_output=True, text=True)
    return salida.returncode == 0 and salida.stdout.strip() == "2026-50"


pytestmark = pytest.mark.skipif(not _date_gnu(), reason="necesita bash y date de GNU")


def _crear(carpeta: Path, nombres: list[str]) -> None:
    for nombre in nombres:
        (carpeta / nombre).write_bytes(b"")
        (carpeta / f"{nombre}.sha256").write_text("x\n")


def _rotar(carpeta: Path, **cupos: str) -> subprocess.CompletedProcess[str]:
    entorno = {**os.environ, **{f"BIBLIOTECA_COPIAS_{k.upper()}": v for k, v in cupos.items()}}
    return subprocess.run(
        ["bash", str(SCRIPT), "rotar", str(carpeta)], capture_output=True, text=True, env=entorno
    )


def _quedan(carpeta: Path) -> list[str]:
    return sorted(p.name for p in carpeta.glob("biblioteca-*.dump"))


def test_rotacion_7_diarias_4_semanales_6_mensuales_calculada_a_mano(tmp_path):
    # Una copia diaria a las 03:00 del 1 de junio al 7 de diciembre de 2026 y otra manual el 7 a las 10:00.
    dia, nombres = date(2026, 6, 1), []
    while dia <= date(2026, 12, 7):
        nombres.append(f"biblioteca-{dia:%Y%m%d}-030000.dump")
        dia += timedelta(days=1)
    nombres.append("biblioteca-20261207-100000.dump")
    _crear(tmp_path, nombres)

    resultado = _rotar(tmp_path, diarias="7", semanales="4", mensuales="6")

    assert resultado.returncode == 0, resultado.stderr
    # Diarias: la más nueva de los días 7 (la de las 10:00) al 1 de diciembre.
    # Semanales (ISO): semana 50 = el 7 (ya está), 49 = el 6 (ya está), 48 = domingo 29/11, 47 = 22/11.
    # Mensuales: diciembre = el 7 (ya está), y el último día de noviembre, octubre, septiembre, agosto y julio.
    # Junio sobra (séptimo mes) y la de las 03:00 del 7 sobra (el día 7 ya lo ocupa la de las 10:00).
    assert _quedan(tmp_path) == [
        "biblioteca-20260731-030000.dump",
        "biblioteca-20260831-030000.dump",
        "biblioteca-20260930-030000.dump",
        "biblioteca-20261031-030000.dump",
        "biblioteca-20261122-030000.dump",
        "biblioteca-20261129-030000.dump",
        "biblioteca-20261130-030000.dump",
        "biblioteca-20261201-030000.dump",
        "biblioteca-20261202-030000.dump",
        "biblioteca-20261203-030000.dump",
        "biblioteca-20261204-030000.dump",
        "biblioteca-20261205-030000.dump",
        "biblioteca-20261206-030000.dump",
        "biblioteca-20261207-100000.dump",
    ]
    # Cada copia borrada se lleva su suma; las que quedan la conservan.
    assert sorted(p.name[: -len(".sha256")] for p in tmp_path.glob("*.sha256")) == _quedan(tmp_path)
    assert "rotación: 177 copia(s) borrada(s)" in resultado.stderr


def test_rotacion_con_huecos_cuenta_dias_con_copia_no_dias_de_calendario(tmp_path):
    # El equipo estuvo apagado: hay copias del 1, 2 y 20 de diciembre. Con 2 diarias y nada más,
    # quedan las del 20 y el 2 (los dos últimos días que tienen copia), no solo la del 20.
    _crear(tmp_path, [f"biblioteca-202612{d:02d}-030000.dump" for d in (1, 2, 20)])

    resultado = _rotar(tmp_path, diarias="2", semanales="0", mensuales="0")

    assert resultado.returncode == 0, resultado.stderr
    assert _quedan(tmp_path) == ["biblioteca-20261202-030000.dump", "biblioteca-20261220-030000.dump"]


def test_rotacion_ignora_ficheros_ajenos_y_copias_a_medias(tmp_path):
    _crear(tmp_path, ["biblioteca-20261201-030000.dump", "biblioteca-20261202-030000.dump"])
    (tmp_path / "biblioteca-20261130-030000.dump.parcial").write_bytes(b"")
    (tmp_path / "notas.txt").write_text("no tocar")

    resultado = _rotar(tmp_path, diarias="1", semanales="0", mensuales="0")

    assert resultado.returncode == 0, resultado.stderr
    assert _quedan(tmp_path) == ["biblioteca-20261202-030000.dump"]
    assert (tmp_path / "notas.txt").exists()
    assert (tmp_path / "biblioteca-20261130-030000.dump.parcial").exists()


@pytest.mark.parametrize(
    ("cupos", "mensaje"),
    [
        ({"diarias": "0"}, "BIBLIOTECA_COPIAS_DIARIAS debe ser al menos 1"),
        ({"semanales": "-1"}, "BIBLIOTECA_COPIAS_SEMANALES debe ser un número entero"),
        ({"mensuales": "seis"}, "BIBLIOTECA_COPIAS_MENSUALES debe ser un número entero"),
    ],
)
def test_rotacion_rechaza_cupos_no_validos_sin_borrar_nada(tmp_path, cupos, mensaje):
    _crear(tmp_path, ["biblioteca-20261201-030000.dump", "biblioteca-20261202-030000.dump"])

    resultado = _rotar(tmp_path, **cupos)

    assert resultado.returncode != 0
    assert mensaje in resultado.stderr
    assert len(_quedan(tmp_path)) == 2
