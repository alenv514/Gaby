# =============================================================================

# herramientas/_sistema_terminal_sensores.py — Terminal, Procesos y Sensores

# =============================================================================

import datetime
import os
import platform
import subprocess
from pathlib import Path
from typing import Any, Dict, List

try:
    import psutil
except ImportError:
    psutil = None

# =============================================================================
# 1. EJECUCIÓN INTELIGENTE DE COMANDOS (POWERSHELL / CMD / AUTO)
# =============================================================================
def obtener_entorno_subproceso_limpio() -> Dict[str, str]:
    """Clona os.environ saneando PYTHONHASHSEED inválido heredado de motores ML/TTS en Windows."""
    env = os.environ.copy()
    if "PYTHONHASHSEED" in env:
        seed = str(env.get("PYTHONHASHSEED") or "").strip()
        if seed != "random" and not (seed.isdigit() and 0 <= int(seed) <= 4294967295):
            env.pop("PYTHONHASHSEED", None)
    return env


def ejecutar_powershell(script: str, timeout_segundos: int = 25) -> str:
    """
    [Nivel 2 — Modifica sistema / Terminal]
    Ejecuta un script o comando en Windows PowerShell nativo con codificación UTF-8.
    Ideal para tareas avanzadas de administración, servicios, procesos, red y objetos de Windows.
    """
    if platform.system().lower() != "windows":
        return "Error: PowerShell solo está disponible nativamente en Windows."

    try:
        # Forzar salida en UTF-8 para evitar errores de tildes o caracteres especiales
        script_utf8 = (
            f"[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            f"$OutputEncoding = [System.Text.Encoding]::UTF8; "
            f"{script}"
        )
        proceso = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                script_utf8,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_segundos,
            env=obtener_entorno_subproceso_limpio(),
        )

        stdout = proceso.stdout.strip()
        stderr = proceso.stderr.strip()

        if proceso.returncode == 0:
            return f"✅ Salida de PowerShell:\n{stdout}" if stdout else "✅ Ejecutado exitosamente (sin salida)."
        else:
            return f"❌ Error en PowerShell (Código {proceso.returncode}):\n{stderr or stdout}"

    except subprocess.TimeoutExpired:
        return f"⏱️ Error: El script de PowerShell superó el tiempo límite de {timeout_segundos} segundos."
    except Exception as e:
        return f"❌ Excepción al ejecutar en PowerShell: {str(e)}"


def ejecutar_cmd(comando: str, timeout_segundos: int = 20) -> str:
    """
    [Nivel 2 — Modifica sistema / Terminal]
    Ejecuta un comando en la consola tradicional de CMD (Símbolo del sistema).
    Ideal para comandos clásicos simples, batch files (.bat) o ejecutables directos.
    """
    try:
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
        stdout = resultado.stdout.strip()
        stderr = resultado.stderr.strip()

        if resultado.returncode == 0:
            return f"✅ Salida de CMD:\n{stdout}" if stdout else "✅ Ejecutado exitosamente en CMD."
        else:
            return f"❌ Error en CMD (Código {resultado.returncode}):\n{stderr or stdout}"
    except subprocess.TimeoutExpired:
        return f"⏱️ Error: El comando de CMD superó el tiempo límite de {timeout_segundos} segundos."
    except Exception as e:
        return f"❌ Excepción en CMD: {str(e)}"


