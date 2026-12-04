# =============================================================================
# tests/test_cerebro.py  —  Tests para el núcleo de inteligencia de Gaby
# =============================================================================
# Cubre las funciones de limpieza de texto y gestión de historial
# sin requerir conexión a la API ni cargar modelos de IA.
#
# Ejecutar: pytest tests/test_cerebro.py -v
# =============================================================================
import sys
import os
import pytest
from unittest.mock import MagicMock, patch

# Agregar el directorio raíz del proyecto al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cerebro
from cerebro import GabyAgent


# =============================================================================
# TESTS: GabyAgent._limpiar_markdown
# =============================================================================
class TestLimpiarMarkdown:
    """Verifica que el limpiador de Markdown elimina el formato
    correctamente para que el texto sea apto para TTS."""

    def test_negrita_se_elimina(self):
        resultado = GabyAgent._limpiar_markdown("texto **negrita** aquí")
        assert "**" not in resultado
        assert "negrita" in resultado

    def test_cursiva_con_asteriscos_se_elimina(self):
        resultado = GabyAgent._limpiar_markdown("texto *cursiva* aquí")
        assert "*" not in resultado
        assert "cursiva" in resultado

    def test_cursiva_con_guiones_se_elimina(self):
        resultado = GabyAgent._limpiar_markdown("texto _cursiva_ aquí")
        assert "_cursiva_" not in resultado
        assert "cursiva" in resultado

    def test_headers_se_eliminan(self):
        resultado = GabyAgent._limpiar_markdown("# Título Principal\n## Subtítulo")
        assert "#" not in resultado
        assert "Título" in resultado

    def test_codigo_inline_se_elimina(self):
        resultado = GabyAgent._limpiar_markdown("usa el comando `pip install`")
        assert "`" not in resultado
        assert "pip install" in resultado

    def test_bloque_codigo_se_elimina(self):
        resultado = GabyAgent._limpiar_markdown("```python\nprint('hola')\n```")
        assert "```" not in resultado

    def test_links_markdown_se_simplifican(self):
        resultado = GabyAgent._limpiar_markdown("visita [Google](https://google.com)")
        assert "Google" in resultado
        assert "https://google.com" not in resultado

    def test_emojis_se_eliminan(self):
        """XTTSv2 no puede pronunciar emojis y causa errores si pasan al motor."""
        resultado = GabyAgent._limpiar_markdown("Hola! 😊 Todo bien ❤️")
        assert "😊" not in resultado
        assert "❤️" not in resultado
        assert "Hola" in resultado

    def test_texto_plano_se_preserva(self):
        texto = "Hola Alen, ¿cómo estás hoy?"
        resultado = GabyAgent._limpiar_markdown(texto)
        assert "Hola Alen" in resultado
        assert "cómo estás" in resultado

    def test_viñetas_se_eliminan(self):
        resultado = GabyAgent._limpiar_markdown("- Item uno\n- Item dos\n- Item tres")
        assert "- Item" not in resultado
        assert "Item" in resultado

    def test_identificadores_con_guiones_bajos_se_preservan_y_llegan_intactos_a_ui(self):
        texto = "Revisa `_truncar_resultado` y `auditar_arquitectura_proyecto` en `core/historial_local.py`."
        limpio_voz = GabyAgent._limpiar_markdown(texto)
        assert "_truncar_resultado" in limpio_voz
        assert "auditar_arquitectura_proyecto" in limpio_voz
        assert "core/historial_local.py" in limpio_voz

        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = []
        with patch.object(cerebro, "_decir") as mock_decir, \
             patch.object(cerebro, "_ui_mensaje") as mock_ui:
            agente._publicar_respuesta(texto)
            mock_decir.assert_called_once()
            mock_ui.assert_called_once_with("gaby", texto)
            assert "`_truncar_resultado`" in mock_ui.call_args[0][1]
            assert "`auditar_arquitectura_proyecto`" in mock_ui.call_args[0][1]


