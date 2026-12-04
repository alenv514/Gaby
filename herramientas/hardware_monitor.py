# =============================================================================
# herramientas/hardware_monitor.py - Conciencia Situacional de Hardware para Gaby
# =============================================================================
"""Módulo de monitoreo y telemetría de hardware para Gaby.

Proporciona información en tiempo real sobre batería, cargador, CPU, RAM,
disco y la tarjeta gráfica NVIDIA GeForce RTX 4080 (temperatura, VRAM, watts).
Incluye tanto herramientas de consulta bajo demanda como un guardián en
segundo plano que alerta de forma proactiva si la batería baja o el equipo
se sobrecalienta.
"""

import os
import time
import shutil
import platform
import threading
import subprocess
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

try:
    import psutil
    _PSUTIL_OK = True
except ImportError:
    _PSUTIL_OK = False

# Cola de eventos global para el guardián proactivo (se conecta desde cerebro.py)
_cola_eventos_global: Any = None
_cola_lock = threading.Lock()

# Control del hilo del guardián
_hilo_guardian: Optional[threading.Thread] = None
_evento_detener_guardian = threading.Event()
_guardian_lock = threading.Lock()

# Estado previo y cooldowns para evitar alertas repetitivas
_ESTADO_PREVIO: Dict[str, Any] = {
    "alerta_20_enviada": False,
    "alerta_10_enviada": False,
    "ultimo_estado_plugged": None,
    "ts_ultima_alerta_temp": 0.0,
}
_ESTADO_LOCK = threading.Lock()


# =============================================================================
# FUNCIONES DE TELEMETRÍA INTERNA
# =============================================================================
def _obtener_bateria() -> Optional[Dict[str, Any]]:
    """Obtiene los datos de la batería de la laptop mediante psutil."""
    if not _PSUTIL_OK:
        return None
    try:
        b = psutil.sensors_battery()
        if not b:
            return None
        minutos = round(b.secsleft / 60) if b.secsleft and b.secsleft > 0 else None
        return {
            "porcentaje": int(b.percent),
            "enchufada": bool(b.power_plugged),
            "minutos_restantes": minutos,
        }
    except Exception:
        return None


def _obtener_cpu_ram() -> Dict[str, Any]:
    """Obtiene métricas de uso de CPU y memoria RAM."""
    cpu_pct = 0.0
    cores = os.cpu_count() or 1
    ram_info = {"pct": 0.0, "usada_gb": 0.0, "total_gb": 0.0, "libre_gb": 0.0}

    if _PSUTIL_OK:
        try:
            cpu_pct = float(psutil.cpu_percent(interval=None))
            cores = psutil.cpu_count(logical=True) or cores
            vm = psutil.virtual_memory()
            ram_info = {
                "pct": float(vm.percent),
                "usada_gb": round(vm.used / (1024**3), 1),
                "total_gb": round(vm.total / (1024**3), 1),
                "libre_gb": round(vm.available / (1024**3), 1),
            }
        except Exception:
            pass

    return {
        "cpu_pct": cpu_pct,
        "cores": cores,
        "ram": ram_info,
    }