def ejecutar_comando_sistema(comando: str, shell: str = "auto") -> str:
    """
    [Nivel 2 — Modifica sistema / Terminal]
    Enrutador inteligente de terminal: decide si ejecutar en PowerShell o CMD
    según la sintaxis del comando o la preferencia especificada.
    """
    shell_mode = shell.lower().strip()
    if shell_mode in ("powershell", "ps", "pwsh"):
        return ejecutar_powershell(comando)
    elif shell_mode in ("cmd", "batch", "dos"):
        return ejecutar_cmd(comando)

    # Modo AUTO: detectar si el comando contiene patrones de PowerShell
    patrones_ps = [
        "|", "$", "get-", "set-", "select-", "where-", "start-", "stop-",
        "new-", "remove-", "test-path", "invoke-", "format-", "out-",
        "write-", "clear-", "foreach", "% {", "? {"
    ]
    es_powershell = any(p in comando.lower() for p in patrones_ps)

    if es_powershell and platform.system().lower() == "windows":
        return ejecutar_powershell(comando)
    else:
        return ejecutar_cmd(comando)



# =============================================================================
# 4. GESTIÓN DE PROCESOS DEL SISTEMA
# =============================================================================
def gestionar_proceso(accion: str, objetivo: str = "", limite: int = 10) -> str:
    """
    [Nivel 0 / Nivel 2 — Lectura o cierre de proceso]
    Permite ver, buscar o cerrar procesos en ejecución en la laptop.
    Acciones disponibles:
    - 'listar': muestra los procesos que más memoria o CPU están consumiendo.
    - 'buscar': busca procesos por nombre o PID (ej: 'chrome', 'python', 'spotify').
    - 'terminar' o 'cerrar': cierra un proceso por nombre o PID.
    """
    if psutil is None:
        return "Error: psutil no está instalado. Ejecuta: pip install psutil"

    acc = accion.strip().lower()

    # 1. LISTAR PROCESOS ACTIVOS
    if acc in ("listar", "top"):
        procs = []
        for p in psutil.process_iter(["pid", "name", "memory_percent", "cpu_percent"]):
            try:
                procs.append(p.info)
            except Exception:
                pass

        procs.sort(key=lambda x: x.get("memory_percent") or 0.0, reverse=True)
        lineas = [f"💻 Procesos con mayor consumo de memoria (Top {limite}):"]
        for p in procs[:limite]:
            lineas.append(f"- PID {p['pid']}: {p['name']} (RAM: {p.get('memory_percent', 0.0):.1f}%)")
        return "\n".join(lineas)

    # 2. BUSCAR PROCESO
    elif acc in ("buscar", "find"):
        if not objetivo:
            return "Error: Especifica el nombre del proceso a buscar."
        obj_lower = objetivo.lower()
        encontrados = []
        for p in psutil.process_iter(["pid", "name", "memory_percent"]):
            try:
                if obj_lower in p.info["name"].lower():
                    encontrados.append(p.info)
            except Exception:
                pass

        if not encontrados:
            return f"No se encontraron procesos activos que coincidan con '{objetivo}'."

        lineas = [f"🔍 Se encontraron {len(encontrados)} proceso(s) para '{objetivo}':"]
        for p in encontrados[:limite]:
            lineas.append(f"- PID {p['pid']}: {p['name']} (RAM: {p.get('memory_percent', 0.0):.1f}%)")
        return "\n".join(lineas)

    # 3. TERMINAR / CERRAR PROCESO
    elif acc in ("terminar", "cerrar", "matar", "kill"):
        if not objetivo:
            return "Error: Especifica el PID o nombre del proceso a terminar."

        cerrados = 0
        # Por PID numérico
        if objetivo.isdigit():
            pid = int(objetivo)
            try:
                proc = psutil.Process(pid)
                proc_nombre = proc.name()
                proc.terminate()
                return f"✅ Proceso '{proc_nombre}' (PID {pid}) terminado exitosamente."
            except psutil.NoSuchProcess:
                return f"⚠️ No existe ningún proceso con PID {pid}."
            except Exception as e:
                return f"❌ Error al terminar proceso {pid}: {e}"

        # Por nombre de proceso
        obj_lower = objetivo.lower()
        for p in psutil.process_iter(["pid", "name"]):
            try:
                if obj_lower == p.info["name"].lower() or obj_lower in p.info["name"].lower():
                    proc = psutil.Process(p.info["pid"])
                    proc.terminate()
                    cerrados += 1
            except Exception:
                pass

        if cerrados > 0:
            return f"✅ Se cerraron {cerrados} instancia(s) del proceso '{objetivo}'."
        else:
            return f"⚠️ No se encontró ningún proceso activo llamado '{objetivo}'."

    else:
        return f"Acción desconocida '{accion}'. Usa 'listar', 'buscar' o 'terminar'."