# =============================================================================
# TESTS: GabyAgent._recortar_historial
# =============================================================================
class TestRecortarHistorial:
    """Verifica que el recorte de historial funciona correctamente
    y que nunca elimina el system prompt."""

    def _crear_agente_mock(self, max_turns: int = 3) -> GabyAgent:
        """Crea un GabyAgent con mocks para evitar conexiones reales."""
        with patch.object(GabyAgent, "_verificar_conexion", return_value=None), \
             patch.object(GabyAgent, "_cargar_historial", return_value=None), \
             patch.object(GabyAgent, "_inyectar_system_prompt", return_value=None):
            agente = GabyAgent.__new__(GabyAgent)
            agente.model = "test"
            agente.messages = []
            agente._max_turns = max_turns
            return agente

    def _construir_historial(self, n_turnos: int, con_system: bool = False):
        """Construye un historial ficticio con N turnos usuario-asistente."""
        msgs = []
        if con_system:
            msgs.append({"role": "system", "content": "Eres Gaby."})
        for i in range(n_turnos):
            msgs.append({"role": "user", "content": f"Pregunta {i+1}"})
            msgs.append({"role": "assistant", "content": f"Respuesta {i+1}"})
        return msgs

    def test_historial_corto_no_se_recorta(self):
        agente = self._crear_agente_mock(max_turns=5)
        agente.messages = self._construir_historial(3)  # Solo 3 turnos, límite es 5
        original_len = len(agente.messages)
        agente._recortar_historial()
        assert len(agente.messages) == original_len

    def test_historial_largo_se_recorta(self):
        agente = self._crear_agente_mock(max_turns=3)
        agente.messages = self._construir_historial(8)  # 8 turnos, límite es 3
        agente._recortar_historial()
        # Después del recorte, solo deben quedar ≤ 3 mensajes de usuario
        user_msgs = [m for m in agente.messages if m["role"] == "user"]
        assert len(user_msgs) <= 3

    def test_system_prompt_nunca_se_elimina(self):
        """CRÍTICO: el system prompt (personalidad de Gaby) no debe perderse."""
        agente = self._crear_agente_mock(max_turns=2)
        agente.messages = self._construir_historial(10, con_system=True)
        agente._recortar_historial()
        assert agente.messages[0]["role"] == "system", \
            "El system prompt fue eliminado por el recorte de historial"
        assert "Gaby" in agente.messages[0]["content"]

    def test_max_turns_cero_no_recorta(self):
        """Con max_turns=0 (sin límite), el historial nunca se recorta."""
        agente = self._crear_agente_mock(max_turns=0)
        agente.messages = self._construir_historial(20)
        original_len = len(agente.messages)
        agente._recortar_historial()
        assert len(agente.messages) == original_len

    def test_historial_vacio_no_falla(self):
        """Un historial vacío no debe causar excepciones."""
        agente = self._crear_agente_mock(max_turns=5)
        agente.messages = []
        agente._recortar_historial()  # No debe lanzar error
        assert agente.messages == []


# =============================================================================
# TESTS: _convertir_mensajes_para_deepseek
# =============================================================================
class TestConvertirMensajesParaDeepSeek:
    """Verifica que la conversión de mensajes al formato DeepSeek
    sea correcta y robusta ante historiales incompletos."""

    def test_mensaje_usuario_simple_se_convierte(self):
        msgs = [{"role": "user", "content": "Hola Gaby"}]
        resultado = cerebro._convertir_mensajes_para_deepseek(msgs)
        assert len(resultado) == 1
        assert resultado[0]["role"] == "user"
        assert resultado[0]["content"] == "Hola Gaby"

    def test_mensaje_asistente_simple_se_convierte(self):
        msgs = [
            {"role": "user", "content": "Hola"},
            {"role": "assistant", "content": "¡Hola Alen!"},
        ]
        resultado = cerebro._convertir_mensajes_para_deepseek(msgs)
        assert len(resultado) == 2
        assert resultado[1]["role"] == "assistant"
        assert resultado[1]["content"] == "¡Hola Alen!"

    def test_tool_calls_reciben_ids_correlativos(self):
        msgs = [
            {"role": "user", "content": "Pon música"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "function": {
                        "name": "reproducir_en_spotify",
                        "arguments": {"cancion": "Bohemian Rhapsody"}
                    }
                }]
            },
            {"role": "tool", "content": "Reproduciendo Bohemian Rhapsody"},
        ]
        resultado = cerebro._convertir_mensajes_para_deepseek(msgs)
        # El mensaje tool debe tener un tool_call_id
        tool_msgs = [m for m in resultado if m["role"] == "tool"]
        assert len(tool_msgs) == 1
        assert "tool_call_id" in tool_msgs[0]
        assert tool_msgs[0]["tool_call_id"].startswith("call_")

    def test_historial_incompleto_no_falla(self):
        """Un historial con tool_calls sin respuesta tool no debe causar error 400."""
        msgs = [
            {"role": "user", "content": "Haz algo"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "function": {"name": "abrir_pagina_web", "arguments": {"url": "google.com"}}
                }]
            },
            # Falta el mensaje "tool" de respuesta — historial incompleto
        ]
        resultado = cerebro._convertir_mensajes_para_deepseek(msgs)
        # No debe lanzar excepción y debe sanar el historial
        assert isinstance(resultado, list)


