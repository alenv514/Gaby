# =============================================================================
# core/historial.py  -  Gestión, Saneamiento y Persistencia del Historial de Gaby
# =============================================================================
import os
import json
import hashlib
import logging
from pathlib import Path
from typing import List, Dict, Any

_LOGGER = logging.getLogger("gaby.historial")
_REGISTRO_MODIFICACIONES_HISTORIAL: List[str] = []


def _registrar_modificacion_secuencia(motivo: str) -> None:
    """Registra cuándo y por qué _sanear_secuencia_mensajes modifica la secuencia del historial."""
    mensaje_log = f"[Historial] Secuencia modificada: {motivo}"
    _REGISTRO_MODIFICACIONES_HISTORIAL.append(mensaje_log)
    if len(_REGISTRO_MODIFICACIONES_HISTORIAL) > 200:
        del _REGISTRO_MODIFICACIONES_HISTORIAL[:-200]
    _LOGGER.warning(mensaje_log)
    print(f"  ⚠️ {mensaje_log}")

# Ruta del archivo de historial persistente (en la raíz del proyecto)
_RAIZ_PROYECTO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HISTORIAL_PATH = os.path.join(_RAIZ_PROYECTO, "historial.json")
_SPILL_DIR = Path(_RAIZ_PROYECTO) / ".gaby_cache" / "spill"

# Límite de caracteres que puede tener el resultado de una herramienta antes de truncarse
_MAX_TOOL_RESULT_CHARS = 12_000


def _guardar_spill_resultado(texto_completo: str) -> str:
    """
    Vuelca el resultado íntegro de una herramienta grande en .gaby_cache/spill/
    para que nunca se pierda información y Gaby pueda leer secciones intermedias si lo necesita.
    """
    try:
        _SPILL_DIR.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(texto_completo.encode("utf-8", errors="replace")).hexdigest()[:10]
        ruta_spill = _SPILL_DIR / f"output_{digest}.txt"
        ruta_spill.write_text(texto_completo[:2_000_000], encoding="utf-8", errors="replace")
        # Mantener solo los últimos 15 archivos spill para no crecer indefinidamente
        archivos = sorted(_SPILL_DIR.glob("output_*.txt"), key=lambda p: p.stat().st_mtime)
        if len(archivos) > 15:
            for viejo in archivos[:-15]:
                try:
                    viejo.unlink()
                except Exception:
                    pass
        return str(ruta_spill)
    except Exception:
        return ""


def _truncar_resultado_con_spill(texto: str) -> tuple[str, str]:
    """
    Trunca el resultado de una herramienta usando la estrategia 40% Head / 60% Tail + Spill
    y devuelve (texto_truncado, ruta_spill).
    """
    if not isinstance(texto, str) or len(texto) <= _MAX_TOOL_RESULT_CHARS:
        return texto, ""

    head_chars = int(_MAX_TOOL_RESULT_CHARS * 0.40)  # 4,800 chars
    tail_chars = _MAX_TOOL_RESULT_CHARS - head_chars  # 7,200 chars
    omitidos = len(texto) - _MAX_TOOL_RESULT_CHARS
    ruta_spill = _guardar_spill_resultado(texto)

    nota_spill = f" El texto completo fue guardado en '{ruta_spill}' (puedes usar leer_archivo si necesitas el tramo central)." if ruta_spill else ""
    aviso_central = (
        f"\n\n... [⚠️ RESULTADO TRUNCADO (40% Inicio / 60% Final): se omitieron {omitidos:,} caracteres "
        f"de un total de {len(texto):,}.{nota_spill}] ...\n\n"
    )
    return texto[:head_chars] + aviso_central + texto[-tail_chars:], ruta_spill


def _truncar_resultado(texto: str) -> str:
    """
    Trunca el resultado de una herramienta usando la estrategia Hermes (40% Head / 60% Tail + Spill):
    - Conserva el 40% inicial (encabezados y contexto de arranque).
    - Conserva el 60% final (donde siempre aparecen los tracebacks de error y conclusiones).
    - Guarda el texto íntegro en .gaby_cache/spill/ e informa la ruta exacta.
    """
    return _truncar_resultado_con_spill(texto)[0]