# =============================================================================
# 6. DIAGNÓSTICO Y SENSORES DEL SISTEMA
# =============================================================================
def estado_sistema() -> str:
    """[Nivel 0 — Solo lectura] Devuelve el estado del sistema (CPU, RAM, Disco)."""
    try:
        cpu = psutil.cpu_percent(interval=0.5) if psutil else 0.0
        mem = psutil.virtual_memory() if psutil else None
        ruta_disco = "C:\\" if platform.system().lower() == "windows" else "/"
        disco = psutil.disk_usage(ruta_disco) if psutil else None

        if not psutil:
            return "Error: psutil no está disponible."

        estado = (
            f"💻 Estado del Sistema:\n"
            f"- CPU: {cpu}%\n"
            f"- RAM Libre: {mem.available / (1024**3):.1f} GB ({mem.percent}% en uso)\n"
            f"- Disco Libre ({ruta_disco}): {disco.free / (1024**3):.1f} GB ({disco.percent}% en uso)"
        )
        return estado
    except Exception as e:
        return f"Error al obtener el estado del sistema: {e}"


def leer_portapapeles() -> str:
    """[Nivel 0 — Solo lectura] Lee el texto actual del portapapeles."""
    try:
        import pyperclip
        texto = pyperclip.paste()
        if texto:
            return f"Contenido del portapapeles:\n\n{texto}"
        return "El portapapeles está vacío o no contiene texto."
    except ImportError:
        return "Error: Falta el paquete pyperclip. Ejecuta: pip install pyperclip"
    except Exception as e:
        return f"Error al leer el portapapeles: {e}"


def tomar_captura_pantalla() -> str:
    """[Nivel 1 — Reversible / Cotidiano] Toma una captura de pantalla y la guarda en el escritorio."""
    try:
        import pyautogui
        escritorio = os.path.join(str(Path.home()), "Desktop")
        if not os.path.exists(escritorio):
            escritorio = os.path.join(str(Path.home()), "Escritorio")

        nombre_archivo = f"captura_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        ruta = os.path.join(escritorio, nombre_archivo)

        captura = pyautogui.screenshot()
        captura.save(ruta)
        return f"📸 Captura de pantalla tomada y guardada en:\n{ruta}"
    except ImportError:
        return "Error: Falta pyautogui o Pillow. Ejecuta: pip install pyautogui Pillow"
    except Exception as e:
        return f"Error al tomar captura de pantalla: {e}"


def ver_camara(pregunta: str = "Describe lo que ves en detalle.") -> str:
    """
    [Nivel 0 — Solo lectura]
    Captura un frame de la cámara web, lo codifica en base64 y devuelve
    un marcador especial que cerebro.py detecta para inyectarlo como imagen
    en el mensaje a DeepSeek Vision.
    """
    try:
        import cv2
        import base64

        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            return "Error: No se pudo acceder a la cámara. Verifica que esté conectada y no esté en uso."

        for _ in range(5):
            cap.read()

        ok, frame = cap.read()
        cap.release()

        if not ok or frame is None:
            return "Error: No se pudo capturar el frame de la cámara."

        _, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        imagen_b64 = base64.b64encode(buffer).decode("utf-8")
        return f"__IMAGEN_CAMARA__:{imagen_b64}__FIN_IMAGEN__"

    except ImportError:
        return "Error: Falta el paquete opencv-python. Ejecuta: pip install opencv-python"
    except Exception as e:
        return f"Error al acceder a la cámara: {e}"