# =============================================================================
# TESTS: GabyAgent._es_texto_ruido y filtro de respuestas
# =============================================================================
class TestFiltroRuido:
    """Verifica que respuestas vacías, secuencias de escape y tokens residuales
    (ej: '\\n\\n.', 'nn.', 'none', '.') sean detectados como ruido."""

    @pytest.mark.parametrize("texto", [
        "", "   ", ".", "..", "...", "\\n\\n.", "\n\n.", "nn .", "nn.", "nn",
        "\\n\\n", "none", "n/a", "ok", "  .  "
    ])
    def test_detecta_ruido(self, texto):
        assert GabyAgent._es_texto_ruido(texto) is True

    @pytest.mark.parametrize("texto", [
        "¡Listo, Alen!", "Ya creé el archivo", "Todo quedó perfecto", "Hecho con éxito"
    ])
    def test_acepta_texto_valido(self, texto):
        assert GabyAgent._es_texto_ruido(texto) is False

    def test_publicar_respuesta_ignora_ruido(self):
        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = []
        with patch.object(cerebro, "_decir") as mock_decir, \
             patch.object(cerebro, "_ui_mensaje") as mock_ui:
            agente._publicar_respuesta("\\n\\n.")
            mock_decir.assert_not_called()
            mock_ui.assert_not_called()
            assert len(agente.messages) == 0

    def test_publicar_respuesta_emite_texto_valido(self):
        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = []
        texto = "Listo, Alen! Ya cree el archivo."
        with patch.object(cerebro, "_decir") as mock_decir, \
             patch.object(cerebro, "_ui_mensaje") as mock_ui:
            agente._publicar_respuesta(texto)
            mock_decir.assert_called_once()
            mock_ui.assert_called_once()
            assert len(agente.messages) == 1

    @pytest.mark.parametrize("respuesta_corta", ["Sí", "Si", "No", "Sí.", "No.", "42"])
    def test_respuestas_cortas_legitimas_si_y_no_llegan_al_usuario(self, respuesta_corta):
        assert GabyAgent._es_texto_ruido(respuesta_corta) is False
        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = []
        with patch.object(cerebro, "_decir") as mock_decir, \
             patch.object(cerebro, "_ui_mensaje") as mock_ui:
            agente._publicar_respuesta(respuesta_corta)
            mock_decir.assert_called_once()
            mock_ui.assert_called_once_with("gaby", respuesta_corta)
            assert len(agente.messages) == 1
            assert agente.messages[0]["content"] == respuesta_corta


# =============================================================================
# TESTS: _sanear_secuencia_mensajes y robustez multi-turno
# =============================================================================
class TestSanearSecuenciaMensajes:
    """Verifica que _sanear_secuencia_mensajes repara el historial garantizando
    la estricta compatibilidad con la especificación de OpenAI/DeepSeek."""

    def test_historial_vacio_retorna_vacio(self):
        assert cerebro._sanear_secuencia_mensajes([]) == []

    def test_secuencia_valida_con_tool_se_mantiene_intacta(self):
        msgs = [
            {"role": "user", "content": "¿Qué hora es?"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"function": {"name": "obtener_hora", "arguments": {}}}]
            },
            {"role": "tool", "content": "14:30"},
            {"role": "assistant", "content": "Son las 14:30, Alen."}
        ]
        sanados = cerebro._sanear_secuencia_mensajes(msgs)
        assert len(sanados) == 4
        assert sanados[1].get("tool_calls") is not None
        assert sanados[2]["role"] == "tool"

    def test_tool_calls_huerfano_seguido_de_assistant_se_limpia(self):
        """Si un assistant con tool_calls no tiene tool pero le sigue la respuesta final,
        el invocador huérfano se omite manteniendo el flujo conversacional directo."""
        msgs = [
            {"role": "user", "content": "Pausa la música"},
            {
                "role": "assistant",
                "content": '{"name": "controlar_musica", "arguments": {"accion": "pausar"}}',
                "tool_calls": [{"function": {"name": "controlar_musica", "arguments": {"accion": "pausar"}}}]
            },
            {"role": "assistant", "content": "Música en pausa, Alen."}
        ]
        sanados = cerebro._sanear_secuencia_mensajes(msgs)
        assert len(sanados) == 2
        assert sanados[0]["role"] == "user"
        assert sanados[1]["role"] == "assistant"
        assert sanados[1]["content"] == "Música en pausa, Alen."

    def test_tool_calls_huerfano_al_final_se_convierte_a_texto(self):
        """Si un assistant con tool_calls quedó incompleto al final del historial:
        - Si no tenía contenido propio, se descarta (nunca se inserta texto inventado) y se registra la modificación.
        - Si tenía contenido textual legítimo, se retira tool_calls conservando su texto original."""
        cerebro._REGISTRO_MODIFICACIONES_HISTORIAL.clear()

        msgs_sin_texto = [
            {"role": "user", "content": "Ejecuta algo"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"function": {"name": "alguna_herramienta", "arguments": {}}}]
            }
        ]
        sanados = cerebro._sanear_secuencia_mensajes(msgs_sin_texto)
        assert len(sanados) == 1
        assert sanados[0]["role"] == "user"
        assert all("He procesado las operaciones solicitadas" not in m.get("content", "") for m in sanados)
        assert len(cerebro._REGISTRO_MODIFICACIONES_HISTORIAL) >= 1
        assert "alguna_herramienta" in cerebro._REGISTRO_MODIFICACIONES_HISTORIAL[-1]

        msgs_con_texto = [
            {"role": "user", "content": "Ejecuta algo"},
            {
                "role": "assistant",
                "content": "Voy a revisar el estado primero.",
                "tool_calls": [{"function": {"name": "alguna_herramienta", "arguments": {}}}]
            }
        ]
        sanados_texto = cerebro._sanear_secuencia_mensajes(msgs_con_texto)
        assert len(sanados_texto) == 2
        assert "tool_calls" not in sanados_texto[1]
        assert sanados_texto[1]["content"] == "Voy a revisar el estado primero."

    def test_tool_huerfano_sin_llamada_se_descarta(self):
        """Un mensaje con role='tool' que quedó huérfano debe ser descartado
        para evitar HTTP 400 Bad Request."""
        msgs = [
            {"role": "user", "content": "Hola"},
            {"role": "tool", "content": "resultado residual huérfano"},
            {"role": "assistant", "content": "Hola Alen"}
        ]
        sanados = cerebro._sanear_secuencia_mensajes(msgs)
        assert len(sanados) == 2
        assert all(m["role"] != "tool" for m in sanados)

    def test_multiples_tools_en_una_llamada_valida(self):
        """Si un assistant invocó 2 herramientas y le siguen 2 tools, ambos se conservan."""
        msgs = [
            {"role": "user", "content": "Hora y batería"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"function": {"name": "obtener_hora", "arguments": {}}},
                    {"function": {"name": "consultar_bateria", "arguments": {}}}
                ]
            },
            {"role": "tool", "content": "15:00"},
            {"role": "tool", "content": "Batería: 90%"},
            {"role": "assistant", "content": "Son las 15:00 y tienes 90% de batería."}
        ]
        sanados = cerebro._sanear_secuencia_mensajes(msgs)
        assert len(sanados) == 5
        assert len(sanados[1]["tool_calls"]) == 2
        assert sanados[2]["role"] == "tool"
        assert sanados[3]["role"] == "tool"


