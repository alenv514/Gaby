# =============================================================================
# herramientas/network_monitor.py  —  Monitor de Red para Gaby
# =============================================================================
# Responde preguntas como:
#   - "¿Por qué va lento internet?"
#   - "¿Qué proceso usa más ancho de banda?"
#   - "¿Cuánto descargué hoy?"
#   - "¿Mi conexión está bien?"
# Usa psutil (ya instalado en el proyecto).
# =============================================================================
import time
import platform
import re
import subprocess
from typing import Dict, Any, List

try:
    import psutil
    _PSUTIL_OK = True
except ImportError:
    _PSUTIL_OK = False


# =============================================================================
# Helpers internos
# =============================================================================
def _bytes_a_legible(bytes_val: float) -> str:
    """Convierte bytes a representación humana (KB, MB, GB)."""
    for unidad in ["B", "KB", "MB", "GB", "TB"]:
        if abs(bytes_val) < 1024.0:
            return f"{bytes_val:.1f} {unidad}"
        bytes_val /= 1024.0
    return f"{bytes_val:.1f} PB"


def _velocidad_instantanea(interfaz: str = None, intervalo: float = 1.0) -> Dict[str, float]:
    """
    Mide la velocidad de red actual tomando dos muestras con `intervalo` segundos entre ellas.
    Devuelve bytes/segundo de descarga y subida.
    """
    if not _PSUTIL_OK:
        return {"descarga": 0, "subida": 0}

    muestra1 = psutil.net_io_counters(pernic=True) if interfaz else psutil.net_io_counters()
    time.sleep(intervalo)
    muestra2 = psutil.net_io_counters(pernic=True) if interfaz else psutil.net_io_counters()

    if interfaz:
        m1 = muestra1.get(interfaz)
        m2 = muestra2.get(interfaz)
        if not m1 or not m2:
            return {"descarga": 0, "subida": 0}
        return {
            "descarga": (m2.bytes_recv - m1.bytes_recv) / intervalo,
            "subida":   (m2.bytes_sent - m1.bytes_sent) / intervalo,
        }
    else:
        return {
            "descarga": (muestra2.bytes_recv - muestra1.bytes_recv) / intervalo,
            "subida":   (muestra2.bytes_sent - muestra1.bytes_sent) / intervalo,
        }


# =============================================================================
# Herramientas públicas
# =============================================================================
def ver_velocidad_red() -> str:
    """
    [Nivel 0 — Solo lectura]
    Mide la velocidad de descarga y subida actuales de la red en tiempo real.
    Tarda ~1 segundo en tomar las dos muestras necesarias.
    """
    if not _PSUTIL_OK:
        return "Error: psutil no está instalado. Ejecuta: pip install psutil"

    try:
        vel = _velocidad_instantanea(intervalo=1.0)
        descarga = vel["descarga"]
        subida   = vel["subida"]

        # Clasificación subjetiva de la velocidad
        if descarga > 10 * 1024 * 1024:  # > 10 MB/s
            estado = "Excelente"
        elif descarga > 1 * 1024 * 1024:  # > 1 MB/s
            estado = "Buena"
        elif descarga > 100 * 1024:  # > 100 KB/s
            estado = "Normal"
        elif descarga > 0:
            estado = "Lenta"
        else:
            estado = "Sin actividad"

        # Totales acumulados de la sesión
        totales = psutil.net_io_counters()

        return (
            f"Estado de la red ({estado}):\n"
            f"  Descarga actual : {_bytes_a_legible(descarga)}/s\n"
            f"  Subida actual   : {_bytes_a_legible(subida)}/s\n"
            f"─────────────────────────────\n"
            f"  Total descargado (sesión): {_bytes_a_legible(totales.bytes_recv)}\n"
            f"  Total subido    (sesión): {_bytes_a_legible(totales.bytes_sent)}\n"
            f"  Paquetes recibidos: {totales.packets_recv:,}\n"
            f"  Paquetes enviados : {totales.packets_sent:,}"
        )
    except Exception as e:
        return f"Error al medir velocidad de red: {e}"


