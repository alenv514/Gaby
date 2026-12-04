# =============================================================================
# tests/test_scaffolding.py — Pruebas Unitarias de Scaffolding de Proyectos
# =============================================================================
import py_compile
import subprocess
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from herramientas.arquitectura import (
    consultar_plantillas_arquitectura,
    materializar_proyecto_scaffolding,
    TOOLS_MAP,
    DEFINICION_HERRAMIENTAS,
)
import herramientas


def test_consultar_plantillas_arquitectura():
    """Verifica que el catálogo de plantillas describa los 4 patrones principales."""
    catalogo = consultar_plantillas_arquitectura()
    assert "[CATÁLOGO DE PLANTILLAS ARQUITECTÓNICAS DISPONIBLES]" in catalogo
    assert "monolito_modular" in catalogo
    assert "clean_architecture" in catalogo
    assert "mvc" in catalogo
    assert "event_driven" in catalogo


def test_materializar_monolito_modular(tmp_path):
    """Verifica la creación física de un Monolito Modular con código ejecutable."""
    res = materializar_proyecto_scaffolding(
        nombre_proyecto="tienda_modular",
        patron="monolito_modular",
        ruta_destino=str(tmp_path),
        componentes="usuarios, productos, ventas",
        inicializar_git=False,
    )
    assert "[OK] Proyecto 'tienda_modular' materializado" in res
    assert "monolito_modular" in res

    dir_proy = tmp_path / "tienda_modular"
    assert dir_proy.is_dir()
    assert (dir_proy / "main.py").exists()
    assert (dir_proy / "core" / "config.py").exists()
    assert (dir_proy / "core" / "database.py").exists()
    assert (dir_proy / "modulos" / "usuarios" / "services.py").exists()
    assert (dir_proy / "modulos" / "productos" / "models.py").exists()
    assert (dir_proy / "modulos" / "ventas" / "routes.py").exists()
    assert (dir_proy / "README.md").exists()
    assert (dir_proy / ".gitignore").exists()
    assert (dir_proy / ".env.example").exists()
    assert (dir_proy / "requirements.txt").exists()
    assert (dir_proy / "tests" / "test_smoke.py").exists()

    # Validar que todos los archivos .py compilan sin errores de sintaxis
    archivos_py = list(dir_proy.rglob("*.py"))
    assert len(archivos_py) >= 10
    for arch in archivos_py:
        py_compile.compile(str(arch), doraise=True)


def test_materializar_clean_architecture(tmp_path):
    """Verifica la creación física de Clean Architecture (Hexagonal/DDD)."""
    res = materializar_proyecto_scaffolding(
        nombre_proyecto="banco_clean",
        patron="clean_architecture",
        ruta_destino=str(tmp_path),
        componentes="cuentas",
        inicializar_git=False,
    )
    assert "[OK] Proyecto 'banco_clean' materializado" in res
    assert "clean_architecture" in res

    dir_proy = tmp_path / "banco_clean"
    assert (dir_proy / "domain" / "models.py").exists()
    assert (dir_proy / "domain" / "ports.py").exists()
    assert (dir_proy / "application" / "use_cases.py").exists()
    assert (dir_proy / "infrastructure" / "repositories.py").exists()
    assert (dir_proy / "presentation" / "api.py").exists()
    assert (dir_proy / "main.py").exists()

    for arch in dir_proy.rglob("*.py"):
        py_compile.compile(str(arch), doraise=True)


def test_materializar_mvc(tmp_path):
    """Verifica la creación física de un proyecto con patrón MVC."""
    res = materializar_proyecto_scaffolding(
        nombre_proyecto="agenda_mvc",
        patron="mvc",
        ruta_destino=str(tmp_path),
        componentes="contactos",
        inicializar_git=False,
    )
    assert "[OK] Proyecto 'agenda_mvc' materializado" in res

    dir_proy = tmp_path / "agenda_mvc"
    assert (dir_proy / "models" / "entities.py").exists()
    assert (dir_proy / "views" / "console_view.py").exists()
    assert (dir_proy / "controllers" / "app_controller.py").exists()
    assert (dir_proy / "config" / "settings.py").exists()
    assert (dir_proy / "main.py").exists()

    for arch in dir_proy.rglob("*.py"):
        py_compile.compile(str(arch), doraise=True)


def test_materializar_event_driven(tmp_path):
    """Verifica la creación física de un proyecto Orientado a Eventos."""
    res = materializar_proyecto_scaffolding(
        nombre_proyecto="iot_events",
        patron="event_driven",
        ruta_destino=str(tmp_path),
        inicializar_git=False,
    )
    assert "[OK] Proyecto 'iot_events' materializado" in res

    dir_proy = tmp_path / "iot_events"
    assert (dir_proy / "core" / "event_bus.py").exists()
    assert (dir_proy / "events" / "definitions.py").exists()
    assert (dir_proy / "producers" / "sample_producer.py").exists()
    assert (dir_proy / "consumers" / "sample_consumer.py").exists()
    assert (dir_proy / "main.py").exists()

    for arch in dir_proy.rglob("*.py"):
        py_compile.compile(str(arch), doraise=True)


def test_seguridad_evita_sobreescribir_carpeta_con_archivos(tmp_path):
    """Verifica que si la carpeta destino ya contiene archivos, aborta para proteger los datos."""
    dir_existente = tmp_path / "proyecto_valioso"
    dir_existente.mkdir()
    archivo_importante = dir_existente / "mi_codigo_previo.py"
    archivo_importante.write_text("# Datos importantes de Alen", encoding="utf-8")

    res = materializar_proyecto_scaffolding(
        nombre_proyecto="proyecto_valioso",
        ruta_destino=str(tmp_path),
    )
    assert "[ALERTA]" in res
    assert "ya existe y contiene archivos" in res
    # El archivo original debe permanecer intacto
    assert archivo_importante.read_text(encoding="utf-8") == "# Datos importantes de Alen"


def test_nombre_proyecto_vacio_falla():
    """Verifica rechazo inmediato si el nombre del proyecto es vacío."""
    res = materializar_proyecto_scaffolding(nombre_proyecto="   ")
    assert "[ERROR]" in res
    assert "Debes especificar un nombre de proyecto" in res


def test_git_init_real_o_mock(tmp_path):
    """Verifica la invocación segura de git init."""
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        res = materializar_proyecto_scaffolding(
            nombre_proyecto="con_git",
            ruta_destino=str(tmp_path),
            inicializar_git=True,
        )
        assert mock_run.called
        assert "Git: Repositorio inicializado" in res


def test_registro_en_herramientas_map():
    """Verifica que las nuevas herramientas estén registradas en herramientas/__init__.py."""
    assert "consultar_plantillas_arquitectura" in herramientas.HERRAMIENTAS_MAP
    assert "materializar_proyecto_scaffolding" in herramientas.HERRAMIENTAS_MAP
    
    nombres_schemas = [s["function"]["name"] for s in herramientas.DEFINICION_HERRAMIENTAS]
    assert "consultar_plantillas_arquitectura" in nombres_schemas
    assert "materializar_proyecto_scaffolding" in nombres_schemas