class TestRobustezMultiTurnoYHerramientas:
    """Verifica la estabilidad y ausencia de fallos 400 tras múltiples
    turnos continuos con llamadas a herramientas y recorte de memoria."""

    def test_sesion_larga_20_turnos_con_herramientas(self):
        agente = GabyAgent.__new__(GabyAgent)
        agente.model = "test"
        agente.messages = [{"role": "system", "content": "Eres Gaby."}]
        agente._max_turns = 8

        # Simular 20 turnos de interacción continua con herramientas
        for i in range(20):
            agente.messages.append({"role": "user", "content": f"Acción {i+1}"})
            # Turno par: usa herramienta; Turno impar: respuesta directa
            if i % 2 == 0:
                agente.messages.append({
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": f"herramienta_{i}", "arguments": {}}}]
                })
                agente.messages.append({"role": "tool", "content": f"resultado_{i}"})
            agente.messages.append({"role": "assistant", "content": f"Confirmación {i+1}"})
            # Podar cada turno como lo hace enviar_mensaje()
            agente._recortar_historial()

        # Comprobar que el historial activo respeta max_turns
        turnos_user = [m for m in agente.messages if m["role"] == "user"]
        assert len(turnos_user) <= 8

        # Comprobar que la conversión a DeepSeek es 100% limpia sin IDs dummy
        conv = cerebro._convertir_mensajes_para_deepseek(agente.messages)
        for m in conv:
            if m["role"] == "tool":
                assert m.get("tool_call_id") is not None
                assert not m["tool_call_id"].startswith("dummy_")

        # Comprobar que el system prompt sigue en la posición 0
        assert agente.messages[0]["role"] == "system"