def _sanear_secuencia_mensajes(mensajes: list) -> list:
    """Garantiza que la secuencia de mensajes cumpla estrictamente la especificación OpenAI/DeepSeek:
    - Todo mensaje assistant con tool_calls debe ir inmediatamente seguido por sus mensajes tool.
    - Todo mensaje tool debe ir inmediatamente tras el assistant con tool_calls que lo solicitó.
    - Si un assistant con tool_calls quedó incompleto (sin tools), se limpia el campo tool_calls.
      Si el siguiente mensaje ya es un assistant (la respuesta final), se omite el invocador huérfano.
    - Se descartan mensajes tool huérfanos que provocarían error HTTP 400.
    - Preserva el system prompt inicial y el orden cronológico intacto.
    """
    if not mensajes:
        return []

    sanados = []
    i = 0
    n = len(mensajes)
    while i < n:
        msg = mensajes[i]
        role = msg.get("role")

        if role == "assistant" and msg.get("tool_calls"):
            num_calls = len(msg["tool_calls"])
            j = i + 1
            tools_seguidos = 0
            while j < n and mensajes[j].get("role") == "tool" and tools_seguidos < num_calls:
                tools_seguidos += 1
                j += 1

            if tools_seguidos == num_calls and num_calls > 0:
                # Secuencia válida: agregar el assistant y todos sus tools correspondientes
                sanados.append(dict(msg))
                for k in range(i + 1, j):
                    sanados.append(dict(mensajes[k]))
                i = j
                continue
            else:
                nombres_tc = [
                    tc.get("function", {}).get("name", "desconocida")
                    for tc in (msg.get("tool_calls") or [])
                    if isinstance(tc, dict)
                ]
                if j < n and mensajes[j].get("role") == "assistant":
                    _registrar_modificacion_secuencia(
                        f"índice {i}: descartado invocador assistant con tool_calls incompleto ({tools_seguidos}/{num_calls} para {nombres_tc}) seguido de otro assistant."
                    )
                    i = j
                    continue
                else:
                    content = str(msg.get("content", "") or "").strip()
                    es_json_tool = content.startswith("{") and "name" in content
                    if content and not es_json_tool:
                        msg_limpio = dict(msg)
                        msg_limpio.pop("tool_calls", None)
                        sanados.append(msg_limpio)
                        _registrar_modificacion_secuencia(
                            f"índice {i}: retirado tool_calls incompleto ({tools_seguidos}/{num_calls} para {nombres_tc}); se conservó contenido textual original."
                        )
                    else:
                        _registrar_modificacion_secuencia(
                            f"índice {i}: descartado assistant con tool_calls incompleto ({tools_seguidos}/{num_calls} para {nombres_tc}) sin contenido textual propio."
                        )
                    i = j
                    continue

        elif role == "tool":
            # Mensaje tool huérfano sin llamada previa: descartar para evitar Bad Request 400
            _registrar_modificacion_secuencia(
                f"índice {i}: descartado mensaje role='tool' huérfano sin tool_calls previo."
            )
            i += 1
            continue
        else:
            sanados.append(dict(msg))
            i += 1

    return sanados


def _convertir_mensajes_para_deepseek(mensajes: list) -> list:
    """
    Convierte el historial de mensajes al formato que acepta la API de DeepSeek.
    Añade tool_call_ids correlativos y sanea el historial si está corrupto.
    """
    mensajes_limpios = _sanear_secuencia_mensajes(mensajes)
    resultado = []
    expected_tool_call_ids = []

    for m in mensajes_limpios:
        role = m.get("role", "")
        content = m.get("content", "") or ""

        if role == "assistant" and m.get("tool_calls"):
            tool_calls_convertidos = []
            for i, tc in enumerate(m["tool_calls"]):
                call_id = f"call_{len(resultado)}_{i}"
                expected_tool_call_ids.append(call_id)
                args = tc["function"]["arguments"]
                args_str = json.dumps(args, ensure_ascii=False) if isinstance(args, dict) else str(args)

                tool_calls_convertidos.append({
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": tc["function"]["name"],
                        "arguments": args_str
                    }
                })
            resultado.append({
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls_convertidos
            })
        elif role == "tool":
            if expected_tool_call_ids:
                tool_call_id = expected_tool_call_ids.pop(0)
            else:
                continue
            resultado.append({
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": str(content)
            })
        else:
            resultado.append({"role": role, "content": content})

    return resultado


