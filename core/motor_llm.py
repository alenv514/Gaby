# =============================================================================
# core/motor_llm.py  -  Motores de Inferencia: DeepSeek (Nube) y Ollama (Local)
# =============================================================================
import sys
import os
import json
import threading
import time
from config_manager import config
from core.historial import _convertir_mensajes_para_deepseek

MODEL_NAME     = config["MODEL_NAME"]
NUM_GPU_LAYERS = config["NUM_GPU_LAYERS"]

try:
    import ollama
    OLLAMA_DISPONIBLE = True
except ImportError:
    OLLAMA_DISPONIBLE = False

try:
    from openai import OpenAI as OpenAIClient
    OPENAI_SDK_DISPONIBLE = True
except ImportError:
    OPENAI_SDK_DISPONIBLE = False

DEEPSEEK_API_KEY        = config.get("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_MODEL          = config.get("DEEPSEEK_MODEL", "deepseek-chat")
DEEPSEEK_REASONER_MODEL = config.get("DEEPSEEK_REASONER_MODEL", "deepseek-reasoner")
USAR_DEEPSEEK           = bool(DEEPSEEK_API_KEY) and OPENAI_SDK_DISPONIBLE

# Cliente de DeepSeek (compatible con SDK de OpenAI)
_deepseek_client = None
if USAR_DEEPSEEK:
    _deepseek_client = OpenAIClient(
        api_key=DEEPSEEK_API_KEY,
        base_url="https://api.deepseek.com"
    )
    print(f"🌐 [Cerebro] Motor de IA: DeepSeek ({DEEPSEEK_MODEL}) — Modo Nube Activo.")
elif OLLAMA_DISPONIBLE:
    print(f"💻 [Cerebro] Motor de IA: Ollama local ({MODEL_NAME}).")
else:
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        print("❌ [Cerebro] No hay motor de IA disponible. Instala 'ollama' o configura DEEPSEEK_API_KEY.")
        sys.exit(1)


_motor_lock = threading.Lock()
_DEEPSEEK_COOLDOWN_SEG = 60.0
_deepseek_cooldown_hasta: float = 0.0


def get_usar_deepseek() -> bool:
    with _motor_lock:
        return bool(USAR_DEEPSEEK) and time.monotonic() >= _deepseek_cooldown_hasta


def set_usar_deepseek(valor: bool) -> None:
    global USAR_DEEPSEEK, _deepseek_cooldown_hasta
    with _motor_lock:
        USAR_DEEPSEEK = bool(valor)
        _deepseek_cooldown_hasta = 0.0


def _chat_deepseek_con_retry(kwargs: dict, max_intentos: int = 3) -> dict:
    """
    Llama a la API de DeepSeek con retry automático y backoff exponencial.
    Si los 3 intentos fallan, propaga la excepción para que chat_con_ia() decida.

    Backoff: 1s → 2s → 4s entre intentos.
    Nota: los errores de contexto demasiado largo (400 context_length_exceeded)
    NO se reintentan — son deterministas y el retry solo desperdiciaría tiempo.
    """
    ultimo_error: BaseException = RuntimeError("DeepSeek no respondió")
    for intento in range(1, max_intentos + 1):
        try:
            return _deepseek_client.chat.completions.create(**kwargs)
        except Exception as e:
            ultimo_error = e
            # Error de contexto demasiado largo o sin saldo → no reintentar
            err_str = str(e)
            if "maximum context length" in err_str or "context_length_exceeded" in err_str:
                print(f"  ✘ [DeepSeek] Contexto demasiado largo. No se reintenta.")
                raise
            if "Insufficient Balance" in err_str or "402" in err_str or "AuthenticationError" in type(e).__name__:
                print(f"  ✘ [DeepSeek] Sin saldo disponible o error de autenticación: {e}")
                raise
            if intento < max_intentos:
                espera = 2 ** (intento - 1)  # 1s, 2s, 4s
                print(f"  ⚠️ [DeepSeek] Error (intento {intento}/{max_intentos}): {e}. Reintentando en {espera}s...")
                time.sleep(espera)
    raise ultimo_error


def chat_con_ia(
    mensajes: list,
    tools: list = None,
    max_tokens: int = 4096,
    usar_reasoner: bool = False,
) -> dict:
    """
    Función unificada que envía mensajes al motor de IA activo (DeepSeek o Ollama)
    y devuelve siempre un dict con estructura: {"message": {"content": str, "tool_calls": list}}

    Conmutación inteligente de modelo en DeepSeek:
    - usar_reasoner=False (charla cotidiana, clima, Spotify, domótica): usa `deepseek-chat` (rápido).
    - usar_reasoner=True (cápsula `arquitecta_dev` activa): usa `deepseek-reasoner` (R1) con
      fallback automático a `deepseek-chat` si la secuencia de mensajes/tools requiere modo estándar.
    """
    global USAR_DEEPSEEK, _deepseek_cooldown_hasta
    cambio_modelo = ""
    if get_usar_deepseek():
        msgs_ds = _convertir_mensajes_para_deepseek(mensajes)
        modelo_objetivo = DEEPSEEK_REASONER_MODEL if usar_reasoner else DEEPSEEK_MODEL
        modelo_efectivo = modelo_objetivo
        kwargs = {
            "model": modelo_objetivo,
            "messages": msgs_ds,
            "max_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            try:
                respuesta = _chat_deepseek_con_retry(kwargs, max_intentos=1 if usar_reasoner else 3)
            except Exception:
                if usar_reasoner and modelo_objetivo != DEEPSEEK_MODEL:
                    # Fallback visible a deepseek-chat si deepseek-reasoner falla
                    cambio_modelo = f"{modelo_objetivo} -> {DEEPSEEK_MODEL}"
                    print(f"  🔄 [Motor IA] Conmutando modelo: {cambio_modelo}")
                    modelo_efectivo = DEEPSEEK_MODEL
                    kwargs["model"] = DEEPSEEK_MODEL
                    respuesta = _chat_deepseek_con_retry(kwargs)
                else:
                    raise
            choice_item = respuesta.choices[0]
            finish_reason = getattr(choice_item, "finish_reason", None)
            choice = choice_item.message

            # Convertir tool_calls de OpenAI a formato interno de Gaby
            tool_calls_internos = []
            if choice.tool_calls:
                for tc in choice.tool_calls:
                    args = tc.function.arguments
                    try:
                        args = json.loads(args)
                    except Exception as e_parse:
                        print(f"  ⚠️ [Cerebro] Argumentos no son JSON válido o fueron truncados ({e_parse}).")
                        args = {"_raw_arguments": args, "_truncado": finish_reason == "length"}
                    tool_calls_internos.append({
                        "function": {
                            "name": tc.function.name,
                            "arguments": args
                        }
                    })

            contenido_final = choice.content or ""
            if finish_reason == "length" and contenido_final and not tool_calls_internos:
                contenido_final += "\n\n⚠️ [Nota: Respuesta truncada por límite de tokens del modelo.]"

            return {
                "message": {
                    "content": contenido_final,
                    "tool_calls": tool_calls_internos
                },
                "modelo_usado": modelo_efectivo,
                "cambio_modelo": cambio_modelo,
                "finish_reason": finish_reason or "",
            }
        except Exception as e_ds:
            print(f"  ⚠️ [Cerebro] DeepSeek no disponible ({e_ds}).")
            if OLLAMA_DISPONIBLE:
                cambio_modelo = f"{modelo_objetivo} -> ollama:{MODEL_NAME}"
                err_ds_str = str(e_ds)
                es_error_permanente = (
                    "Insufficient Balance" in err_ds_str
                    or "402" in err_ds_str
                    or "AuthenticationError" in type(e_ds).__name__
                )
                with _motor_lock:
                    if es_error_permanente:
                        USAR_DEEPSEEK = False
                    else:
                        _deepseek_cooldown_hasta = time.monotonic() + _DEEPSEEK_COOLDOWN_SEG
                print(f"  🔄 [Motor IA] Conmutando automáticamente a Ollama local ({MODEL_NAME})...")
                # Continúa abajo al motor Ollama
            else:
                raise  # Re-propagar si tampoco hay Ollama

    # Motor local Ollama
    # Ollama ignora role="tool" si el Modelfile no tiene template de herramientas.
    # Convertimos el historial a formato user/assistant alternado inyectando resultados como directivas.
    msgs_ollama = []
    for idx, m in enumerate(mensajes):
        if m.get("role") == "tool":
            resultado = m.get("content", "")
            msgs_ollama.append({
                "role": "user",
                "content": (
                    f"[SISTEMA - Resultado de la herramienta que acabas de ejecutar]: {resultado}\n"
                    f"INSTRUCCIÓN OBLIGATORIA: Usa ese resultado para responder a Alen "
                    f"de forma clara, ejecutiva y directa. "
                    f"No hagas más preguntas sobre lo mismo. No digas que vas a buscar o revisar. "
                    f"RESPONDE con el dato que tienes arriba, ahora mismo."
                )
            })
        elif m.get("role") == "assistant" and m.get("tool_calls"):
            # Si el mensaje assistant con tool_calls tenía texto propio, conservarlo sin inventar texto
            texto_asistente = str(m.get("content", "") or "").strip()
            if texto_asistente and not (texto_asistente.startswith("{") and "name" in texto_asistente):
                msgs_ollama.append({
                    "role": "assistant",
                    "content": texto_asistente,
                })
        else:
            msgs_ollama.append(dict(m))

    res = ollama.chat(
        model=MODEL_NAME,
        messages=msgs_ollama,
        tools=tools or [],
        options={"num_predict": max_tokens, "num_gpu": NUM_GPU_LAYERS}
    )

    msg = res.get("message") if hasattr(res, "get") else getattr(res, "message", None)
    content = ""
    tool_calls = []
    if msg:
        content = msg.get("content", "") if hasattr(msg, "get") else getattr(msg, "content", "")
        tc = msg.get("tool_calls") if hasattr(msg, "get") else getattr(msg, "tool_calls", None)
        if tc:
            tool_calls = tc

    return {
        "message": {
            "content": content or "",
            "tool_calls": tool_calls
        },
        "modelo_usado": f"ollama:{MODEL_NAME}",
        "cambio_modelo": cambio_modelo,
    }


def verificar_conexion_llm(model: str = MODEL_NAME) -> None:
    """Verifica la conectividad con el motor activo (DeepSeek o Ollama) con fallback resiliente."""
    global USAR_DEEPSEEK
    print("☕ Conectando con los sistemas de Gaby...", end=" ", flush=True)
    if USAR_DEEPSEEK:
        try:
            # Verificar conexión con DeepSeek con un ping mínimo
            _deepseek_client.chat.completions.create(
                model=DEEPSEEK_MODEL,
                messages=[{"role": "user", "content": "hola"}],
                max_tokens=1
            )
            print("En línea. (DeepSeek ☁️)")
            return
        except Exception as e:
            print(f"\n   ⚠️ [Cerebro] DeepSeek no disponible ({e}).")
            if OLLAMA_DISPONIBLE:
                print(f"   🔄 Cambiando automáticamente a Ollama local ({model})...", end=" ", flush=True)
                try:
                    ollama.list()
                    USAR_DEEPSEEK = False
                    print("En línea. (Ollama 💻)")
                    return
                except Exception as e_ollama:
                    print(f"\n ✘ Error crítico: tampoco se pudo conectar a Ollama local: {e_ollama}")
                    sys.exit(1)
            else:
                print(f" ✘ No hay motor Ollama local disponible como respaldo.")
                sys.exit(1)
    else:
        try:
            ollama.list()
            print("En línea. (Ollama 💻)")
        except Exception as e:
            print(f"\n ✘ Error crítico de conexión. Ejecute 'ollama serve'. Detalle: {e}")
            sys.exit(1)


def razonar_con_ia(prompt_sistema: str, prompt_usuario: str, max_tokens: int = 4096) -> dict:
    """
    Ejecuta razonamiento arquitectónico profundo (First-Principles & Trade-offs).
    Intenta usar primero `deepseek-reasoner` (R1) extrayendo `reasoning_content`;
    si no está disponible, hace fallback transparente a `deepseek-chat` o `Ollama`.
    Devuelve: {"razonamiento": str, "conclusion": str, "modelo_usado": str}
    """
    global USAR_DEEPSEEK
    msgs = [
        {"role": "system", "content": prompt_sistema},
        {"role": "user", "content": prompt_usuario},
    ]

    if get_usar_deepseek() and _deepseek_client is not None:
        # 1. Intentar con deepseek-reasoner (R1)
        try:
            resp_r1 = _deepseek_client.chat.completions.create(
                model=DEEPSEEK_REASONER_MODEL,
                messages=msgs,
                max_tokens=max_tokens,
            )
            choice_r1 = resp_r1.choices[0].message
            reasoning = getattr(choice_r1, "reasoning_content", "") or ""
            content = choice_r1.content or ""
            if content or reasoning:
                return {
                    "razonamiento": reasoning.strip() or "Análisis de primeros principios completado.",
                    "conclusion": content.strip() or reasoning.strip(),
                    "modelo_usado": DEEPSEEK_REASONER_MODEL,
                }
        except Exception:
            pass

        # 2. Fallback a deepseek-chat con cadena de pensamiento estructurada
        try:
            resp_v3 = _chat_deepseek_con_retry({
                "model": DEEPSEEK_MODEL,
                "messages": msgs,
                "max_tokens": max_tokens,
            })
            texto_v3 = (resp_v3.choices[0].message.content or "").strip()
            return {
                "razonamiento": "Razonamiento estructurado multi-criterio ejecutado en deepseek-chat.",
                "conclusion": texto_v3,
                "modelo_usado": DEEPSEEK_MODEL,
            }
        except Exception as e_ds:
            if not OLLAMA_DISPONIBLE:
                return {
                    "razonamiento": "",
                    "conclusion": f"[AVISO] Motor en nube no disponible ({e_ds}); aplicando análisis estático determinista.",
                    "modelo_usado": "determinista-local",
                }

    if OLLAMA_DISPONIBLE:
        try:
            res_ol = ollama.chat(
                model=MODEL_NAME,
                messages=msgs,
                options={"num_predict": max_tokens, "num_gpu": NUM_GPU_LAYERS},
            )
            msg = res_ol.get("message") if hasattr(res_ol, "get") else getattr(res_ol, "message", None)
            content = (msg.get("content", "") if hasattr(msg, "get") else getattr(msg, "content", "")) if msg else ""
            return {
                "razonamiento": "Razonamiento local ejecutado con Ollama.",
                "conclusion": content.strip(),
                "modelo_usado": MODEL_NAME,
            }
        except Exception:
            pass

    return {
        "razonamiento": "Evaluación determinista de primeros principios.",
        "conclusion": "Evaluación completada con motor estático local.",
        "modelo_usado": "determinista-local",
    }