class TestModoEjecutivoVsDetalladoArquitectura:
    """Verifica que las respuestas de arquitectura sean cortas/ejecutivas por defecto
    y solo se extiendan cuando Alen pida explícitamente una explicación detallada."""

    def test_por_defecto_arquitectura_no_es_detallada(self):
        assert not GabyAgent._solicito_respuesta_detallada("Créame la arquitectura para TurnoYa en el escritorio")
        assert not GabyAgent._solicito_respuesta_detallada("Diseña el esquema SQL y contrato de API de mi proyecto")

    def test_detecta_solicitud_explicita_de_detalle(self):
        assert GabyAgent._solicito_respuesta_detallada("Explícame a detalle la arquitectura de TurnoYa")
        assert GabyAgent._solicito_respuesta_detallada("Dame una respuesta detallada paso a paso de por qué elegiste PostgreSQL")
        assert GabyAgent._solicito_respuesta_detallada("Háblame a fondo de cada módulo y sus trade-offs")

    def test_post_herramienta_sin_detalle_intercepta_parrafos_largos_y_llama_respuesta_final(self):
        """Verifica que si tras ejecutar una herramienta el modelo devuelve un párrafo largo (>320 chars),
        se intercepte obligatoriamente y se delegue en _generar_respuesta_final para garantizar brevedad de voz."""
        from unittest.mock import MagicMock, patch
        import core.agente as agente_mod

        agente = agente_mod.GabyAgent.__new__(agente_mod.GabyAgent)
        agente.messages = [{"role": "system", "content": "prompt"}, {"role": "user", "content": "inicia el proyecto"}]
        agente._capsulas_activas = {"arquitecta_dev": True}
        agente._thinking = MagicMock()
        agente._inyectar_system_prompt = MagicMock()
        agente._recortar_historial = MagicMock()
        agente._generar_respuesta_final = MagicMock()
        agente._publicar_respuesta = MagicMock()

        # Paso 1: devuelve un tool_call
        resp_p1 = {
            "message": {
                "content": "",
                "tool_calls": [{"function": {"name": "gestionar_fase_proyecto_arquitectura", "arguments": {"nombre_proyecto": "Test", "accion": "iniciar"}}}]
            }
        }
        # Paso 2: devuelve un párrafo enorme (500 chars) sin tool_calls
        parrafo_gigante = "listo alen, te resumo todas las reglas y entidades: regla 1 ... regla 2 ... regla 3 ... entidad 1 con campos a, b, c, d ... entidad 2 con campos e, f, g ... entidad 3 con campos h, i, j ... ciclo de vida completo ... endpoints asociados ..." * 2
        resp_p2 = {
            "message": {
                "content": parrafo_gigante,
                "tool_calls": []
            }
        }

        with patch("core.agente.chat_con_ia", side_effect=[resp_p1, resp_p2]), \
             patch.object(agente, "_procesar_y_ejecutar_herramientas", return_value=False):
            agente.enviar_mensaje("inicia el proyecto")

        # Como el texto era > 320 caracteres, NO debe haberse publicado directamente a voz/TTS
        agente._publicar_respuesta.assert_not_called()
        # Debe haber llamado a _generar_respuesta_final para sintetizar ejecutivamente
        agente._generar_respuesta_final.assert_called_once()

    def test_herramienta_agrega_recordatorio_brevedad_al_resultado_tool(self):
        """Verifica que el resultado de la herramienta inyecte el recordatorio de voz para el LLM."""
        from unittest.mock import MagicMock
        import core.agente as agente_mod

        agente = agente_mod.GabyAgent.__new__(agente_mod.GabyAgent)
        agente.messages = [{"role": "user", "content": "diseña la arquitectura"}]
        agente._capsulas_activas = {"arquitecta_dev": True}

        # Ejecutamos una herramienta mockeada
        with MagicMock() as mock_tool:
            mock_tool.return_value = "Fase 1 completada exitosamente."
            with patch.dict(agente_mod.HERRAMIENTAS_MAP, {"dummy_tool": mock_tool}):
                tool_calls = [{"function": {"name": "dummy_tool", "arguments": {}}}]
                agente._procesar_y_ejecutar_herramientas(tool_calls)

        tool_msgs = [m for m in agente.messages if m.get("role") == "tool"]
        assert len(tool_msgs) == 1
        assert "RECORDATORIO DE VOZ" in tool_msgs[0]["content"]
        assert "MÁXIMO 2 o 3 frases" in tool_msgs[0]["content"]