def top_procesos_red(top_n: int = 10) -> str:
    """
    [Nivel 0 — Solo lectura]
    Muestra los procesos con más conexiones de red activas.
    Nota: psutil no da ancho de banda por proceso en Windows sin admin,
    pero sí las conexiones activas, que indica quién usa la red.
    """
    if not _PSUTIL_OK:
        return "Error: psutil no está instalado."

    try:
        # Obtener todas las conexiones y agrupar por PID
        conexiones = psutil.net_connections(kind="inet")
        conteo_por_pid: Dict[int, int] = {}
        for conn in conexiones:
            if conn.pid and conn.status == "ESTABLISHED":
                conteo_por_pid[conn.pid] = conteo_por_pid.get(conn.pid, 0) + 1

        if not conteo_por_pid:
            return "No hay conexiones de red activas en este momento."

        # Resolver nombres de proceso
        procesos = []
        for pid, n_conexiones in sorted(conteo_por_pid.items(), key=lambda x: x[1], reverse=True)[:top_n]:
            try:
                proc = psutil.Process(pid)
                nombre = proc.name()
                procesos.append((nombre, pid, n_conexiones))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                procesos.append((f"[PID {pid}]", pid, n_conexiones))

        lineas = [f"Top {len(procesos)} procesos con conexiones de red activas:\n"]
        for i, (nombre, pid, n) in enumerate(procesos, 1):
            barra = "█" * min(n, 20)
            lineas.append(f"  {i:2d}. {nombre:25s} PID:{pid:6d} | {barra} ({n} conexiones)")

        return "\n".join(lineas)
    except Exception as e:
        return f"Error al obtener procesos de red: {e}"


def interfaces_red() -> str:
    """[Nivel 0 — Solo lectura] Lista todas las interfaces de red del sistema con sus IPs y estado."""
    if not _PSUTIL_OK:
        return "Error: psutil no está instalado."

    try:
        interfaces = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        lineas = ["Interfaces de red del sistema:\n"]

        for nombre, direcciones in interfaces.items():
            stat = stats.get(nombre)
            activa = "✅ Activa" if (stat and stat.isup) else "❌ Inactiva"
            velocidad = f" ({stat.speed} Mbps)" if stat and stat.speed > 0 else ""
            lineas.append(f"  {nombre}{velocidad} — {activa}")

            for addr in direcciones:
                familia = str(addr.family).replace("AddressFamily.", "")
                if "INET" in familia and not "INET6" in familia:
                    lineas.append(f"    IPv4: {addr.address}  Máscara: {addr.netmask}")
                elif "INET6" in familia:
                    lineas.append(f"    IPv6: {addr.address}")
                elif "LINK" in familia or "PACKET" in familia:
                    lineas.append(f"    MAC:  {addr.address}")

        return "\n".join(lineas)
    except Exception as e:
        return f"Error al listar interfaces: {e}"


def ping_servidor(host: str = "8.8.8.8", intentos: int = 3) -> str:
    """
    [Nivel 0 — Solo lectura]
    Hace ping a un servidor para verificar la latencia y conectividad.
    Por defecto hace ping a 8.8.8.8 (Google DNS).
    """
    host_limpio = str(host or "").strip() or "8.8.8.8"
    if (
        host_limpio.startswith(("-", "/"))
        or len(host_limpio) > 253
        or not re.fullmatch(r"[A-Za-z0-9._:\-]+", host_limpio)
    ):
        return (
            f"🛑 Host inválido o bloqueado por seguridad ('{host_limpio}'): "
            "no se permiten prefijos de opción ('-' o '/') ni caracteres especiales."
        )

    try:
        intentos_seguros = max(1, min(int(intentos or 3), 10))
        sistema = platform.system().lower()
        if sistema == "windows":
            cmd = ["ping", "-n", str(intentos_seguros), host_limpio]
        else:
            cmd = ["ping", "-c", str(intentos_seguros), host_limpio]

        resultado = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
            errors="replace"
        )
        if resultado.returncode == 0:
            # Extraer la latencia del output
            output = resultado.stdout
            return f"Ping a {host_limpio} — Resultado: Exitoso\n\n{output}"
        else:
            return f"Ping a {host_limpio} falló. ¿Hay conexión a internet?\n{resultado.stderr or resultado.stdout}"
    except subprocess.TimeoutExpired:
        return f"Ping a {host_limpio} tardó demasiado (>15s). La red puede estar muy lenta o inaccesible."
    except Exception as e:
        return f"Error al hacer ping: {e}"


