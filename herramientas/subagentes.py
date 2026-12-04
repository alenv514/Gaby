# =============================================================================
# herramientas/subagentes.py  —  Subagentes en Paralelo con Contexto Aislado
# =============================================================================
# Inspirado en tools/delegate_tool.py de Hermes Agent (Nous Research).
# Permite a Gaby dividir investigaciones o auditorías complejas en hasta 4
# subagentes paralelos (máximo 3 hilos concurrentes) con contexto limpio y
# acceso exclusivo a herramientas seguras de lectura/análisis (Nivel 0).
# =============================================================================
import concurrent.futures
import json
import threading
import time
from typing import Dict, Any, List, Tuple

from core.historial import _truncar_resultado, _guardar_spill_resultado

_ULTIMA_EVIDENCIA_SUBAGENTES: List[Dict[str, Any]] = []
_EVIDENCIA_LOCK = threading.Lock()


def obtener_ultima_evidencia_subagentes() -> List[Dict[str, Any]]:
    """Devuelve la evidencia estructurada recolectada en la última ejecución de delegar_subtareas."""
    with _EVIDENCIA_LOCK:
        return list(_ULTIMA_EVIDENCIA_SUBAGENTES)

# Herramientas que un subagente hijo TIENE PROHIBIDO invocar (evita recursión y mutaciones destructivas)
_HERRAMIENTAS_BLOQUEADAS_SUBAGENTE = frozenset({
    "delegar_subtareas",
    "borrar_archivo",
    "escribir_archivo",
    "modificar_archivo",
    "deshacer_cambio_archivo",
    "mover_o_renombrar_archivo",
    "comprimir_o_descomprimir",
    "ejecutar_powershell",
    "ejecutar_cmd",
    "ejecutar_comando_sistema",
    "gestionar_proceso",
    "suspender_equipo",
    "bloquear_sesion",
    "apagar_monitores",
    "materializar_proyecto_scaffolding",
    "preparar_rama_trabajo",
    "commitear_unidad_trabajo",
    "crear_pull_request_github",
    "subir_cambios_github",
    "crear_repositorio_github",
    "clonar_repositorio_github",
})

# Herramientas de lectura/inspección que los subagentes pueden utilizar de forma segura
_HERRAMIENTAS_PERMITIDAS_SUBAGENTE = frozenset({
    "leer_archivo",
    "listar_carpeta",
    "buscar_archivos",
    "buscar_texto_en_archivos",
    "obtener_arbol_directorios",
    "generar_grafo_archivo",
    "auditar_arquitectura_proyecto",
    "auditar_esquema_sql",
    "auditar_contrato_api",
    "revisar_cambios_git",
    "diagnosticar_error_codigo",
    "estado_git_proyectos",
    "verificar_sintaxis_y_linter",
    "leer_habilidad",
    "listar_habilidades",
    "buscar_conversaciones_pasadas",
    "buscar_en_internet",
    "consultar_wikipedia",
    "consultar_noticias",
    "leer_pagina_web",
    "consultar_hardware",
    "consultar_temperatura",
    "consultar_bateria",
    "estado_sistema",
})

_MAX_HILOS_PARALELOS = 3
_MAX_PASOS_SUBAGENTE = 3
_MAX_RESUMEN_CHARS = 1500