class TestCierrePorEstadoRealHerramienta:
    """Verifica el Cambio A: el mensaje de cierre depende del estado real (ok/error/denegado),
    hace 1 reintento si el modelo devuelve ruido y, si vuelve a fallar, entrega el resultado crudo."""

    def test_accion_denegada_nunca_se_reporta_como_hecha(self):
        import core.agente as agente_mod

        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = [{"role": "user", "content": "borra permanentemente todo"}]
        agente._capsulas_activas = {}
        agente._resultados_turno = []
        agente._thinking = MagicMock()

        captura_mensajes_cierre = []

        def fake_chat_con_ia(mensajes, **kwargs):
            captura_mensajes_cierre.append(list(mensajes))
            return {"message": {"content": "nn.", "tool_calls": []}}

        with patch.object(agente, "_verificar_seguridad", return_value=False), \
             patch("core.agente.chat_con_ia", side_effect=fake_chat_con_ia), \
             patch.object(cerebro, "_decir") as mock_decir, \
             patch.object(cerebro, "_ui_mensaje") as mock_ui:
            tool_calls = [{"function": {"name": "borrar_archivo", "arguments": {"ruta": "a.txt", "enviar_papelera": False}}}]
            agente._procesar_y_ejecutar_herramientas(tool_calls)

        # Se hicieron exactamente 2 llamadas (intento inicial + 1 reintento)
        assert len(captura_mensajes_cierre) == 2
        prompt_cierre = captura_mensajes_cierre[0][-1]["content"]
        assert "borrar_archivo=denegado" in prompt_cierre
        assert "DENEGADA" in prompt_cierre
        assert "exitosamente" not in prompt_cierre.lower()

        # Al fallar ambos intentos del LLM, publica el resultado crudo de denegación y jamás dice que se completó
        assert mock_ui.called
        texto_publicado = mock_ui.call_args[0][1]
        assert "denegó el permiso por seguridad" in texto_publicado
        assert "completé la operación" not in texto_publicado
        assert "Listo" not in texto_publicado

    def test_accion_fallida_nunca_se_reporta_como_hecha(self):
        import core.agente as agente_mod

        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = [{"role": "user", "content": "ejecuta herramienta rota"}]
        agente._capsulas_activas = {}
        agente._resultados_turno = []
        agente._thinking = MagicMock()

        captura_mensajes_cierre = []

        def fake_chat_con_ia(mensajes, **kwargs):
            captura_mensajes_cierre.append(list(mensajes))
            return {"message": {"content": "", "tool_calls": []}}

        def tool_rota(**kwargs):
            raise RuntimeError("Fallo de conexión a base de datos")

        with patch.dict(cerebro.HERRAMIENTAS_MAP, {"tool_rota": tool_rota}), \
             patch("core.agente.chat_con_ia", side_effect=fake_chat_con_ia), \
             patch.object(cerebro, "_decir") as mock_decir, \
             patch.object(cerebro, "_ui_mensaje") as mock_ui:
            tool_calls = [{"function": {"name": "tool_rota", "arguments": {}}}]
            agente._procesar_y_ejecutar_herramientas(tool_calls)
            agente._generar_respuesta_final()

        assert len(captura_mensajes_cierre) == 2
        prompt_cierre = captura_mensajes_cierre[0][-1]["content"]
        assert "tool_rota=error" in prompt_cierre
        assert "NO se completó" in prompt_cierre
        assert "exitosamente" not in prompt_cierre.lower()

        texto_publicado = mock_ui.call_args[0][1]
        assert "Fallo de conexión a base de datos" in texto_publicado
        assert "completé la operación" not in texto_publicado
        assert "Ya quedó" not in texto_publicado

    def test_reintento_exitoso_en_cierre_usa_respuesta_del_segundo_intento(self):
        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = [{"role": "user", "content": "¿qué hora es?"}]
        agente._capsulas_activas = {}
        agente._resultados_turno = [
            {"herramienta": "obtener_hora", "argumentos": {}, "estado": "ok", "resultado_crudo": "19:45"}
        ]
        agente._thinking = MagicMock()

        respuestas = [
            {"message": {"content": "nn.", "tool_calls": []}},
            {"message": {"content": "Son las 19:45, Alen.", "tool_calls": []}},
        ]
        with patch("core.agente.chat_con_ia", side_effect=respuestas) as mock_chat, \
             patch.object(cerebro, "_decir") as mock_decir, \
             patch.object(cerebro, "_ui_mensaje") as mock_ui:
            agente._generar_respuesta_final()

        assert mock_chat.call_count == 2
        mock_ui.assert_called_once_with("gaby", "Son las 19:45, Alen.")


class TestAlmacenEvidenciaPorTurno:
    """Verifica el Cambio C: almacén de evidencia por turno con resultado íntegro previo al truncamiento y reinicio en enviar_mensaje."""

    def test_almacena_resultado_completo_previo_a_truncamiento_y_metadatos(self):
        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = [{"role": "user", "content": "lee el archivo grande"}]
        agente._capsulas_activas = {}
        agente._evidencia_turno = []
        agente._resultados_turno = agente._evidencia_turno

        tramo_central_unico = "DATO_CENTRAL_QUE_SE_TRUNCA_EN_MENSAJE_PERO_VIVE_EN_EVIDENCIA_98765"
        salida_grande = ("A" * 6000) + tramo_central_unico + ("Z" * 8000)

        def tool_grande(ruta: str):
            return salida_grande

        with patch.dict(cerebro.HERRAMIENTAS_MAP, {"tool_grande": tool_grande}):
            tool_calls = [{"function": {"name": "tool_grande", "arguments": {"ruta": "grande.txt"}}}]
            agente._procesar_y_ejecutar_herramientas(tool_calls)

        # El mensaje en self.messages fue truncado y no contiene el tramo central
        msg_tool = [m for m in agente.messages if m.get("role") == "tool"][0]["content"]
        assert tramo_central_unico not in msg_tool

        # Pero el almacén de evidencia del turno conserva el resultado_completo íntegro + ruta_spill + origen
        evidencia = agente.obtener_evidencia_turno()
        assert len(evidencia) == 1
        ev = evidencia[0]
        assert ev["herramienta"] == "tool_grande"
        assert ev["argumentos"] == {"ruta": "grande.txt"}
        assert ev["estado"] == "ok"
        assert ev["origen"] == "principal"
        assert tramo_central_unico in ev["resultado_completo"]
        assert len(ev["resultado_completo"]) == len(salida_grande)
        assert ev["ruta_spill"].endswith(".txt")

    def test_evidencia_turno_se_reinicia_en_cada_enviar_mensaje(self):
        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = [{"role": "system", "content": "prompt"}]
        agente._capsulas_activas = {}
        agente._max_turns = 5
        agente._thinking = MagicMock()
        agente._inyectar_system_prompt = MagicMock()
        agente._recortar_historial = MagicMock()
        agente._evidencia_turno = [
            {
                "herramienta": "tool_turno_anterior",
                "argumentos": {},
                "estado": "ok",
                "resultado_completo": "evidencia vieja",
                "origen": "principal",
            }
        ]

        resp_directa = {"message": {"content": "Hola Alen.", "tool_calls": []}}
        with patch("core.agente.chat_con_ia", return_value=resp_directa), \
             patch.object(cerebro, "_decir"), \
             patch.object(cerebro, "_ui_mensaje"):
            agente.enviar_mensaje("hola")

        assert agente.obtener_evidencia_turno() == []