def resumen_red() -> str:
    """
    [Nivel 0 — Solo lectura]
    Resumen completo del estado de la red: velocidad actual, interfaces activas
    y los procesos con más conexiones. Todo en una sola llamada.
    """
    if not _PSUTIL_OK:
        return "Error: psutil no está instalado."

    partes = []

    # 1. Velocidad
    vel = _velocidad_instantanea(intervalo=0.5)
    partes.append(
        f"Velocidad actual:\n"
        f"  Descarga: {_bytes_a_legible(vel['descarga'])}/s\n"
        f"  Subida:   {_bytes_a_legible(vel['subida'])}/s"
    )

    # 2. Interfaz principal activa
    try:
        stats = psutil.net_if_stats()
        interfaces_activas = [n for n, s in stats.items() if s.isup and s.speed > 0]
        if interfaces_activas:
            partes.append(f"Interfaz(es) activa(s): {', '.join(interfaces_activas[:3])}")
    except Exception:
        pass

    # 3. Top 5 procesos
    try:
        conexiones = psutil.net_connections(kind="inet")
        conteo: Dict[int, int] = {}
        for c in conexiones:
            if c.pid and c.status == "ESTABLISHED":
                conteo[c.pid] = conteo.get(c.pid, 0) + 1
        if conteo:
            top5 = sorted(conteo.items(), key=lambda x: x[1], reverse=True)[:5]
            nombres = []
            for pid, n in top5:
                try:
                    nombres.append(f"{psutil.Process(pid).name()} ({n})")
                except Exception:
                    nombres.append(f"PID:{pid} ({n})")
            partes.append(f"Procesos con más conexiones: {', '.join(nombres)}")
    except Exception:
        pass

    return "\n".join(partes) if partes else "No se pudo obtener información de red."


# =============================================================================
# Registro de herramientas
# =============================================================================
TOOLS_MAP: Dict[str, Any] = {
    "ver_velocidad_red":   ver_velocidad_red,
    "top_procesos_red":    top_procesos_red,
    "interfaces_red":      interfaces_red,
    "ping_servidor":       ping_servidor,
    "resumen_red":         resumen_red,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "ver_velocidad_red",
            "description": "[Nivel 0 — Solo lectura] Mide la velocidad de descarga y subida actuales de la red en tiempo real, y muestra los totales descargados/subidos en la sesión.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "top_procesos_red",
            "description": "[Nivel 0 — Solo lectura] Muestra los procesos del sistema con más conexiones de red activas. Útil para saber qué está usando el internet o por qué va lento.",
            "parameters": {
                "type": "object",
                "properties": {
                    "top_n": {"type": "integer", "description": "Número de procesos a mostrar (por defecto 10)."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "interfaces_red",
            "description": "[Nivel 0 — Solo lectura] Lista todas las interfaces de red del sistema (WiFi, Ethernet, loopback) con sus IPs, MACs y estado activo/inactivo.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "ping_servidor",
            "description": "[Nivel 0 — Solo lectura] Hace ping a un servidor para verificar la conectividad y medir la latencia. Por defecto verifica internet con 8.8.8.8 (Google DNS).",
            "parameters": {
                "type": "object",
                "properties": {
                    "host": {"type": "string", "description": "IP o dominio al que hacer ping (por defecto 8.8.8.8)."},
                    "intentos": {"type": "integer", "description": "Número de pings (por defecto 3)."}
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "resumen_red",
            "description": "[Nivel 0 — Solo lectura] Resumen completo del estado de la red: velocidad actual, interfaces activas y top procesos con conexiones. Úsalo cuando Alen pregunte cómo está la red en general.",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
]
