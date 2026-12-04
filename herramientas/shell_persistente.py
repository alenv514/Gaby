# =============================================================================
# herramientas/shell_persistente.py  —  Procesos de Larga Duración para Gaby
# =============================================================================
# Extiende ejecutar_comando_sistema() con capacidad para:
#   - Lanzar procesos en background y mantenerlos vivos (compilaciones, servidores, etc.)
#   - Leer su output en tiempo real
#   - Matar procesos por nombre
#   - Listar todos los procesos Gaby-managed
# =============================================================================
import subprocess
import threading
import time
import os
import platform
import atexit
import queue as _queue_module
from typing import Dict, Any, List, Optional
from collections import deque

# ── Registro global de procesos activos ──────────────────────────────────────
# { nombre: { "proceso": Popen, "output": deque(maxlen=200), "hilo": Thread } }
_PROCESOS: Dict[str, Dict[str, Any]] = {}
_LOCK = threading.Lock()
_MAX_LINEAS_OUTPUT = 200  # Líneas máximas en el buffer circular


def _terminar_arbol_proceso(proceso: subprocess.Popen) -> None:
    """Termina el proceso y todos sus subprocesos hijos (evita procesos huérfanos en Windows)."""
    if proceso.poll() is not None:
        return
    try:
        if platform.system().lower() == "windows":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proceso.pid)],
                capture_output=True,
                timeout=5,
            )
        else:
            proceso.terminate()
            try:
                proceso.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proceso.kill()
    except Exception:
        try:
            proceso.kill()
        except Exception:
            pass


def _limpiar_procesos_al_salir() -> None:
    """Hook atexit: garantiza que ningún proceso en background quede huérfano al cerrar Gaby."""
    with _LOCK:
        infos = list(_PROCESOS.values())
        _PROCESOS.clear()
    for info in infos:
        proc = info.get("proceso")
        if proc is not None:
            _terminar_arbol_proceso(proc)


atexit.register(_limpiar_procesos_al_salir)


# =============================================================================
# Captura de output en hilo separado
# =============================================================================
def _capturar_output(nombre: str, proceso: subprocess.Popen, buffer: deque) -> None:
    """Hilo daemon que lee el stdout del proceso y lo guarda en el buffer circular."""
    try:
        for linea in iter(proceso.stdout.readline, ""):
            if linea:
                timestamp = time.strftime("%H:%M:%S")
                buffer.append(f"[{timestamp}] {linea.rstrip()}")
        # El proceso terminó
        buffer.append(f"[{time.strftime('%H:%M:%S')}] === Proceso '{nombre}' terminó ===")
    except Exception as e:
        buffer.append(f"[ERROR] Hilo de captura falló: {e}")


# =============================================================================
# Herramientas públicas
# =============================================================================
def lanzar_proceso_background(nombre: str, comando: str) -> str:
    """
    [Nivel 2 — Modifica sistema / Terminal]
    Lanza un comando en background con un nombre identificador.
    El output queda disponible para leer con leer_output_proceso().

    Útil para: npm run dev, python servidor.py, compilaciones largas,
               monitoreo de logs, pytest en background, etc.
    """
    with _LOCK:
        if nombre in _PROCESOS:
            proc_info = _PROCESOS[nombre]
            if proc_info["proceso"].poll() is None:
                return (
                    f"Ya existe un proceso activo con nombre '{nombre}' "
                    f"(PID {proc_info['proceso'].pid}). "
                    f"Usa detener_proceso('{nombre}') primero o elige otro nombre."
                )
            else:
                # El proceso anterior terminó — limpiar
                del _PROCESOS[nombre]

    try:
        from herramientas._sistema_terminal_sensores import obtener_entorno_subproceso_limpio
        buffer: deque = deque(maxlen=_MAX_LINEAS_OUTPUT)
        proceso = subprocess.Popen(
            comando,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=obtener_entorno_subproceso_limpio(),
        )
        hilo = threading.Thread(
            target=_capturar_output,
            args=(nombre, proceso, buffer),
            daemon=True,
            name=f"Gaby-Shell-{nombre}"
        )
        hilo.start()

        with _LOCK:
            _PROCESOS[nombre] = {
                "proceso": proceso,
                "output": buffer,
                "hilo": hilo,
                "comando": comando,
                "inicio": time.strftime("%Y-%m-%d %H:%M:%S"),
            }

        time.sleep(0.3)  # Esperar un poco para capturar errores inmediatos
        estado = "en ejecucion" if proceso.poll() is None else f"terminó (code {proceso.returncode})"
        return (
            f"Proceso '{nombre}' iniciado. PID: {proceso.pid}. Estado: {estado}.\n"
            f"Comando: {comando}\n"
            f"Usa leer_output_proceso('{nombre}') para ver el output."
        )
    except Exception as e:
        return f"Error al lanzar proceso '{nombre}': {e}"


