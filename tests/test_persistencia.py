# =============================================================================
# tests/test_persistencia.py — Tests del Motor de Persistencia Atómica
# =============================================================================
import os
import json
import shutil
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from herramientas.persistencia import (
    guardar_json_atomico,
    cargar_json_seguro,
    asegurar_backup_archivo,
)


@pytest.fixture
def temp_dir(tmp_path):
    """Provee un directorio temporal limpio para cada test."""
    return tmp_path


def test_guardar_json_atomico_crea_archivo_valido(temp_dir):
    archivo = temp_dir / "test_datos.json"
    datos = {"usuario": "Alen", "edad": 25, "hobbies": ["música", "código"]}

    guardar_json_atomico(archivo, datos, crear_backup=False)

    assert archivo.exists()
    with open(archivo, "r", encoding="utf-8") as f:
        cargado = json.load(f)
    assert cargado == datos


def test_guardar_json_atomico_genera_backup(temp_dir):
    archivo = temp_dir / "test_datos.json"
    datos_v1 = {"version": 1}
    datos_v2 = {"version": 2}

    guardar_json_atomico(archivo, datos_v1, crear_backup=True)
    assert archivo.exists()

    # Segunda escritura debe generar backup de v1
    guardar_json_atomico(archivo, datos_v2, crear_backup=True)

    bak_file = temp_dir / "test_datos.json.bak"
    assert bak_file.exists()

    with open(bak_file, "r", encoding="utf-8") as fb:
        assert json.load(fb) == datos_v1

    with open(archivo, "r", encoding="utf-8") as f:
        assert json.load(f) == datos_v2


def test_cargar_json_seguro_retorna_default_si_no_existe(temp_dir):
    archivo = temp_dir / "no_existe.json"
    resultado = cargar_json_seguro(archivo, default={"vacio": True})
    assert resultado == {"vacio": True}


def test_cargar_json_seguro_autorecupera_de_backup_si_corrupto(temp_dir):
    archivo = temp_dir / "memoria.json"
    bak_file = temp_dir / "memoria.json.bak"

    datos_buenos = {"clave": "recuerdo_sagrado", "valor": "Alen y Gaby"}

    # Crear backup válido
    with open(bak_file, "w", encoding="utf-8") as fb:
        json.dump(datos_buenos, fb)

    # Simular corrupción en archivo principal (ej. apagón a mitad de escritura)
    with open(archivo, "w", encoding="utf-8") as f:
        f.write('{"clave": "incompleto...')  # JSON incompleto/truncado

    resultado = cargar_json_seguro(archivo, default={}, restaurar_desde_backup=True)

    # Debe haber recuperado los datos del backup
    assert resultado == datos_buenos

    # Debe existir el archivo corrupto archivado con fecha
    corruptos = list(temp_dir.glob("memoria.json.corrupto-*"))
    assert len(corruptos) == 1

    # El archivo principal debe haber sido restaurado con datos válidos
    with open(archivo, "r", encoding="utf-8") as f:
        assert json.load(f) == datos_buenos


def test_cargar_json_seguro_sin_backup_preserva_corrupto(temp_dir):
    archivo = temp_dir / "sin_backup.json"

    # Archivo corrupto sin backup previo
    with open(archivo, "w", encoding="utf-8") as f:
        f.write('esto no es un json valido {{{')

    resultado = cargar_json_seguro(archivo, default={"fallback": True}, restaurar_desde_backup=True)

    # Retorna default
    assert resultado == {"fallback": True}

    # Preserva copia forense
    corruptos = list(temp_dir.glob("sin_backup.json.corrupto-*"))
    assert len(corruptos) == 1


def test_asegurar_backup_archivo(temp_dir):
    archivo_db = temp_dir / "base.db"
    archivo_db.write_bytes(b"SQLite format 3\x00datos_de_prueba")

    ok = asegurar_backup_archivo(archivo_db)
    assert ok is True

    bak = temp_dir / "base.db.bak"
    assert bak.exists()
    assert bak.read_bytes() == b"SQLite format 3\x00datos_de_prueba"