class TestVerificadorDeterministaPorEvidencia:
    """Verifica el Cambio E: verificador determinista (acciones, identificadores, tecnologías,
    cifras con unidad, cuantificadores universales sobre evidencia acotada, normalizaciones)
    enganchado en un único método _publicar_respuesta compartido."""

    def test_unico_metodo_publicar_respuesta_compartido(self):
        from core.agente import GabyAgent as BaseAgent
        assert cerebro.GabyAgent._publicar_respuesta is BaseAgent._publicar_respuesta

    def test_marca_tecnologia_y_cifra_ausentes_de_evidencia(self):
        from core.verificador import verificar_respuesta_contra_evidencia

        evidencia = [
            {
                "herramienta": "auditar_arquitectura_proyecto",
                "argumentos": {"ruta_proyecto": "demo"},
                "estado": "ok",
                "resultado_completo": "Escala: 12 archivos | 1,450 líneas. Tablas: 3 tablas.",
                "ruta_spill": "",
                "origen": "principal",
            }
        ]
        res = verificar_respuesta_contra_evidencia(
            "El proyecto usa FrameworkInventado.js con 85 archivos y 9,200 líneas.",
            evidencia=evidencia,
            mensaje_usuario="audita demo",
        )
        assert res["valido"] is False
        texto_hallazgos = " | ".join(res["hallazgos"])
        assert "FrameworkInventado.js" in texto_hallazgos
        assert "85 archivos" in texto_hallazgos
        assert "9,200 lineas" in texto_hallazgos

    def test_normaliza_separadores_miles_numeros_en_palabras_y_guiones_bajos(self):
        from core.verificador import verificar_respuesta_contra_evidencia

        evidencia = [
            {
                "herramienta": "auditar_arquitectura_proyecto",
                "argumentos": {},
                "estado": "ok",
                "resultado_completo": "Función: validar_esquema_local en validador_base.py. Escala: 14,342 líneas y 3 tablas.",
                "ruta_spill": "",
                "origen": "principal",
            }
        ]
        # Usa 14.342 (punto de miles), "tres tablas" (en palabra) y "validar_esquema_local"
        res = verificar_respuesta_contra_evidencia(
            "En validador_base.py la función validar_esquema_local procesa 14.342 líneas y tres tablas.",
            evidencia=evidencia,
            mensaje_usuario="revisa",
        )
        assert res["valido"] is True
        assert res["hallazgos"] == []

    def test_marca_cuantificador_universal_sobre_evidencia_acotada(self):
        from core.verificador import verificar_respuesta_contra_evidencia

        evidencia_truncada = [
            {
                "herramienta": "leer_archivo",
                "argumentos": {"ruta": "modulo.py", "StartLine": 1, "EndLine": 50},
                "estado": "ok",
                "resultado_completo": "def iniciar(): pass",
                "ruta_spill": ".gaby_cache/spill/output_123.txt",
                "origen": "subagente#1",
            }
        ]
        res = verificar_respuesta_contra_evidencia(
            "Revisé modulo.py y hay cero errores en todos los archivos.",
            evidencia=evidencia_truncada,
            mensaje_usuario="revisa modulo.py",
        )
        assert res["valido"] is False
        assert any("cuantificador universal" in h for h in res["hallazgos"])

    def test_politica_un_reintento_y_aviso_visible_si_persiste(self):
        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = [{"role": "user", "content": "dime cuántas líneas tiene"}]
        agente._evidencia_turno = [
            {
                "herramienta": "auditar_arquitectura_proyecto",
                "argumentos": {},
                "estado": "ok",
                "resultado_completo": "Escala: 10 archivos | 500 líneas.",
                "ruta_spill": "",
                "origen": "principal",
            }
        ]
        agente._resultados_turno = agente._evidencia_turno

        # El reintento sigue insistiendo en una cifra inventada (9999 líneas)
        resp_reintento_invalida = {
            "message": {"content": "Tiene 9999 líneas en total.", "tool_calls": []}
        }
        with patch("core.agente.chat_con_ia", return_value=resp_reintento_invalida) as mock_chat, \
             patch.object(cerebro, "_decir") as mock_decir, \
             patch.object(cerebro, "_ui_mensaje") as mock_ui:
            agente._publicar_respuesta("Tiene 9999 líneas en total.")

        assert mock_chat.call_count == 1
        texto_ui = mock_ui.call_args[0][1]
        assert "AVISO DEL VERIFICADOR" in texto_ui
        assert "9999 lineas" in texto_ui