def leer_output_proceso(nombre: str, ultimas_lineas: int = 30) -> str:
    """
    [Nivel 0 — Solo lectura]
    Lee las últimas N líneas del output de un proceso en background.
    Útil para monitorear compilaciones, logs de servidor, etc.
    """
    with _LOCK:
        if nombre not in _PROCESOS:
            procesos_activos = list(_PROCESOS.keys())
            if procesos_activos:
                return (
                    f"No hay proceso con nombre '{nombre}'. "
                    f"Procesos activos: {', '.join(procesos_activos)}"
                )
            return f"No hay ningún proceso activo. Usa lanzar_proceso_background() para iniciar uno."

        info = _PROCESOS[nombre]
        buffer = info["output"]
        proceso = info["proceso"]

    estado = "ejecutando" if proceso.poll() is None else f"terminado (code {proceso.returncode})"
    lineas = list(buffer)[-ultimas_lineas:]

    if not lineas:
        return f"Proceso '{nombre}' ({estado}) — sin output todavía."

    output = "\n".join(lineas)
    return (
        f"Proceso '{nombre}' — Estado: {estado}\n"
        f"Iniciado: {info['inicio']}\n"
        f"Últimas {len(lineas)} líneas:\n"
        f"{'─' * 50}\n"
        f"{output}\n"
        f"{'─' * 50}"
    )


def detener_proceso(nombre: str) -> str:
    """[Nivel 1 — Reversible / Cotidiano] Termina un proceso en background gestionado por Gaby por su nombre."""
    with _LOCK:
        if nombre not in _PROCESOS:
            return f"No existe proceso con nombre '{nombre}'."
        info = _PROCESOS.pop(nombre)

    proceso = info["proceso"]
    if proceso.poll() is not None:
        return f"El proceso '{nombre}' ya había terminado (code {proceso.returncode})."

    try:
        _terminar_arbol_proceso(proceso)
        return f"Proceso '{nombre}' (PID {proceso.pid}) terminado correctamente."
    except Exception as e:
        return f"Error al terminar proceso '{nombre}': {e}"


def listar_procesos_gaby() -> str:
    """[Nivel 0 — Solo lectura] Lista todos los procesos activos gestionados por Gaby."""
    with _LOCK:
        if not _PROCESOS:
            return "No hay procesos activos gestionados por Gaby."

        lineas = ["Procesos activos de Gaby:\n"]
        for nombre, info in _PROCESOS.items():
            proc = info["proceso"]
            estado = "✅ Ejecutando" if proc.poll() is None else f"❌ Terminado (code {proc.returncode})"
            lineas.append(
                f"  [{nombre}]\n"
                f"    PID:     {proc.pid}\n"
                f"    Estado:  {estado}\n"
                f"    Inicio:  {info['inicio']}\n"
                f"    Comando: {info['comando'][:80]}{'...' if len(info['comando']) > 80 else ''}\n"
                f"    Buffer:  {len(info['output'])} líneas acumuladas"
            )
        return "\n".join(lineas)


