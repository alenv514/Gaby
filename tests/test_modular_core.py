# =============================================================================
# tests/test_modular_core.py — Pruebas unitarias directas para el paquete core/
# =============================================================================
import pytest
from unittest.mock import MagicMock, patch

from core.prompts import (
    _GABY_SYSTEM_PROMPT,
    obtener_system_prompt_completo,
    _USUARIO_WINDOWS,
    _ESCRITORIO_REAL,
    _DOCUMENTOS_REAL,
    _DESCARGAS_REAL,
)
from core.historial import (
    _sanear_secuencia_mensajes,
    _convertir_mensajes_para_deepseek,
    _truncar_resultado,
    recortar_historial,
)
from core.motor_llm import (
    MODEL_NAME,
    NUM_GPU_LAYERS,
    DEEPSEEK_MODEL,
    get_usar_deepseek,
    set_usar_deepseek,
)
from core.agente import GabyAgent


class TestPromptsModular:
    """Verifica que el módulo core.prompts expone la configuración y prompts esperados."""

    def test_rutas_reales_definidas(self):
        assert isinstance(_USUARIO_WINDOWS, str) and len(_USUARIO_WINDOWS) > 0
        assert "Desktop" in _ESCRITORIO_REAL or "Escritorio" in _ESCRITORIO_REAL
        assert isinstance(_DOCUMENTOS_REAL, str)
        assert isinstance(_DESCARGAS_REAL, str)

    def test_system_prompt_contiene_identidad(self):
        prompt = obtener_system_prompt_completo()
        assert "Gaby" in prompt
        assert "Alen" in prompt
        assert "REGLAS ANTI-ALUCINACIÓN" in prompt
        assert "Modo JARVIS" in prompt


class TestHistorialModular:
    """Verifica que core.historial maneja saneamiento y truncado correctamente."""

    def test_truncado_resultado_largo(self):
        texto_corto = "Hola Alen"
        assert _truncar_resultado(texto_corto) == texto_corto

        texto_enorme = "x" * 20_000
        truncado = _truncar_resultado(texto_enorme)
        assert len(truncado) < 20_000
        assert "RESULTADO TRUNCADO" in truncado

    def test_sanear_secuencia_desordena_tools_huerfanos(self):
        mensajes_corruptos = [
            {"role": "user", "content": "Hola"},
            {"role": "tool", "content": "resultado huerfano sin assistant"},
            {"role": "assistant", "content": "Hola Alen"}
        ]
        sanados = _sanear_secuencia_mensajes(mensajes_corruptos)
        assert len(sanados) == 2
        assert all(m["role"] != "tool" for m in sanados)

    def test_recortar_historial_modular(self):
        mensajes = [
            {"role": "system", "content": "System prompt"},
            {"role": "user", "content": "1"},
            {"role": "assistant", "content": "1"},
            {"role": "user", "content": "2"},
            {"role": "assistant", "content": "2"},
            {"role": "user", "content": "3"},
            {"role": "assistant", "content": "3"},
        ]
        recortados = recortar_historial(mensajes, max_turns=2)
        users = [m for m in recortados if m["role"] == "user"]
        assert len(users) == 2
        assert recortados[0]["role"] == "system"


class TestMotorLLMModular:
    """Verifica la configuración y helpers del motor LLM en core."""

    def test_configuracion_llm_cargada(self):
        assert isinstance(MODEL_NAME, str)
        assert isinstance(NUM_GPU_LAYERS, int)
        assert isinstance(DEEPSEEK_MODEL, str)

    def test_get_set_usar_deepseek(self):
        original = get_usar_deepseek()
        try:
            set_usar_deepseek(False)
            assert get_usar_deepseek() is False
            set_usar_deepseek(True)
            assert get_usar_deepseek() is True
        finally:
            set_usar_deepseek(original)


class TestAgenteModular:
    """Verifica los métodos del agente en core.agente."""

    def test_es_texto_ruido_modular(self):
        assert GabyAgent._es_texto_ruido("nn.") is True
        assert GabyAgent._es_texto_ruido("\\n\\n.") is True
        assert GabyAgent._es_texto_ruido("¡Listo, Alen! Ya quedó configurado.") is False

    def test_limpiar_markdown_modular(self):
        limpio = GabyAgent._limpiar_markdown("**Texto** en _negrita_ y `codigo`")
        assert "**" not in limpio
        assert "_" not in limpio
        assert "`" not in limpio

    def test_extraer_tool_calls_de_texto(self):
        agente = GabyAgent.__new__(GabyAgent)
        texto = 'Aquí está el comando: {"name": "obtener_hora_fecha", "arguments": {}}'
        calls = agente._extraer_tool_calls_de_texto(texto)
        assert len(calls) == 1
        assert calls[0]["function"]["name"] == "obtener_hora_fecha"