class TestFallbackCapsulasMaxTokensYModeloUsado:
    """Verifica el Cambio F: cápsulas vigentes tras fallback a Ollama, no bajar max_tokens tras herramienta
    de escritura, y retorno de modelo_usado / cambio_modelo desde chat_con_ia."""

    def test_tras_fallback_a_ollama_las_capsulas_siguen_aplicandose(self):
        from core.motor_llm import get_usar_deepseek, set_usar_deepseek

        estado_original = get_usar_deepseek()
        try:
            # Simular fallo de DeepSeek con fallback activo a Ollama (USAR_DEEPSEEK = False)
            set_usar_deepseek(False)
            agente = GabyAgent.__new__(GabyAgent)
            agente.messages = []
            agente._capsulas_activas = {"arquitecta_dev": 4}
            agente._inyectar_system_prompt()

            assert len(agente.messages) == 1
            assert agente.messages[0]["role"] == "system"
            assert "auditar_arquitectura_proyecto" in agente.messages[0]["content"]
            assert "crear_documento_pdf" not in agente.messages[0]["content"]

            # En el siguiente turno cambia a docs_web y el system prompt se actualiza aun en modo Ollama
            agente._capsulas_activas = {"docs_web": 4}
            agente._inyectar_system_prompt()
            assert "crear_documento_pdf" in agente.messages[0]["content"]
            assert "auditar_arquitectura_proyecto" not in agente.messages[0]["content"]
        finally:
            set_usar_deepseek(estado_original)

    def test_no_baja_max_tokens_a_512_si_paso_previo_fue_herramienta_escritura(self):
        agente = GabyAgent.__new__(GabyAgent)
        agente.messages = [{"role": "system", "content": "prompt"}]
        agente._capsulas_activas = {}
        agente._max_turns = 5
        agente._thinking = MagicMock()
        agente._recortar_historial = MagicMock()
        agente._generar_respuesta_final = MagicMock()

        max_tokens_vistos = []

        def fake_chat_con_ia(mensajes, tools=None, max_tokens=4096, usar_reasoner=False):
            max_tokens_vistos.append(max_tokens)
            if len(max_tokens_vistos) == 1:
                return {
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "escribir_archivo",
                                    "arguments": {"ruta": "salida.md", "contenido": "ok"},
                                }
                            }
                        ],
                    },
                    "modelo_usado": "deepseek-reasoner",
                }
            return {
                "message": {"content": "Listo.", "tool_calls": []},
                "modelo_usado": "deepseek-reasoner",
            }

        with patch("core.agente.chat_con_ia", side_effect=fake_chat_con_ia), \
             patch.dict(cerebro.HERRAMIENTAS_MAP, {"escribir_archivo": lambda **kw: "Archivo guardado."}), \
             patch.object(cerebro, "_decir"), \
             patch.object(cerebro, "_ui_mensaje"):
            agente.enviar_mensaje("audita y genera el blueprint del proyecto")

        assert len(max_tokens_vistos) == 2
        assert max_tokens_vistos[0] == 8192
        assert max_tokens_vistos[1] == 8192  # No bajó a 512 porque el paso 1 fue herramienta de escritura

    def test_chat_con_ia_devuelve_modelo_usado_y_cambio_modelo_en_fallback(self):
        import core.motor_llm as mod_llm

        estado_original = mod_llm.get_usar_deepseek()
        try:
            mod_llm.set_usar_deepseek(True)
            fake_ollama_resp = {"message": {"content": "Respuesta desde Ollama", "tool_calls": []}}
            fake_ollama = MagicMock()
            fake_ollama.chat.return_value = fake_ollama_resp
            with patch.object(mod_llm, "_chat_deepseek_con_retry", side_effect=RuntimeError("DeepSeek caído")), \
                 patch.object(mod_llm, "OLLAMA_DISPONIBLE", True), \
                 patch.object(mod_llm, "ollama", fake_ollama, create=True):
                res = mod_llm.chat_con_ia([{"role": "user", "content": "hola"}], max_tokens=128)

            assert res["modelo_usado"] == f"ollama:{mod_llm.MODEL_NAME}"
            assert f"ollama:{mod_llm.MODEL_NAME}" in res["cambio_modelo"]
            assert mod_llm.get_usar_deepseek() is False
        finally:
            mod_llm.set_usar_deepseek(estado_original)






