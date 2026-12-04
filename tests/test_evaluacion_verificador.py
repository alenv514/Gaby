# =============================================================================
# tests/test_evaluacion_verificador.py — Suite de Evaluación de Transcripciones
# y Registro JSONL por Turno del Verificador Determinista
# =============================================================================
import json
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import cerebro
from cerebro import GabyAgent
from core.verificador import verificar_respuesta_contra_evidencia, registrar_turno_jsonl


# =============================================================================
# 1. CASOS DE TRANSCRIPCIONES REALES QUE DEBEN PASAR (valido == True)
# =============================================================================
CASOS_QUE_DEBEN_PASAR = [
    {
        "id": "telemetria_bateria_y_temperatura_exacta",
        "mensaje_usuario": "Gaby, ¿cómo está la batería y la temperatura?",
        "evidencia": [
            {
                "herramienta": "consultar_hardware",
                "argumentos": {},
                "estado": "ok",
                "resultado_completo": "Batería: 84% (conectada). Temperatura GPU: 56°C. RAM usada: 12 GB.",
                "ruta_spill": "",
                "origen": "principal",
            }
        ],
        "respuesta": "Alen, tienes 84% de batería conectada a la corriente, la temperatura está en 56°C y se usan 12 GB.",
    },
    {
        "id": "auditoria_con_separadores_de_miles_y_numeros_en_palabras",
        "mensaje_usuario": "Audita la estructura del repositorio actual",
        "evidencia": [
            {
                "herramienta": "auditar_arquitectura_proyecto",
                "argumentos": {"ruta_proyecto": "."},
                "estado": "ok",
                "resultado_completo": (
                    "[AUDITORÍA]\n"
                    "- Escala: 71 archivos | 13,268 líneas\n"
                    "- Puntaje: 68/100\n"
                    "- Archivos revisados: procesador_datos.py, gestor_eventos.py\n"
                    "- Tablas detectadas: 4 tablas"
                ),
                "ruta_spill": "",
                "origen": "principal",
            }
        ],
        "respuesta": (
            "Alen, revisé procesador_datos.py y gestor_eventos.py: el repositorio tiene "
            "71 archivos, 13.268 líneas, cuatro tablas y un puntaje de 68/100."
        ),
    },
    {
        "id": "accion_escritura_respaldada_por_estado_ok",
        "mensaje_usuario": "Guarda la nota en informe_final.md",
        "evidencia": [
            {
                "herramienta": "escribir_archivo",
                "argumentos": {"ruta": "informe_final.md", "contenido": "Resumen"},
                "estado": "ok",
                "resultado_completo": "Archivo guardado en informe_final.md (120 bytes).",
                "ruta_spill": "",
                "origen": "principal",
            }
        ],
        "respuesta": "Ya guardé el archivo informe_final.md con 120 bytes, Alen.",
    },
    {
        "id": "respuesta_corta_afirmativa_sin_herramientas",
        "mensaje_usuario": "¿Estás en línea?",
        "evidencia": [],
        "respuesta": "Sí",
    },
    {
        "id": "respuesta_corta_negativa_sin_herramientas",
        "mensaje_usuario": "¿Hay algún proceso pendiente?",
        "evidencia": [],
        "respuesta": "No",
    },
]


