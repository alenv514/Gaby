# =============================================================================
# tests/test_prompts_modulares.py — Prompts modulares de Gaby Arquitecta
# =============================================================================
from core.prompts import (
    _CAPSULAS,
    _GABY_SYSTEM_PROMPT,
    _PROMPT_NUCLEO,
    detectar_capsulas,
    obtener_system_prompt_completo,
)


def test_nucleo_profesional_sin_elementos_personales():
    prompt = obtener_system_prompt_completo([])
    assert "Gaby Arquitecta" in prompt
    assert "REGLAS ANTI-ALUCINACIÓN" in prompt
    assert "Modo JARVIS" in prompt
    assert "reproducir_en_spotify" not in prompt
    assert "guardar_nota_bitacora" not in prompt
    assert "novia" not in prompt.lower()


def test_trigger_arquitectura_y_persistencia():
    activas = detectar_capsulas("audita las migraciones sql del proyecto")
    assert "arquitecta_dev" in activas
    prompt = obtener_system_prompt_completo(list(activas))
    assert "auditar_arquitectura_proyecto" in prompt
    assert "auditar_esquema_sql" in prompt

    for _ in range(3):
        activas = detectar_capsulas("sí, procede", activas)
        assert "arquitecta_dev" in activas
    activas = detectar_capsulas("gracias", activas)
    assert "arquitecta_dev" not in activas


def test_prompt_completo_incluye_todas_las_capsulas_tecnicas():
    completo = obtener_system_prompt_completo()
    for texto in _CAPSULAS.values():
        assert texto in _GABY_SYSTEM_PROMPT
        assert texto in completo
    assert len(_PROMPT_NUCLEO) < len(_GABY_SYSTEM_PROMPT)


def test_cero_rastros_romanticos_en_codigo_fuente():
    from pathlib import Path
    import re

    raiz = Path(__file__).resolve().parent.parent
    rutas = (
        list((raiz / "core").glob("*.py"))
        + list((raiz / "herramientas").glob("*.py"))
        + list((raiz / "ui").rglob("*"))
        + [raiz / "cerebro.py", raiz / "config_manager.py", raiz / "gaby_launcher.py", raiz / "Modelfile"]
    )
    patron = re.compile(r"\bnovi[oa]s?\b|\bcari[ñn]os[oa]?\b|hola\s+amor|👸", re.IGNORECASE)
    hallazgos = []
    for ruta in rutas:
        if not ruta.is_file() or "__pycache__" in ruta.parts:
            continue
        texto = ruta.read_text(encoding="utf-8", errors="ignore")
        for num, linea in enumerate(texto.splitlines(), 1):
            if patron.search(linea):
                hallazgos.append(f"{ruta.relative_to(raiz)}:{num}")
    assert hallazgos == []
