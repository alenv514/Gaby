#!/usr/bin/env python3
# =============================================================================
# cerebro.py  -  Punto de Entrada, Orquestador del Sistema y Conexión para Gaby
# =============================================================================
# Dedicado a Gaby, cuyo recuerdo vive en cada línea de este código.
# "Como JARVIS, pero con humor seco y carácter."
# =============================================================================
import sys
import os

# Asegurar codificación UTF-8 para evitar errores con emojis en consolas de Windows (cp1252)
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# --- PARCHE PARA WINERROR 6714 (Transacciones NTFS) ---
# En Windows, al importar librerías pesadas si el directorio raíz tiene bloqueos TxF,
# Python crashea si la ruta absoluta del proyecto está en sys.path.
# Solución: remover la ruta absoluta y dejar solo "" (CWD temporal).
_abs_path = os.path.abspath(os.path.dirname(__file__))
if _abs_path in sys.path:
    sys.path.remove(_abs_path)
if "" not in sys.path:
    sys.path.insert(0, "")

import queue
import threading
from pathlib import Path
from typing import List, Dict, Any

# Intentar cargar módulos de voz (solo funcionan si las dependencias de IA están instaladas)
MODULO_VOZ_ACTIVO = False
try:
    from herramientas.voz_tts import hablar, iniciar_modulo_voz_en_segundo_plano, interrumpir_voz, esta_hablando
    from herramientas.voz_stt import iniciar_modulo_escucha_en_segundo_plano, cola_eventos_audio
    MODULO_VOZ_ACTIVO = True
except ImportError:
    cola_eventos_audio = queue.Queue()
    def hablar(t): print(f"\n Gaby > {t}\n")
    def interrumpir_voz(): pass
    def esta_hablando(): return False

def _voz_ui_activa() -> bool:
    """Consulta de forma segura si la salida de voz está activada en la UI."""
    try:
        from ui.server import esta_voz_activa
        return bool(esta_voz_activa())
    except Exception:
        return True


def _decir(msg: str) -> None:
    """Imprime en consola y habla si el módulo de voz y el toggle de UI están activos."""
    if MODULO_VOZ_ACTIVO and _voz_ui_activa():
        hablar(msg)
    else:
        print(f"\n Gaby > {msg}")

# Registrar la cola activa en el event_bus para que scheduler y file_watcher la usen
try:
    from herramientas.event_bus import set_cola as _set_cola_bus
    _set_cola_bus(cola_eventos_audio)
except Exception:
    pass

# =============================================================================
# HELPERS DE UI — fail-silent si la UI no está corriendo
# =============================================================================
def _ui_estado(estado: str) -> None:
    """Notifica a la UI el estado actual de Gaby (escuchando/pensando/hablando/durmiendo)."""
    try:
        from ui.server import emitir_estado
        emitir_estado(estado)
    except Exception:
        pass


def _ui_mensaje(role: str, texto: str) -> None:
    """Envía un mensaje al historial de chat de la UI."""
    try:
        from ui.server import emitir_mensaje
        emitir_mensaje(role, texto)
    except Exception:
        pass


def _ui_progreso(detalle: str, fase: str = "pensando") -> None:
    """Notifica a la UI el paso actual o herramienta en ejecución."""
    try:
        from ui.server import emitir_progreso
        emitir_progreso(detalle, fase)
    except Exception:
        pass


# =============================================================================
# RE-EXPORTACIÓN DE SÍMBOLOS PARA RETROCOMPATIBILIDAD ABSOLUTA
# =============================================================================
# Prompts y Rutas
from core.prompts import (
    _GABY_SYSTEM_PROMPT,
    obtener_system_prompt_completo,
    _USUARIO_WINDOWS,
    _ESCRITORIO_REAL,
    _DOCUMENTOS_REAL,
    _DESCARGAS_REAL,
)

# Historial, Saneamiento y Conversión
from core.historial import (
    _HISTORIAL_PATH,
    _MAX_TOOL_RESULT_CHARS,
    _REGISTRO_MODIFICACIONES_HISTORIAL,
    _truncar_resultado,
    _sanear_secuencia_mensajes,
    _convertir_mensajes_para_deepseek,
    guardar_historial,
    cargar_historial,
    recortar_historial,
    limpiar_historial_disco,
)

# Motor de IA y Modelos
from core.motor_llm import (
    MODEL_NAME,
    NUM_GPU_LAYERS,
    OLLAMA_DISPONIBLE,
    OPENAI_SDK_DISPONIBLE,
    DEEPSEEK_API_KEY,
    DEEPSEEK_MODEL,
    USAR_DEEPSEEK,
    _deepseek_client,
    _chat_deepseek_con_retry,
    chat_con_ia,
    verificar_conexion_llm,
    get_usar_deepseek,
    set_usar_deepseek,
)