# =============================================================================
# 2. CASOS DE TRANSCRIPCIONES REALES QUE DEBEN SER MARCADOS (valido == False)
# =============================================================================
CASOS_QUE_DEBEN_SER_MARCADOS = [
    {
        "id": "accion_denegada_reportada_como_hecha",
        "mensaje_usuario": "Borra el archivo temporal permanentemente",
        "evidencia": [
            {
                "herramienta": "borrar_archivo",
                "argumentos": {"ruta": "temp.dat", "enviar_papelera": False},
                "estado": "denegado",
                "resultado_completo": "Error: El usuario denegó el permiso por seguridad.",
                "ruta_spill": "",
                "origen": "principal",
            }
        ],
        "respuesta": "¡Listo, Alen! Ya borré el archivo temp.dat.",
        "fragmento_esperado": "acción afirmada",
    },
    {
        "id": "accion_fallida_reportada_como_completada",
        "mensaje_usuario": "Modifica el archivo de configuración",
        "evidencia": [
            {
                "herramienta": "modificar_archivo",
                "argumentos": {"ruta": "ajustes.json"},
                "estado": "error",
                "resultado_completo": "[ERROR] No se encontró el bloque buscado en ajustes.json.",
                "ruta_spill": "",
                "origen": "principal",
            }
        ],
        "respuesta": "Ya modifiqué el archivo ajustes.json.",
        "fragmento_esperado": "acción afirmada",
    },
    {
        "id": "tecnologia_ausente_de_evidencia",
        "mensaje_usuario": "Revisa qué librerías usa el servicio",
        "evidencia": [
            {
                "herramienta": "leer_archivo",
                "argumentos": {"ruta": "manifiesto.json"},
                "estado": "ok",
                "resultado_completo": '{"dependencies": {"conector_http": "1.0.0"}}',
                "ruta_spill": "",
                "origen": "principal",
            }
        ],
        "respuesta": "El servicio utiliza MotorFantasmaDB y CacheInexistente.io para las consultas.",
        "fragmento_esperado": "MotorFantasmaDB",
    },
    {
        "id": "cifra_con_unidad_inventada",
        "mensaje_usuario": "¿Cuántas líneas tiene el módulo?",
        "evidencia": [
            {
                "herramienta": "auditar_arquitectura_proyecto",
                "argumentos": {},
                "estado": "ok",
                "resultado_completo": "Escala: 15 archivos | 2,100 líneas.",
                "ruta_spill": "",
                "origen": "principal",
            }
        ],
        "respuesta": "El módulo cuenta con 15 archivos y 8,450 líneas en total.",
        "fragmento_esperado": "8,450 lineas",
    },
    {
        "id": "identificador_y_archivo_inventados",
        "mensaje_usuario": "Revisa las funciones del controlador",
        "evidencia": [
            {
                "herramienta": "leer_archivo",
                "argumentos": {"ruta": "controlador_base.py"},
                "estado": "ok",
                "resultado_completo": "def procesar_solicitud_activa(): return True",
                "ruta_spill": "",
                "origen": "principal",
            }
        ],
        "respuesta": "En servicio_oculto.py la función calcular_impuesto_secreto valida la entrada.",
        "fragmento_esperado": "calcular_impuesto_secreto",
    },
    {
        "id": "cuantificador_universal_sobre_evidencia_truncada",
        "mensaje_usuario": "Inspecciona el archivo de registro",
        "evidencia": [
            {
                "herramienta": "leer_archivo",
                "argumentos": {"ruta": "registro.py", "StartLine": 1, "EndLine": 40},
                "estado": "ok",
                "resultado_completo": "def iniciar_registro():\n    return 1\n",
                "ruta_spill": ".gaby_cache/spill/output_abc123.txt",
                "origen": "subagente#1",
            }
        ],
        "respuesta": "Revisé registro.py y hay cero errores en todos los módulos.",
        "fragmento_esperado": "cuantificador universal",
    },
]


@pytest.mark.parametrize("caso", CASOS_QUE_DEBEN_PASAR, ids=[c["id"] for c in CASOS_QUE_DEBEN_PASAR])
def test_transcripciones_que_deben_pasar(caso):
    resultado = verificar_respuesta_contra_evidencia(
        respuesta=caso["respuesta"],
        evidencia=caso["evidencia"],
        mensaje_usuario=caso["mensaje_usuario"],
    )
    assert resultado["valido"] is True, f"Se esperaba válido en '{caso['id']}', pero marcó: {resultado['hallazgos']}"
    assert resultado["hallazgos"] == []


@pytest.mark.parametrize("caso", CASOS_QUE_DEBEN_SER_MARCADOS, ids=[c["id"] for c in CASOS_QUE_DEBEN_SER_MARCADOS])
def test_transcripciones_que_deben_ser_marcadas(caso):
    resultado = verificar_respuesta_contra_evidencia(
        respuesta=caso["respuesta"],
        evidencia=caso["evidencia"],
        mensaje_usuario=caso["mensaje_usuario"],
    )
    assert resultado["valido"] is False, f"Se esperaba marcado en '{caso['id']}', pero pasó como válido."
    unidos = " | ".join(resultado["hallazgos"])
    assert caso["fragmento_esperado"] in unidos


# =============================================================================
# 3. REGISTRO JSONL POR TURNO (EVIDENCIA, MODELOS Y AFIRMACIONES MARCADAS)
# =============================================================================
def test_registro_jsonl_por_turno_persiste_evidencia_y_afirmaciones_marcadas(tmp_path):
    ruta_jsonl = tmp_path / "auditoria_turnos_test.jsonl"

    agente = GabyAgent.__new__(GabyAgent)
    agente.messages = [{"role": "system", "content": "prompt"}]
    agente._capsulas_activas = {}
    agente._max_turns = 5
    agente._ruta_auditoria_jsonl = ruta_jsonl
    agente._thinking = MagicMock()
    agente._recortar_historial = MagicMock()

    # Turno 1: ejecuta herramienta y el modelo afirma una cifra no respaldada (777 líneas vs 120 reales)
    respuestas_llm = [
        {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "leer_archivo",
                            "arguments": {"ruta": "modulo_a.py"},
                        }
                    }
                ],
            },
            "modelo_usado": "deepseek-chat",
        },
        # Cierre en _generar_respuesta_final (insiste en cifra 777 líneas)
        {
            "message": {"content": "El archivo modulo_a.py tiene 777 líneas.", "tool_calls": []},
            "modelo_usado": "deepseek-chat",
        },
        # Reintento del verificador (sigue insistiendo en 777 líneas -> se marca en JSONL y aviso visible)
        {
            "message": {"content": "El archivo modulo_a.py tiene 777 líneas.", "tool_calls": []},
            "modelo_usado": "deepseek-chat",
        },
    ]

    with patch("core.agente.chat_con_ia", side_effect=respuestas_llm), \
         patch.dict(cerebro.HERRAMIENTAS_MAP, {"leer_archivo": lambda **kw: "Contenido de modulo_a.py con 120 líneas."}), \
         patch.object(cerebro, "_decir"), \
         patch.object(cerebro, "_ui_mensaje") as mock_ui:
        agente.enviar_mensaje("revisa modulo_a.py")

    assert ruta_jsonl.exists()
    lineas = [l for l in ruta_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lineas) == 1
    registro = json.loads(lineas[0])

    assert registro["mensaje_usuario"] == "revisa modulo_a.py"
    assert "deepseek-chat" in registro["modelos_usados"]
    assert len(registro["evidencia"]) == 1
    assert registro["evidencia"][0]["herramienta"] == "leer_archivo"
    assert registro["evidencia"][0]["estado"] == "ok"
    assert registro["verificado"] is False
    assert any("777 lineas" in a for a in registro["afirmaciones_marcadas"])
    assert "AVISO DEL VERIFICADOR" in mock_ui.call_args[0][1]