def ejecutar_y_esperar(comando: str, timeout_segundos: int = 30) -> str:
    """
    [Nivel 2 — Modifica sistema / Terminal]
    Ejecuta un comando y espera su resultado (máx timeout segundos).
    Versión mejorada de ejecutar_comando_sistema con más control.
    """
    try:
        from herramientas._sistema_terminal_sensores import obtener_entorno_subproceso_limpio
        resultado = subprocess.run(
            comando,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_segundos,
            env=obtener_entorno_subproceso_limpio(),
        )
        salida = resultado.stdout.strip()
        errores = resultado.stderr.strip()

        if resultado.returncode == 0:
            return f"✅ Éxito (code 0):\n{salida}" if salida else "✅ Comando ejecutado sin output."
        else:
            respuesta = f"⚠️ Código de salida: {resultado.returncode}\n"
            if salida:
                respuesta += f"Stdout:\n{salida}\n"
            if errores:
                respuesta += f"Stderr:\n{errores}"
            return respuesta
    except subprocess.TimeoutExpired:
        return f"⏱️ Timeout: el comando no terminó en {timeout_segundos} segundos."
    except Exception as e:
        return f"❌ Error al ejecutar: {e}"


# =============================================================================
# Registro de herramientas
# =============================================================================
TOOLS_MAP: Dict[str, Any] = {
    "lanzar_proceso_background": lanzar_proceso_background,
    "leer_output_proceso":       leer_output_proceso,
    "detener_proceso":           detener_proceso,
    "listar_procesos_gaby":      listar_procesos_gaby,
    "ejecutar_y_esperar":        ejecutar_y_esperar,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "lanzar_proceso_background",
            "description": (
                "[Nivel 2 — Modifica sistema / Terminal] Lanza un comando de larga duración en segundo plano con un nombre identificador. "
                "Ideal para servidores de desarrollo (npm run dev), compilaciones largas, monitoreo de logs, "
                "pytest en background, scripts de Python, etc. El output queda disponible con leer_output_proceso()."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {"type": "string", "description": "Nombre único para identificar el proceso (ej: 'servidor', 'compilacion', 'tests')."},
                    "comando": {"type": "string", "description": "Comando completo a ejecutar (ej: 'npm run dev', 'python app.py', 'pytest -v')."}
                },
                "required": ["nombre", "comando"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "leer_output_proceso",
            "description": "[Nivel 0 — Solo lectura] Lee las últimas líneas del output de un proceso en background. Úsalo para ver el progreso de compilaciones, errores de servidores o resultados de tests.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {"type": "string", "description": "Nombre del proceso (el mismo usado en lanzar_proceso_background)."},
                    "ultimas_lineas": {"type": "integer", "description": "Número de líneas a mostrar (por defecto 30)."}
                },
                "required": ["nombre"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "detener_proceso",
            "description": "[Nivel 1 — Reversible / Cotidiano] Termina un proceso en background por su nombre. Envía SIGTERM y si no responde en 5s, fuerza la terminación.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre": {"type": "string", "description": "Nombre del proceso a terminar."}
                },
                "required": ["nombre"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "listar_procesos_gaby",
            "description": "[Nivel 0 — Solo lectura] Lista todos los procesos en background actualmente gestionados por Gaby: nombre, PID, estado y comando.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "ejecutar_y_esperar",
            "description": (
                "[Nivel 2 — Modifica sistema / Terminal] Ejecuta un comando y espera su resultado con un timeout configurable (por defecto 30s). "
                "Versión mejorada de ejecutar_comando_sistema: muestra stdout y stderr por separado, "
                "con encoding UTF-8 y manejo de timeout explícito."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "comando": {"type": "string", "description": "Comando a ejecutar."},
                    "timeout_segundos": {"type": "integer", "description": "Tiempo máximo de espera en segundos (por defecto 30)."}
                },
                "required": ["comando"]
            }
        }
    },
]