# Herramientas del sistema
from herramientas import HERRAMIENTAS_MAP, DEFINICION_HERRAMIENTAS, COMANDOS_CRITICOS, obtener_definicion_herramientas, obtener_mapa_herramientas

# Agente Principal
from core.agente import GabyAgent as _BaseGabyAgent, registrar_modulo_cerebro

registrar_modulo_cerebro(sys.modules[__name__])


class GabyAgent(_BaseGabyAgent):
    """Agente de Gaby que hereda el flujo único de verificación y publicación de _BaseGabyAgent."""

    def _generar_respuesta_vision(self, imagen_b64: str, pregunta: str, origen: str = "camara", titulo_ventana: str = "") -> None:
        """Analiza captura visual usando Ollama y DeepSeek reformulando con la personalidad de Gaby."""
        from core.vision_servicio import analizar_vision_multimodal
        content = analizar_vision_multimodal(
            imagen_b64=imagen_b64,
            pregunta=pregunta,
            origen=origen,
            titulo_ventana=titulo_ventana,
            pensar_fn=self._thinking,
            ui_estado_fn=_ui_estado,
            decir_fn=_decir,
        )
        if content:
            self._publicar_respuesta(content)


# =============================================================================
# INTERFAZ TERMINAL Y BUCLE PRINCIPAL
# =============================================================================
def hilo_entrada_teclado():
    """Permite escribir en la consola sin bloquear la escucha de voz."""
    import re as _re
    _MARCADORES_LOG_CONSOLA = (
        "[Memoria]", "[Mic ON]", "[Mic OFF]", "[Voz]", "Te escuché:",
        "[Gaby solicita ejecutar]", "Ejecutando operación...",
    )
    while True:
        try:
            texto = input("").strip()
            if not texto:
                continue
            # Limpiar cadenas residuales 'mmmm...' generadas al mantener presionada [M] con el CMD enfocado
            texto = _re.sub(r"^[mM]{3,}\s*", "", texto).strip()
            texto = _re.sub(r"\s*[mM]{4,}$", "", texto).strip()
            if not texto or _re.fullmatch(r"[mM\s]+", texto):
                continue
            # Ignorar pegados accidentales de logs de consola (clic derecho en CMD/PowerShell)
            if any(m in texto for m in _MARCADORES_LOG_CONSOLA):
                continue
            _ui_mensaje("alen", texto)
            cola_eventos_audio.put(texto)
        except EOFError:
            break


_subsistemas_cerrados = False
_cierre_lock = threading.Lock()


def cerrar_subsistemas_gaby() -> None:
    """Detiene ordenadamente guardianes, observadores, procesos en background y servidor de voz."""
    global _subsistemas_cerrados
    with _cierre_lock:
        if _subsistemas_cerrados:
            return
        _subsistemas_cerrados = True

    try:
        from herramientas.hardware_monitor import detener_guardian_hardware
        detener_guardian_hardware()
    except Exception:
        pass
    try:
        from herramientas.file_watcher import detener_todos
        detener_todos()
    except Exception:
        pass
    try:
        from herramientas.shell_persistente import _limpiar_procesos_al_salir
        _limpiar_procesos_al_salir()
    except Exception:
        pass
    try:
        from herramientas.voz_tts import interrumpir_voz, _cerrar_servidor_si_corresponde
        interrumpir_voz()
        _cerrar_servidor_si_corresponde()
    except Exception:
        pass