def _obtener_catalogo_seguro_subagente() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Devuelve el mapa y esquemas filtrados exclusivamente a herramientas seguras de lectura."""
    import herramientas
    mapa_completo = herramientas.HERRAMIENTAS_MAP
    schemas_completos = herramientas.DEFINICION_HERRAMIENTAS

    mapa_seguro = {
        k: fn for k, fn in mapa_completo.items()
        if k in _HERRAMIENTAS_PERMITIDAS_SUBAGENTE and k not in _HERRAMIENTAS_BLOQUEADAS_SUBAGENTE
    }
    schemas_seguros = [
        s for s in schemas_completos
        if s.get("function", {}).get("name") in mapa_seguro
    ]
    return mapa_seguro, schemas_seguros


def _ejecutar_un_subagente(
    indice: int,
    objetivo: str,
    contexto_compartido: str = "",
) -> Dict[str, Any]:
    """
    Ejecuta un subagente aislado con su propio historial efímero en memoria.
    Nunca modifica el historial principal de Gaby ni ejecuta comandos destructivos.
    """
    from core.motor_llm import chat_con_ia

    t0 = time.time()
    mapa_seguro, schemas_seguros = _obtener_catalogo_seguro_subagente()
    herramientas_usadas: List[str] = []
    evidencia_llamadas: List[Dict[str, Any]] = []

    system_subagente = (
        "Eres un Subagente Especialista de Investigación de Gaby. "
        "Tu único propósito es resolver la subtarea asignada usando tus herramientas de lectura/análisis. "
        "Por cada dato o hallazgo que reportes, DEBES citar obligatoriamente el archivo y la línea exacta (`archivo:línea`). "
        "No saludes ni uses relleno conversacional; entrega directamente los datos citando su origen en las herramientas."
    )
    user_prompt = f"SUBTAREA #{indice}: {objetivo.strip()}"
    if contexto_compartido and contexto_compartido.strip():
        user_prompt += f"\n\nCONTEXTO COMPARTIDO:\n{contexto_compartido.strip()}"

    mensajes: List[Dict[str, Any]] = [
        {"role": "system", "content": system_subagente},
        {"role": "user", "content": user_prompt},
    ]

    try:
        respuesta_final = ""
        for _paso in range(1, _MAX_PASOS_SUBAGENTE + 1):
            resp = chat_con_ia(
                mensajes=mensajes,
                tools=schemas_seguros,
                max_tokens=1024,
                usar_reasoner=False,
            )
            msg = resp.get("message", {})
            content = str(msg.get("content", "") or "").strip()
            tool_calls = msg.get("tool_calls", []) or []

            if not tool_calls:
                respuesta_final = content
                break

            mensajes.append({
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls,
            })

            for tc in tool_calls:
                fn_name = tc.get("function", {}).get("name", "")
                fn_args = tc.get("function", {}).get("arguments", {})
                if isinstance(fn_args, str):
                    try:
                        fn_args = json.loads(fn_args)
                    except Exception:
                        fn_args = {}

                if fn_name in _HERRAMIENTAS_BLOQUEADAS_SUBAGENTE or fn_name not in mapa_seguro:
                    estado_call = "denegado"
                    res_tool = f"Error: La herramienta '{fn_name}' no está permitida en un subagente de solo lectura."
                else:
                    try:
                        herramientas_usadas.append(fn_name)
                        res_raw = mapa_seguro[fn_name](**(fn_args if isinstance(fn_args, dict) else {}))
                        res_tool = str(res_raw)
                        if res_tool.strip().startswith(("❌", "[ERROR]", "Error:", "Error al ejecutar", "[BLOQUEADO]")):
                            estado_call = "error"
                        else:
                            estado_call = "ok"
                    except Exception as e_tool:
                        estado_call = "error"
                        res_tool = f"Error al ejecutar '{fn_name}': {e_tool}"

                ruta_res = _guardar_spill_resultado(res_tool)
                evidencia_llamadas.append({
                    "herramienta": fn_name,
                    "argumentos": fn_args if isinstance(fn_args, dict) else {},
                    "estado": estado_call,
                    "resultado_completo": res_tool,
                    "resultado_crudo": res_tool,
                    "ruta_resultado": ruta_res,
                    "ruta_spill": ruta_res,
                    "origen": f"subagente#{indice}",
                })

                mensajes.append({
                    "role": "tool",
                    "content": _truncar_resultado(res_tool),
                })

        if not respuesta_final:
            # Síntesis de cierre sin tools si agotó los pasos de herramientas
            mensajes.append({
                "role": "user",
                "content": "Sintetiza en un párrafo claro los datos obtenidos arriba citando archivo y línea (`archivo:línea`).",
            })
            cierre = chat_con_ia(
                mensajes=mensajes,
                tools=None,
                max_tokens=600,
                usar_reasoner=False,
            )
            respuesta_final = str(cierre.get("message", {}).get("content", "") or "").strip()

        if len(respuesta_final) > _MAX_RESUMEN_CHARS:
            respuesta_final = respuesta_final[:_MAX_RESUMEN_CHARS] + "..."

        duracion = round(time.time() - t0, 2)
        return {
            "indice": indice,
            "objetivo": objetivo.strip(),
            "estado": "completado",
            "herramientas_usadas": herramientas_usadas,
            "evidencia": evidencia_llamadas,
            "duracion_s": duracion,
            "resumen": respuesta_final,
        }
    except Exception as e:
        duracion = round(time.time() - t0, 2)
        return {
            "indice": indice,
            "objetivo": objetivo.strip(),
            "estado": "error",
            "herramientas_usadas": herramientas_usadas,
            "evidencia": evidencia_llamadas,
            "duracion_s": duracion,
            "resumen": f"No se pudo completar la subtarea: {e}",
        }


def delegar_subtareas(
    tareas: List[str],
    contexto_compartido: str = "",
) -> str:
    """
    [Nivel 0 — Solo lectura / Investigación en paralelo]
    Lanza de 1 a 4 subagentes aislados en paralelo (ThreadPoolExecutor) para investigar,
    inspeccionar archivos, auditar código o buscar información simultáneamente sin saturar
    el contexto principal de Gaby. Devuelve el informe consolidado de todos los subagentes.
    """
    if isinstance(tareas, str):
        try:
            parsed = json.loads(tareas)
            tareas = parsed if isinstance(parsed, list) else [tareas]
        except Exception:
            tareas = [t.strip() for t in tareas.split(";") if t.strip()]

    if not isinstance(tareas, list) or not tareas:
        return "❌ Error: Debes proporcionar una lista con al menos 1 subtarea en 'tareas'."

    tareas_limpias = [str(t).strip() for t in tareas if str(t).strip()][:4]
    if not tareas_limpias:
        return "❌ Error: Las subtareas proporcionadas están vacías."

    t_inicio = time.time()
    max_workers = min(_MAX_HILOS_PARALELOS, len(tareas_limpias))
    resultados: List[Dict[str, Any]] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futuros = {
            pool.submit(_ejecutar_un_subagente, idx, obj, contexto_compartido): idx
            for idx, obj in enumerate(tareas_limpias, 1)
        }
        for fut in concurrent.futures.as_completed(futuros):
            try:
                resultados.append(fut.result())
            except Exception as exc:
                idx_err = futuros[fut]
                resultados.append({
                    "indice": idx_err,
                    "objetivo": tareas_limpias[idx_err - 1],
                    "estado": "error",
                    "herramientas_usadas": [],
                    "duracion_s": 0.0,
                    "resumen": f"Excepción en hilo del subagente: {exc}",
                })

    resultados.sort(key=lambda r: r["indice"])
    duracion_total = round(time.time() - t_inicio, 2)

    with _EVIDENCIA_LOCK:
        _ULTIMA_EVIDENCIA_SUBAGENTES.clear()
        for r in resultados:
            for ev in r.get("evidencia", []) or []:
                _ULTIMA_EVIDENCIA_SUBAGENTES.append(dict(ev))

    lineas = [
        f"🐝 [Enjambre de Subagentes de Gaby — {len(resultados)} subtarea(s) ejecutadas en paralelo en {duracion_total}s]:\n"
    ]
    for r in resultados:
        icono = "✅" if r["estado"] == "completado" else "❌"
        tools_str = ", ".join(r["herramientas_usadas"]) if r["herramientas_usadas"] else "ninguna"
        evidencias_r = r.get("evidencia", []) or []
        if evidencias_r:
            lineas_ev = []
            for ev in evidencias_r:
                args_json = json.dumps(ev.get("argumentos", {}), ensure_ascii=False)
                ruta_res = ev.get("ruta_resultado") or ev.get("ruta_spill") or "en_memoria"
                lineas_ev.append(
                    f"  * `{ev.get('herramienta')}` | args: `{args_json}` | estado: `{ev.get('estado')}` | ruta_resultado: `{ruta_res}`"
                )
            bloque_evidencia = "\n".join(lineas_ev)
        else:
            bloque_evidencia = "  * (sin llamadas a herramientas)"

        lineas.append(
            f"### {icono} Subagente #{r['indice']}: {r['objetivo']}\n"
            f"- **Herramientas usadas:** `{tools_str}` ({r['duracion_s']}s)\n"
            f"- **Evidencia estructurada de herramientas:**\n{bloque_evidencia}\n"
            f"- **Resumen (no verificado):**\n[RESUMEN NO VERIFICADO]: {r['resumen']}\n"
        )

    return "\n".join(lineas)


TOOLS_MAP: Dict[str, Any] = {
    "delegar_subtareas": delegar_subtareas,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "delegar_subtareas",
            "description": (
                "[Nivel 0 — Solo lectura] Lanza entre 1 y 4 subagentes en paralelo con contexto aislado para investigar, "
                "inspeccionar múltiples archivos/carpetas, generar grafos o buscar en internet al mismo tiempo "
                "sin llenar la memoria de la conversación principal. Devuelve el resumen consolidado de cada subagente."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "tareas": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Lista de 1 a 4 objetivos específicos e independientes para cada subagente. "
                            "Ej: ['Revisar el árbol de la carpeta herramientas', 'Inspeccionar la configuración del proyecto']."
                        ),
                    },
                    "contexto_compartido": {
                        "type": "string",
                        "description": "Contexto o ruta base opcional que todos los subagentes deben conocer.",
                    },
                },
                "required": ["tareas"],
            },
        },
    }
]