def _obtener_gpu_nvidia() -> Optional[Dict[str, Any]]:
    """Consulta la telemetría de la GPU NVIDIA mediante nvidia-smi en <50ms."""
    nvsmi = shutil.which("nvidia-smi")
    if not nvsmi:
        # Fallback a ruta estándar de Windows si no está en PATH
        ruta_estandar = r"C:\Windows\System32\nvidia-smi.exe"
        if os.path.exists(ruta_estandar):
            nvsmi = ruta_estandar
        else:
            return None

    try:
        cmd = [
            nvsmi,
            "--query-gpu=name,temperature.gpu,utilization.gpu,memory.total,memory.used,power.draw",
            "--format=csv,noheader,nounits"
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        if res.returncode == 0 and res.stdout.strip():
            partes = [p.strip() for p in res.stdout.strip().split(",")]
            if len(partes) >= 6:
                return {
                    "nombre": partes[0],
                    "temperatura_c": int(partes[1]),
                    "utilizacion_pct": int(partes[2]),
                    "vram_total_mb": int(partes[3]),
                    "vram_usada_mb": int(partes[4]),
                    "potencia_w": float(partes[5]),
                }
    except Exception:
        pass
    return None


def _obtener_disco(ruta: str = "C:\\") -> Dict[str, Any]:
    """Obtiene el espacio libre y usado del disco principal."""
    if not _PSUTIL_OK:
        return {"libre_gb": 0.0, "total_gb": 0.0, "pct": 0.0}
    try:
        ruta_valida = ruta if os.path.exists(ruta) else "C:\\"
        du = psutil.disk_usage(ruta_valida)
        return {
            "libre_gb": round(du.free / (1024**3), 1),
            "total_gb": round(du.total / (1024**3), 1),
            "pct": float(du.percent),
        }
    except Exception:
        return {"libre_gb": 0.0, "total_gb": 0.0, "pct": 0.0}


def _obtener_procesos_pesados(top_n: int = 3) -> List[Dict[str, Any]]:
    """Devuelve los procesos con mayor consumo de memoria y CPU."""
    if not _PSUTIL_OK:
        return []
    procesos = []
    try:
        for p in psutil.process_iter(["name", "memory_percent", "cpu_percent"]):
            try:
                info = p.info
                name = info.get("name") or "Desconocido"
                mem = info.get("memory_percent") or 0.0
                procesos.append({"nombre": name, "mem_pct": round(mem, 1)})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procesos.sort(key=lambda x: x["mem_pct"], reverse=True)
        return procesos[:top_n]
    except Exception:
        return []


# =============================================================================
# HERRAMIENTAS PÚBLICAS BAJO DEMANDA (Nivel 0 — Solo lectura)
# =============================================================================
def consultar_bateria() -> str:
    """[Nivel 0 — Solo lectura] Informa sobre el nivel de batería, si está cargando y tiempo estimado."""
    bat = _obtener_bateria()
    if not bat:
        return "No se detectó batería en este equipo (puede ser una PC de escritorio o el sensor no respondió)."

    pct = bat["porcentaje"]
    enchufada = bat["enchufada"]
    mins = bat["minutos_restantes"]

    lineas = [f"Batería de la Laptop: {pct}%"]

    if enchufada:
        if pct >= 99:
            lineas.append("Estado: Conectada a la corriente y cargada al 100%.")
        else:
            lineas.append("Estado: Cargando (conectada a la corriente).")
    else:
        lineas.append("Estado: En batería (desconectada del cargador).")
        if mins is not None:
            horas = mins // 60
            m_rest = mins % 60
            if horas > 0:
                lineas.append(f"Tiempo estimado restante: aproximadamente {horas} hora(s) y {m_rest} minuto(s).")
            else:
                lineas.append(f"Tiempo estimado restante: aproximadamente {m_rest} minutos.")

        if pct <= 20:
            lineas.append("Advertencia: El nivel de batería está bajo. Te sugiero conectar el cargador pronto.")

    return "\n".join(lineas)


def consultar_temperatura() -> str:
    """[Nivel 0 — Solo lectura] Informa la temperatura de la GPU NVIDIA, carga térmica y estado de ventilación."""
    gpu = _obtener_gpu_nvidia()
    cpu_ram = _obtener_cpu_ram()

    lineas = ["Diagnóstico Térmico del Equipo:"]

    if gpu:
        temp = gpu["temperatura_c"]
        nombre = gpu["nombre"]
        util = gpu["utilizacion_pct"]
        potencia = gpu["potencia_w"]

        # Clasificación térmica
        if temp < 55:
            estado_term = "Fresca y relajada"
        elif temp <= 72:
            estado_term = "Temperatura óptima de operación"
        elif temp <= 82:
            estado_term = "Temperatura de trabajo elevada (dentro de parámetros)"
        else:
            estado_term = "Advertencia: Temperatura muy alta (caliente). Conviene revisar ventilación."

        lineas.append(f"- GPU: {nombre}")
        lineas.append(f"  Temperatura: {temp}°C ({estado_term})")
        lineas.append(f"  Uso gráfico: {util}% | Consumo: {potencia:.1f}W")
    else:
        lineas.append("- GPU: No se detectó GPU NVIDIA dedicada o nvidia-smi no está disponible.")

    lineas.append(f"- CPU: {cpu_ram['cpu_pct']}% de carga general ({cpu_ram['cores']} núcleos).")
    return "\n".join(lineas)


def consultar_hardware() -> str:
    """[Nivel 0 — Solo lectura] Reporte integral estilo JARVIS: CPU, RAM, GPU, Batería y Disco."""
    cpu_ram = _obtener_cpu_ram()
    gpu = _obtener_gpu_nvidia()
    bat = _obtener_bateria()
    disco = _obtener_disco("C:\\")

    lineas = ["Reporte Integral de Hardware (Laptop Predator):"]

    # 1. Batería
    if bat:
        estado_bat = "Cargando / Conectada" if bat["enchufada"] else "En batería (descargando)"
        lineas.append(f"- Batería: {bat['porcentaje']}% ({estado_bat})")
    else:
        lineas.append("- Batería: Conectada a corriente alterna.")

    # 2. CPU y Memoria
    r = cpu_ram["ram"]
    lineas.append(f"- CPU: {cpu_ram['cpu_pct']}% de uso ({cpu_ram['cores']} núcleos lógicos)")
    lineas.append(f"- Memoria RAM: {r['pct']}% en uso ({r['usada_gb']} GB usados de {r['total_gb']} GB, {r['libre_gb']} GB libres)")

    # 3. GPU NVIDIA
    if gpu:
        vram_usada = round(gpu["vram_usada_mb"] / 1024, 1)
        vram_total = round(gpu["vram_total_mb"] / 1024, 1)
        lineas.append(
            f"- Tarjeta Gráfica: {gpu['nombre']} a {gpu['temperatura_c']}°C "
            f"({gpu['utilizacion_pct']}% uso, VRAM: {vram_usada}/{vram_total} GB, {gpu['potencia_w']:.1f}W)"
        )

    # 4. Almacenamiento
    lineas.append(f"- Disco C: {disco['libre_gb']} GB libres de {disco['total_gb']} GB ({disco['pct']}% ocupado)")

    # 5. Si hay estrés (>75% CPU o RAM), listar apps que más consumen
    if cpu_ram["cpu_pct"] >= 75 or r["pct"] >= 80:
        pesados = _obtener_procesos_pesados(3)
        if pesados:
            nombres = ", ".join([f"{p['nombre']} ({p['mem_pct']}% RAM)" for p in pesados])
            lineas.append(f"- Procesos de mayor consumo: {nombres}")

    return "\n".join(lineas)


# =============================================================================
# GUARDIÁN PROACTIVO EN SEGUNDO PLANO
# =============================================================================
def _bucle_guardian(cola_eventos, intervalo_seg: float = 90.0) -> None:
    """Ciclo de monitoreo pasivo en segundo plano para batería crítica y temperatura de GPU."""
    while not _evento_detener_guardian.is_set():
        try:
            ahora = time.time()
            bat = _obtener_bateria()
            gpu = _obtener_gpu_nvidia()

            with _ESTADO_LOCK:
                # 1. Chequeo de Batería
                if bat:
                    pct = bat["porcentaje"]
                    enchufada = bat["enchufada"]
                    prev_plugged = _ESTADO_PREVIO["ultimo_estado_plugged"]

                    # Notificación de cargador reconectado
                    if prev_plugged is False and enchufada is True:
                        if _ESTADO_PREVIO["alerta_20_enviada"] or _ESTADO_PREVIO["alerta_10_enviada"]:
                            cola_eventos.put(
                                "[EVENTO DEL SISTEMA - CARGADOR CONECTADO]: Cargador conectado nuevamente. "
                                "Confirma a Alen en una sola oración breve y ejecutiva que el equipo ya recibe energía."
                            )
                        _ESTADO_PREVIO["alerta_20_enviada"] = False
                        _ESTADO_PREVIO["alerta_10_enviada"] = False

                    _ESTADO_PREVIO["ultimo_estado_plugged"] = enchufada

                    # Batería baja (desconectada)
                    if not enchufada:
                        if pct <= 10 and not _ESTADO_PREVIO["alerta_10_enviada"]:
                            _ESTADO_PREVIO["alerta_10_enviada"] = True
                            cola_eventos.put(
                                f"[EVENTO DEL SISTEMA - BATERÍA CRÍTICA]: La batería de la laptop está al {pct}% "
                                "y está a punto de apagarse. Avisa de inmediato a Alen para conectar el cargador."
                            )
                        elif pct <= 20 and not _ESTADO_PREVIO["alerta_20_enviada"]:
                            _ESTADO_PREVIO["alerta_20_enviada"] = True
                            cola_eventos.put(
                                f"[EVENTO DEL SISTEMA - BATERÍA BAJA]: La batería de la laptop está al {pct}% "
                                "y desconectada. Recuerda brevemente a Alen conectar el cargador."
                            )
                    else:
                        # Si está enchufada y sube de 25%, resetear banderas
                        if pct > 25:
                            _ESTADO_PREVIO["alerta_20_enviada"] = False
                            _ESTADO_PREVIO["alerta_10_enviada"] = False

                # 2. Chequeo Térmico de GPU (>86°C sostenido)
                if gpu and gpu["temperatura_c"] >= 86:
                    if ahora - _ESTADO_PREVIO["ts_ultima_alerta_temp"] > 1200:  # Cooldown 20 min
                        _ESTADO_PREVIO["ts_ultima_alerta_temp"] = ahora
                        cola_eventos.put(
                            f"[EVENTO DEL SISTEMA - ALERTA TÉRMICA]: La GPU ha alcanzado {gpu['temperatura_c']}°C. "
                            "Avisa brevemente a Alen para revisar la ventilación del equipo."
                        )

        except Exception:
            pass

        # Espera en tramos de 1 segundo para permitir detención inmediata
        for _ in range(int(intervalo_seg)):
            if _evento_detener_guardian.is_set():
                break
            time.sleep(1.0)


def iniciar_guardian_hardware(cola_eventos, intervalo_seg: float = 90.0) -> bool:
    """Inicia el guardián de hardware en segundo plano si no está corriendo."""
    global _cola_eventos_global, _hilo_guardian
    with _guardian_lock:
        if _hilo_guardian and _hilo_guardian.is_alive():
            return True

        _cola_eventos_global = cola_eventos
        _evento_detener_guardian.clear()
        _hilo_guardian = threading.Thread(
            target=_bucle_guardian,
            args=(cola_eventos, intervalo_seg),
            name="GabyGuardianHardware",
            daemon=True
        )
        _hilo_guardian.start()
        return True


def detener_guardian_hardware() -> None:
    """Detiene el hilo del guardián de hardware de forma segura."""
    with _guardian_lock:
        _evento_detener_guardian.set()


# =============================================================================
# MAPA DE HERRAMIENTAS Y ESQUEMAS DE FUNCTION CALLING
# =============================================================================
TOOLS_MAP: Dict[str, Any] = {
    "consultar_bateria": consultar_bateria,
    "consultar_temperatura": consultar_temperatura,
    "consultar_hardware": consultar_hardware,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "consultar_bateria",
            "description": "[Nivel 0 — Solo lectura] Consulta el estado de la batería de la laptop: porcentaje, si está cargando o en batería, y tiempo estimado restante.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_temperatura",
            "description": "[Nivel 0 — Solo lectura] Consulta la temperatura en °C de la GPU NVIDIA GeForce RTX 4080, estado térmico y carga del equipo.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_hardware",
            "description": "[Nivel 0 — Solo lectura] Reporte integral estilo JARVIS con toda la telemetría: CPU, RAM, GPU RTX 4080 (temperatura, VRAM y potencia), Batería y espacio en Disco.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    }
]