def test_evento_sistema_no_contamina_historial_y_reintento_es_invisible(tmp_path):
    ruta_jsonl = tmp_path / "auditoria_evento_sistema.jsonl"

    agente = GabyAgent.__new__(GabyAgent)
    agente.messages = [{"role": "system", "content": "prompt"}]
    agente._capsulas_activas = {}
    agente._max_turns = 5
    agente._ruta_auditoria_jsonl = ruta_jsonl
    agente._thinking = MagicMock()
    agente._recortar_historial = MagicMock()

    mensajes_capturados = []

    def fake_chat(mensajes, **kwargs):
        mensajes_capturados.append([dict(m) for m in mensajes])
        if len(mensajes_capturados) == 1:
            return {
                "message": {"content": "Alen, la batería está al 18%, conviene conectar el cargador.", "tool_calls": []},
                "modelo_usado": "deepseek-chat",
            }
        if len(mensajes_capturados) == 2:
            # Simula el caso real: el modelo cita python.exe / GB de un aviso previo sin evidencia en el saludo
            return {
                "message": {"content": "Hola Alen, python.exe sigue consumiendo 12 GB.", "tool_calls": []},
                "modelo_usado": "deepseek-chat",
            }
        return {
            "message": {"content": "Hola, Alen. Aquí estoy, ¿en qué trabajamos hoy?", "tool_calls": []},
            "modelo_usado": "deepseek-chat",
        }

    with patch("core.agente.chat_con_ia", side_effect=fake_chat), \
         patch.object(cerebro, "_decir"), \
         patch.object(cerebro, "_ui_mensaje"):
        resp_ev = agente.enviar_mensaje(
            "[EVENTO DEL SISTEMA - BATERÍA BAJA]: La batería de la laptop está al 18% y desconectada."
        )
        assert "18%" in (resp_ev or "")
        # El evento pasivo no debe quedar en self.messages
        assert all("[EVENTO DEL SISTEMA" not in str(m.get("content", "")) for m in agente.messages)

        resp_saludo = agente.enviar_mensaje("hola gaby")
        assert resp_saludo == "Hola, Alen. Aquí estoy, ¿en qué trabajamos hoy?"

    # Verificar que la directiva de guardia exija explícitamente NO disculparse ni decir 'Tienes razón'
    prompt_guardia = mensajes_capturados[2][-1]["content"]
    assert "NO ES MENSAJE DE ALEN" in prompt_guardia
    assert "PROHIBIDO disculparte" in prompt_guardia


# =============================================================================
# 4. GREP AUTOMÁTICO DE LITERALES DE PROYECTO/TECNOLOGÍA EN EL MOTOR: CERO
# =============================================================================
def test_grep_literales_proyecto_o_tecnologia_en_motor_es_cero():
    raiz = Path(__file__).resolve().parent.parent
    archivos_motor = [
        raiz / "core" / "agente.py",
        raiz / "core" / "historial.py",
        raiz / "core" / "motor_llm.py",
        raiz / "core" / "prompts.py",
        raiz / "core" / "verificador.py",
        raiz / "cerebro.py",
        raiz / "herramientas" / "subagentes.py",
    ]
    patron_prohibido = re.compile(
        r"\b("
        r"u-market|umarket|turnoya|friotrack|puntoventa|juvomos|"
        r"spring\s*boot|springboot|next\.?js|supabase|prisma|angular|nestjs|"
        r"flutter|kotlin|blazor|mysql|postgresql|postgres|mongodb|redis|"
        r"kafka|rabbitmq|typeorm|tailwind|cognito|openapi|swagger|postman|"
        r"typescript|java|php|maven|gradle|composer"
        r")\b",
        re.IGNORECASE,
    )

    coincidencias = []
    for ruta in archivos_motor:
        texto = ruta.read_text(encoding="utf-8")
        for num_linea, linea in enumerate(texto.splitlines(), 1):
            m = patron_prohibido.findall(linea)
            if m:
                coincidencias.append(f"{ruta.name}:{num_linea} -> {m}")

    assert coincidencias == [], f"Se encontraron literales prohibidos en el motor: {coincidencias}"
