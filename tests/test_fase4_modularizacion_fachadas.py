# =============================================================================
# tests/test_fase4_modularizacion_fachadas.py — Integridad de Modularización Fase 4
# =============================================================================
from pathlib import Path
from unittest.mock import patch

import herramientas.arquitectura as mod_arq
import herramientas.sistema as mod_sis
from herramientas import DEFINICION_HERRAMIENTAS, HERRAMIENTAS_MAP


def test_reduccion_monolitos_y_dag_sin_ciclos():
    """Verifica que sistema.py y arquitectura.py hayan reducido su tamaño monolítico sin ciclos de imports."""
    raiz = Path(__file__).resolve().parent.parent
    lineas_sis = len((raiz / "herramientas" / "sistema.py").read_text(encoding="utf-8").splitlines())
    lineas_arq = len((raiz / "herramientas" / "arquitectura.py").read_text(encoding="utf-8").splitlines())

    assert lineas_sis < 900, f"sistema.py sigue demasiado extenso: {lineas_sis} líneas"
    assert lineas_arq < 1050, f"arquitectura.py sigue demasiado extenso: {lineas_arq} líneas"
    assert len(mod_sis.TOOLS_MAP) == 21
    assert len(mod_arq.TOOLS_MAP) == 13
    assert len(HERRAMIENTAS_MAP) == 89
    assert len(DEFINICION_HERRAMIENTAS) == 89

    # Verificar con el propio detector de ciclos de Gaby sobre la carpeta herramientas/
    datos_propios = mod_arq._analizar_metricas_completas_proyecto(raiz / "herramientas")
    ciclos_internos = datos_propios.get("m", {}).get("ciclos_imports", [])
    ciclos_submodulos = [c for c in ciclos_internos if "_sistema_" in str(c) or "_arq_" in str(c)]
    assert ciclos_submodulos == [], f"Se detectaron ciclos de importación en submódulos Fase 4: {ciclos_submodulos}"


def test_retrocompatibilidad_simbolos_y_monkeypatch_en_fachadas(tmp_path: Path, monkeypatch):
    """Confirma que los monkeypatches sobre herramientas.sistema y herramientas.arquitectura surtan efecto real."""
    # 1. Monkeypatch sobre _RUTA_ADRS y _RUTA_LECCIONES en la fachada herramientas.arquitectura
    fake_adrs = tmp_path / "adrs_fachada.json"
    fake_lecs = tmp_path / "lecciones_fachada.json"
    monkeypatch.setattr(mod_arq, "_RUTA_ADRS", fake_adrs)
    monkeypatch.setattr(mod_arq, "_RUTA_LECCIONES", fake_lecs)

    res_adr = mod_arq.registrar_decision_arquitectura("ProyFachada", "Modularizar", "Usar patrón fachada")
    assert "[OK]" in res_adr and fake_adrs.exists()
    assert "ProyFachada" in mod_arq.consultar_decisiones_arquitectura("ProyFachada")

    res_lec = mod_arq.registrar_leccion_arquitectura("Fachada limpia", "Monolito", "Extraer submódulos cohesivos")
    assert "[OK]" in res_lec and fake_lecs.exists()

    # 2. Monkeypatch sobre _CHECKPOINTS_DIR y send2trash en la fachada herramientas.sistema
    fake_chk = tmp_path / "chk_fachada"
    monkeypatch.setattr(mod_sis, "_CHECKPOINTS_DIR", fake_chk)
    archivo_demo = tmp_path / "demo.py"
    archivo_demo.write_text("x = 1\n", encoding="utf-8")
    mod_sis.modificar_archivo(str(archivo_demo), "x = 1", "x = 2")
    assert (fake_chk / "index.json").exists()

    with patch.object(mod_sis, "send2trash", None):
        res_del = mod_sis.borrar_archivo(str(archivo_demo), enviar_papelera=True)
        assert "cancelada por seguridad" in res_del
        assert archivo_demo.exists()