def main():
    print("=" * 60)
    print("    GABY ARQUITECTA - PRINCIPAL SOFTWARE ARCHITECT")
    print("=" * 60)

    if MODULO_VOZ_ACTIVO:
        if get_usar_deepseek():
            # Con DeepSeek en la nube, Ollama no consume VRAM.
            # Iniciamos voz y escucha directamente sin pre-calentamiento.
            print("☁️  [Cerebro] Modo DeepSeek activo: sin pre-calentamiento de Ollama. VRAM 100% libre para la voz.")
        else:
            # =====================================================================
            # PRE-CALENTAMIENTO DE OLLAMA (SOLUCIÓN AL CONFLICTO DE VRAM)
            # =====================================================================
            print("☕ Pre-calentando el cerebro principal (Ollama) en la GPU...")
            try:
                import ollama
                ollama.chat(model=MODEL_NAME, messages=[{"role": "user", "content": "hola"}], options={"num_predict": 1})
                print("✅ [Cerebro] Ollama pre-cargado exitosamente en VRAM.")
            except Exception as e:
                print(f"⚠️ [Cerebro] No se pudo pre-calentar Ollama: {e}")

        # Iniciar voz y escucha (PyTorch tomará la VRAM restante, que con DeepSeek es casi toda)
        iniciar_modulo_voz_en_segundo_plano()
        iniciar_modulo_escucha_en_segundo_plano()
        print("🎙️  [Sistema] Módulos de Voz y Escucha activados.")
    else:
        print("⚠️  [Sistema] Módulo de Voz desactivado (Faltan dependencias o se ejecutó fuera del .venv).")

    asistente = GabyAgent()

    # ── Inicializar módulos de entorno técnico ──────────────────────────────
    # File Watcher: listo para vigilar carpetas de proyectos cuando se solicite
    try:
        from herramientas import file_watcher as _file_watcher
        _file_watcher.iniciar(cola_eventos_audio)
        print("   [File Watcher] Vigilante de carpetas activo.")
    except Exception as _e:
        print(f"   [File Watcher] No disponible: {_e}")

    # Guardián de Hardware: monitoreo pasivo de batería y temperatura
    try:
        from herramientas import hardware_monitor as _hw_monitor
        _hw_monitor.iniciar_guardian_hardware(cola_eventos_audio, intervalo_seg=90.0)
        print("   [Hardware] Guardián de batería y temperatura activo.")
    except Exception as _e:
        print(f"   [Hardware] No disponible: {_e}")

    # ── Interfaz visual (Flask + WebSocket) ──────────────────────────────
    try:
        from ui.server import iniciar_ui
        _ui_puerto = iniciar_ui(cola_eventos_audio)
        print(f"   [UI] Interfaz visual en http://localhost:{_ui_puerto}")
        # Abrir navegador SOLO si NO se usa el launcher con pywebview
        if not os.environ.get("GABY_PYWEBVIEW"):
            from ui.launcher import abrir_navegador
            abrir_navegador(_ui_puerto, delay=2.5)
        # Estado inicial (Push-to-Talk: micrófono apagado hasta presionar [M])
        import time as _time; _time.sleep(0.5)
        _ui_estado("durmiendo")
    except Exception as _e:
        print(f"   [UI] No disponible: {_e}")

    print("\n  Gaby esta en linea, Alen.")
    print("-" * 60)

    # Iniciar hilo de teclado para permitir modo híbrido
    t_teclado = threading.Thread(target=hilo_entrada_teclado, daemon=True)
    t_teclado.start()

    while True:
        try:
            # Esperar a que haya algo en la cola (ya sea de voz o teclado)
            entrada = cola_eventos_audio.get(timeout=1.0)
            
            if entrada == "<WAKE_WORD_DETECTADO>":
                try:
                    _decir("Dime, Alen.")
                except Exception as _e:
                    print(f"  [Gaby] Error al responder wake word: {_e}")
                continue

            if entrada == "<GABY_DURMIENDO>":
                try:
                    _decir("Estaré aquí cuando me necesites.")
                except Exception as _e:
                    print(f"  [Gaby] Error al ir a reposo: {_e}")
                continue

            if entrada.lower() in ("/salir", "/exit"):
                asistente._guardar_historial()
                _decir("Hasta luego, Alen. Cerrando entorno de arquitectura.")
                cerrar_subsistemas_gaby()
                break
                
            elif entrada.lower() == "/limpiar":
                asistente.limpiar_historial()
                continue

            # --- SISTEMA DE INTERRUPCIÓN DE VOZ ---
            # Si Gaby está hablando y el usuario dice algo (o presiona Enter),
            # cortar el audio inmediatamente para dar paso a la nueva conversación.
            if MODULO_VOZ_ACTIVO and esta_hablando():
                entrada_lower = entrada.lower()
                # Comandos de silencio explícitos
                if any(frase in entrada_lower for frase in ["gaby silencio", "gaby calla", "cállate", "silencio", "calla"]):
                    interrumpir_voz()
                    continue
                # Cualquier otra entrada mientras Gaby habla → interrumpir
                if entrada not in ("<WAKE_WORD_DETECTADO>", "<GABY_DURMIENDO>"):
                    interrumpir_voz()

            # Mostrar lo que se va a procesar (especialmente útil si vino por voz)
            print(f"\n👤 Alen > {entrada}")
            asistente.enviar_mensaje(entrada)

        except queue.Empty:
            pass # No hay mensajes, seguir esperando
        except KeyboardInterrupt:
            cerrar_subsistemas_gaby()
            asistente._guardar_historial()
            print("\n\n  Sesión de Gaby Arquitecta finalizada.")
            break


if __name__ == "__main__":
    main()