def guardar_historial(mensajes: list) -> list:
    """Guarda el historial en historial.json de forma atómica para persistirlo entre sesiones."""
    try:
        from herramientas.persistencia import guardar_json_atomico
        mensajes_sanos = _sanear_secuencia_mensajes(mensajes)
        mensajes_a_guardar = []
        for m in mensajes_sanos:
            # Se guardan user, assistant y tool para que el historial API-compatible esté completo
            if m.get("role") in ("user", "assistant", "tool"):
                m_copy = dict(m)
                if not isinstance(m_copy.get("content"), str):
                    m_copy["content"] = str(m_copy.get("content", ""))
                mensajes_a_guardar.append(m_copy)

        guardar_json_atomico(_HISTORIAL_PATH, mensajes_a_guardar, crear_backup=True)
        print(f"💾 [Memoria] Historial guardado de forma atómica ({len(mensajes_a_guardar)} mensajes).")
        return mensajes_sanos
    except Exception as e:
        print(f"⚠️  [Memoria] No se pudo guardar el historial: {e}")
        return mensajes


def cargar_historial() -> list:
    """Carga el historial de la sesión anterior de forma segura con soporte para autorecuperación.
    Trunca automáticamente mensajes muy grandes (ej: resultados de archivos enormes)
    y sanea secuencias rotas de sesiones pasadas para evitar errores 400.
    """
    try:
        from herramientas.persistencia import cargar_json_seguro
        mensajes = cargar_json_seguro(_HISTORIAL_PATH, default=[], restaurar_desde_backup=True)
        if mensajes and isinstance(mensajes, list):
            # Truncar contenido excesivo heredado de sesiones anteriores
            for m in mensajes:
                if isinstance(m.get("content"), str) and len(m["content"]) > _MAX_TOOL_RESULT_CHARS:
                    m["content"] = m["content"][:_MAX_TOOL_RESULT_CHARS] + "\n[...TRUNCADO AL CARGAR...]"
            mensajes_sanos = _sanear_secuencia_mensajes(mensajes)
            print(f"📂 [Memoria] Sesión anterior restaurada y saneada ({len(mensajes_sanos)} mensajes).")
            return mensajes_sanos
    except Exception as e:
        print(f"⚠️  [Memoria] No se pudo cargar el historial: {e}")
    return []


def recortar_historial(mensajes: list, max_turns: int) -> list:
    """
    Poda el historial de mensajes para evitar saturar el contexto del modelo.
    Conserva los últimos max_turns turnos completos (user + assistant/tool).
    """
    if max_turns <= 0:
        return _sanear_secuencia_mensajes(mensajes)

    system_msg = None
    mensajes_a_procesar = mensajes
    if mensajes and mensajes[0].get("role") == "system":
        system_msg = mensajes[0]
        mensajes_a_procesar = mensajes[1:]

    turnos = 0
    corte = 0
    for i in range(len(mensajes_a_procesar) - 1, -1, -1):
        if mensajes_a_procesar[i].get("role") == "user":
            turnos += 1
            if turnos == max_turns:
                corte = i
            elif turnos > max_turns:
                break

    if turnos > max_turns:
        mensajes_descartados = mensajes_a_procesar[:corte]
        try:
            from herramientas.memoria import archivar_mensajes_en_fts
            archivar_mensajes_en_fts(mensajes_descartados)
        except Exception:
            pass
        recortados = mensajes_a_procesar[corte:]
        res = ([system_msg] if system_msg else []) + recortados
        res = _sanear_secuencia_mensajes(res)
        eliminados = len(mensajes_a_procesar) - len(recortados)
        if eliminados > 0:
            print(f"  [Memoria] Se archivaron en FTS5 y purgaron {eliminados} mensajes antiguos. "
                  f"Historial activo: {len(res)} mensajes.")
        return res
    else:
        return _sanear_secuencia_mensajes(mensajes)


def limpiar_historial_disco() -> None:
    """Elimina el archivo de historial persistente si existe."""
    if os.path.exists(_HISTORIAL_PATH):
        try:
            os.remove(_HISTORIAL_PATH)
        except Exception:
            pass
