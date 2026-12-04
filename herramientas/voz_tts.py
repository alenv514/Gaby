# =============================================================================
# voz_tts.py  -  Motor de Voz de Ultra-Baja Latencia para Gaby (gTTS / F5-TTS / XTTS / Voicebox)
# =============================================================================
# Motor Ligero por defecto: gTTS (Google Translate TTS, 0 GB VRAM / sin PyTorch)
# Motor Primario Local GPU: F5-TTS (Flow Matching) con clonación zero-shot en CUDA
# Motor Secundario: Coqui XTTS-v2
# Motor Terciario: Voicebox Server (Qwen3-TTS 1.7B)
# =============================================================================
import sys
import os
import io
import re
import time
import json
import queue
import atexit
import sqlite3
import threading
import unicodedata
import subprocess
import urllib.request
from typing import Optional
import numpy as np

# Asegurar codificación UTF-8 para evitar errores con emojis en consolas de Windows (cp1252)
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# --- PARCHE PARA WINERROR 6714 (Transacciones NTFS) ---
_abs_path = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
if _abs_path in sys.path:
    sys.path.remove(_abs_path)
if "" not in sys.path:
    sys.path.insert(0, "")

_torch_parcheado = False


def _asegurar_parche_pytorch() -> None:
    """Aplica el parche weights_only=False bajo demanda al cargar motores PyTorch locales."""
    global _torch_parcheado
    if _torch_parcheado:
        return
    try:
        import torch
        _orig_torch_load = torch.load

        def _patched_torch_load(*args, **kwargs):
            kwargs.setdefault("weights_only", False)
            return _orig_torch_load(*args, **kwargs)

        torch.load = _patched_torch_load
        _torch_parcheado = True
    except Exception:
        pass

# ---------------------------------------------------------------------------
# CONSTANTES DE CONFIGURACIÓN Y RUTAS
# ---------------------------------------------------------------------------
_GABY_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_GTTS_ALIASES = ("gtts", "google", "google_tts", "google-tts")

try:
    from config_manager import config
    _TTS_ENGINE = str(config.get("TTS_ENGINE", "gtts")).lower().strip()
    _GTTS_LANG = str(config.get("GTTS_LANG", "es")).strip() or "es"
    _GTTS_TLD = str(config.get("GTTS_TLD", "com.mx")).strip() or "com.mx"
    _SPEAKER_WAV_CONFIG = str(config.get("TTS_SPEAKER_WAV", "voces/gaby_limpia.wav")).strip()
    _SPEAKER_TEXT_CONFIG = str(config.get("TTS_SPEAKER_TEXT", "")).strip()
    _TTS_NFE_STEPS = int(config.get("TTS_NFE_STEPS", 32))
    _VOICEBOX_PORT = int(config.get("VOICEBOX_PORT", 17493))
    _TTS_MODEL_SIZE = str(config.get("TTS_MODEL_SIZE", "1.7B"))
except Exception:
    _TTS_ENGINE = "gtts"
    _GTTS_LANG = "es"
    _GTTS_TLD = "com.mx"
    _SPEAKER_WAV_CONFIG = "voces/gaby_limpia.wav"
    _SPEAKER_TEXT_CONFIG = ""
    _TTS_NFE_STEPS = 32
    _VOICEBOX_PORT = 17493
    _TTS_MODEL_SIZE = "1.7B"


def _obtener_ruta_speaker() -> str:
    """Busca el archivo de voz de referencia con prioridades y fallbacks."""
    candidatos = [
        os.path.join(_GABY_ROOT, _SPEAKER_WAV_CONFIG),
        os.path.join(_GABY_ROOT, "voces", "gaby_limpia.wav"),
        os.path.join(_GABY_ROOT, "voces", "gaby_corta.wav"),
        os.path.join(_GABY_ROOT, "voces", "gaby-enhanced-v2.wav"),
        os.path.join(_GABY_ROOT, "voces", "gaby.wav"),
    ]
    for c in candidatos:
        if os.path.exists(c):
            return c
    return ""

_SPEAKER_WAV = _obtener_ruta_speaker()

# Constantes para Voicebox
_VOICEBOX_URL = f"http://127.0.0.1:{_VOICEBOX_PORT}"
_DATA_DIR = os.path.expandvars(r"%APPDATA%\sh.voicebox.app")
_DB_PATH = os.path.join(_DATA_DIR, "voicebox.db")
_LOGS_DIR = os.path.join(_GABY_ROOT, "logs")


def _obtener_ejecutable_voicebox() -> str:
    """Busca el ejecutable de Voicebox en el sistema."""
    cuda_exe = os.path.join(_DATA_DIR, "backends", "cuda", "voicebox-server-cuda.exe")
    if os.path.exists(cuda_exe):
        return cuda_exe
    cpu_server = r"C:\Program Files\Voicebox\voicebox-server.exe"
    if os.path.exists(cpu_server):
        return cpu_server
    desktop_app = r"C:\Program Files\Voicebox\Voicebox.exe"
    if os.path.exists(desktop_app):
        return desktop_app
    return ""

_VOICEBOX_EXE = _obtener_ejecutable_voicebox()

_SAMPLE_RATE_TTS = 24000
_MAX_CHARS_POR_FRAGMENTO = 200  # Límite por fragmento para división de oraciones

# ---------------------------------------------------------------------------
# ESTADO GLOBAL DEL MOTOR
# ---------------------------------------------------------------------------
_tts_listo = False
_f5_model = None
_xtts_model = None
_cached_gpt_cond_latent = None
_cached_speaker_embedding = None
_cached_speaker_path = None

_gaby_profile_id = None
_server_proc = None
_gaby_inicia_servidor = False

_reproduciendo = False
_procesando_voz = False
_tiempo_inicio_procesamiento = 0.0
_ultimo_latido_tts = 0.0
_stop_event = threading.Event()
_lock_generacion = threading.Lock()
_lock_init = threading.RLock()
_turno_voz_id = 0
_turno_lock = threading.Lock()


def _siguiente_turno_voz() -> int:
    global _turno_voz_id
    with _turno_lock:
        _turno_voz_id += 1
        return _turno_voz_id


def _obtener_turno_voz_actual() -> int:
    with _turno_lock:
        return _turno_voz_id


def _turno_cancelado(turno_id=None) -> bool:
    if _stop_event.is_set():
        return True
    if turno_id is not None and turno_id != _obtener_turno_voz_actual():
        return True
    return False


def _registrar_latido_tts() -> None:
    """Actualiza el latido de actividad del motor de voz (síntesis GPU o reproducción de audio)."""
    global _ultimo_latido_tts, _tiempo_inicio_procesamiento
    ahora = time.time()
    _ultimo_latido_tts = ahora
    _tiempo_inicio_procesamiento = ahora


def obtener_segundos_inactividad_tts() -> float:
    """Devuelve cuántos segundos lleva el motor TTS sin emitir actividad (0.0 si no está activo)."""
    if not (_procesando_voz or _reproduciendo):
        return 0.0
    ref = _ultimo_latido_tts or _tiempo_inicio_procesamiento
    if ref <= 0.0:
        return 0.0
    return max(0.0, time.time() - ref)

# Tubería de audio (Pipeline Producer-Consumer)
_cola_audio = queue.Queue(maxsize=10)


def _encolar_audio_seguro(item, turno_id=None, hilo_playback=None) -> bool:
    """Encola un fragmento de audio o centinela None con timeout acotado para no bloquear indefinidamente."""
    if item is None:
        for _ in range(8):
            try:
                _cola_audio.put(None, timeout=0.15)
                return True
            except queue.Full:
                if hilo_playback is not None and not hilo_playback.is_alive():
                    return False
        return False

    while not _turno_cancelado(turno_id):
        if hilo_playback is not None and not hilo_playback.is_alive():
            return False
        try:
            _cola_audio.put(item, timeout=0.25)
            return True
        except queue.Full:
            continue
    return False


# ---------------------------------------------------------------------------
# HELPER: Emitir amplitud y estado a la UI
# ---------------------------------------------------------------------------
def _emitir_amplitud_ui(audio_np: np.ndarray) -> None:
    """Calcula el RMS del fragmento de audio y lo emite a la UI de Gaby."""
    try:
        if len(audio_np) == 0:
            rms = 0.0
        else:
            rms = float(np.sqrt(np.mean(audio_np ** 2)))
        amplitud = min(1.0, rms * 3.5)
        from ui.server import emitir_amplitud, emitir_estado
        emitir_amplitud(amplitud)
        emitir_estado("hablando")
    except Exception:
        pass


def _emitir_fin_habla_ui() -> None:
    """Señala a la UI que Gaby terminó de hablar (vuelve a durmiendo salvo que M siga presionada)."""
    try:
        from ui.server import emitir_amplitud, emitir_estado
        emitir_amplitud(0.0)
        try:
            from herramientas.voz_stt import _esta_ptt_presionado
            estado_post = "escuchando" if _esta_ptt_presionado() else "durmiendo"
        except Exception:
            estado_post = "durmiendo"
        emitir_estado(estado_post)
    except Exception:
        pass


try:
    import num2words
    _NUM2WORDS_DISPONIBLE = True
except ImportError:
    _NUM2WORDS_DISPONIBLE = False

# ---------------------------------------------------------------------------
# LIMPIEZA FONÉTICA Y PROSODIA PARA ESPAÑOL LATINO
# ---------------------------------------------------------------------------
_DIGITOS_A_TEXTO = {
    "0": "cero", "1": "uno", "2": "dos", "3": "tres", "4": "cuatro",
    "5": "cinco", "6": "seis", "7": "siete", "8": "ocho", "9": "nueve",
    "10": "diez",
}


def _aplicar_seseo_latino(texto: str) -> str:
    """Convierte fonética ibérica y modismos peninsulares a español latino."""
    t = re.sub(r'\bce', 'se', texto)
    t = re.sub(r'\bci', 'si', t)
    t = re.sub(r'([^a-záéíóúñ])ce', r'\1se', t)
    t = re.sub(r'([^a-záéíóúñ])ci', r'\1si', t)
    t = t.replace('za', 'sa').replace('zo', 'so').replace('zu', 'su')
    t = t.replace('zé', 'se').replace('zí', 'si')
    t = t.replace('zú', 'su')
    t = t.replace('vosotros ', 'ustedes ')
    t = t.replace('vosotras ', 'ustedes ')
    t = t.replace('vale,', 'ok,')
    t = t.replace('vale .', 'ok .')
    t = t.replace(' tio ', ' amigo ')
    t = t.replace(' tía ', ' amiga ')
    t = t.replace('guay', 'genial')
    t = t.replace('mola', 'gusta')
    t = t.replace('¡hostia', 'caramba')
    return t


def _limpiar_texto_para_tts(texto: str, aplicar_seseo: Optional[bool] = None) -> str:
    """Prepara el texto para síntesis natural y fluida."""
    # Reemplazar secuencias de escape literales (\n, \r, \t) por espacios
    t = str(texto).replace(r"\n", " ").replace(r"\r", " ").replace(r"\t", " ")

    # Normalizar unidades técnicas y símbolos a lenguaje hablado natural
    t = re.sub(r'\bgb\b', ' gigas ', t, flags=re.IGNORECASE)
    t = re.sub(r'\bmb\b', ' megas ', t, flags=re.IGNORECASE)
    t = re.sub(r'°c\b', ' grados ', t, flags=re.IGNORECASE)
    t = t.replace('°C', ' grados ').replace('°c', ' grados ').replace('°', ' grados ')
    t = t.replace('%', ' por ciento ')
    t = t.replace('&', ' y ')
    t = t.replace('+', ' más ')

    # Convertir números decimales (ej: 13.7 -> trece punto siete)
    def _reemplazar_decimal(m):
        ent = m.group(1)
        dec = m.group(2)
        if _NUM2WORDS_DISPONIBLE:
            try:
                p_ent = num2words.num2words(int(ent), lang="es")
                p_dec = num2words.num2words(int(dec), lang="es")
                return f" {p_ent} punto {p_dec} "
            except Exception:
                pass
        return f" {ent} punto {dec} "

    t = re.sub(r'\b(\d+)[.,](\d+)\b', _reemplazar_decimal, t)

    # Convertir números enteros a palabras (ej: 4080 -> cuatro mil ochenta, 52 -> cincuenta y dos)
    def _reemplazar_numero(m):
        val = m.group(0)
        if _NUM2WORDS_DISPONIBLE:
            try:
                val_int = int(val)
                if val_int < 1000000000:
                    return f" {num2words.num2words(val_int, lang='es')} "
            except Exception:
                pass
        return f" {_DIGITOS_A_TEXTO.get(val, val)} "

    t = re.sub(r'\b\d+\b', _reemplazar_numero, t)

    t = unicodedata.normalize("NFD", t)
    t = unicodedata.normalize("NFC", t)
    t = t.lower()

    # Puntuación y pausas naturales para F5-TTS:
    # Convertir dos puntos, punto y coma, paréntesis y guiones largos en pausas reales (puntos/comas)
    # para que nunca se peguen las frases de forma corrida.
    t = t.replace("¡", "").replace("!", " . ")
    t = t.replace("¿", "").replace("?", " . ")
    t = t.replace(";", " . ").replace(":", " , ")
    t = t.replace("(", " , ").replace(")", " , ")
    t = t.replace("—", " , ").replace("–", " , ")
    t = re.sub(r'\.{2,}', ' . ', t)
    t = re.sub(r',{2,}', ', ', t)
    t = re.sub(r'\s{2,}', ' ', t)

    permitidos = set("abcdefghijklmnopqrstuvwxyzáéíóúñü ,.'-")
    t = ''.join(c for c in t if c in permitidos)
    if aplicar_seseo is None:
        aplicar_seseo = _TTS_ENGINE.lower() not in _GTTS_ALIASES
    if aplicar_seseo:
        t = _aplicar_seseo_latino(t)
    t = t.rstrip(" ,.")
    if t and not t.endswith(" ."):
        t = t + " ."

    # Asegurar pausas limpias en comas y puntos
    t = re.sub(r'\s*,\s*', ', ', t)
    t = re.sub(r'\s*\.\s*', ' . ', t)
    t = re.sub(r'(?:,\s*\.\s*|\.\s*,\s*)', ' . ', t)
    t = re.sub(r'\s{2,}', ' ', t)
    return t.strip()


def _dividir_en_fragmentos(texto: str) -> list:
    """
    Divide el texto en fragmentos aptos para síntesis (<= MAX_CHARS).
    Corta preferentemente por puntos, comas o cláusulas naturales.
    """
    if len(texto) <= _MAX_CHARS_POR_FRAGMENTO:
        return [texto] if texto.strip() else []

    candidatos = re.split(r'(?<=[.])\s+', texto)
    fragmentos = []
    buffer = ""

    for candidato in candidatos:
        candidato = candidato.strip()
        if not candidato:
            continue

        if len(buffer) + len(candidato) + 1 <= _MAX_CHARS_POR_FRAGMENTO:
            buffer = (buffer + " " + candidato).strip()
        else:
            if buffer:
                fragmentos.append(buffer)
            buffer = ""

            if len(candidato) > _MAX_CHARS_POR_FRAGMENTO:
                sub_candidatos = re.split(r'(?<=[,])\s+', candidato)
                sub_buffer = ""
                for sub in sub_candidatos:
                    sub = sub.strip()
                    if not sub:
                        continue
                    if len(sub_buffer) + len(sub) + 1 <= _MAX_CHARS_POR_FRAGMENTO:
                        sub_buffer = (sub_buffer + " " + sub).strip()
                    else:
                        if sub_buffer:
                            fragmentos.append(sub_buffer)
                        sub_buffer = ""
                        if len(sub) > _MAX_CHARS_POR_FRAGMENTO:
                            palabras = sub.split()
                            chunk = ""
                            for palabra in palabras:
                                if len(chunk) + len(palabra) + 1 <= _MAX_CHARS_POR_FRAGMENTO:
                                    chunk = (chunk + " " + palabra).strip()
                                else:
                                    if chunk:
                                        fragmentos.append(chunk)
                                    chunk = palabra
                            if chunk:
                                sub_buffer = chunk
                        else:
                            sub_buffer = sub
                if sub_buffer:
                    buffer = sub_buffer
            else:
                buffer = candidato

    if buffer:
        fragmentos.append(buffer)

    return [f for f in fragmentos if f.strip()]


def _dividir_para_pipeline(texto: str) -> list:
    """
    Divide el texto en oraciones y cláusulas naturales para síntesis en tubería paralela.
    Corta en puntos (.) y, cuando una oración supera ~95 caracteres, también corta en
    comas (,) con cláusulas de al menos ~40 caracteres para que F5-TTS respete las
    pausas respiratorias de las comas y nunca hable de corrido.
    """
    if not texto.strip():
        return []

    oraciones = re.split(r'(?<=[.])\s+', texto)
    resultado = []

    for oracion in oraciones:
        oracion = oracion.strip()
        if not oracion:
            continue
        if len(oracion) > _MAX_CHARS_POR_FRAGMENTO:
            subfrags = _dividir_en_fragmentos(oracion)
        else:
            subfrags = [oracion]

        for frag in subfrags:
            frag = frag.strip()
            if not frag:
                continue
            # Si el fragmento es largo (>95 chars) y tiene comas, dividir en cláusulas
            # naturales para que la voz haga una pausa real en las comas
            if len(frag) > 95 and "," in frag:
                partes_coma = re.split(r'(?<=[,])\s+', frag)
                clausula_actual = ""
                for parte in partes_coma:
                    parte = parte.strip()
                    if not parte:
                        continue
                    candidato = f"{clausula_actual} {parte}".strip() if clausula_actual else parte
                    if len(candidato) >= 42 and candidate_has_comma(candidato):
                        resultado.append(candidato)
                        clausula_actual = ""
                    else:
                        clausula_actual = candidato
                if clausula_actual:
                    if resultado and len(clausula_actual) < 25:
                        resultado[-1] = f"{resultado[-1]} {clausula_actual}".strip()
                    else:
                        resultado.append(clausula_actual)
            else:
                resultado.append(frag)

    return resultado if resultado else [texto]


def candidate_has_comma(texto_clausula: str) -> bool:
    """Indica si la cláusula termina en coma o punto para permitir corte respiratorio."""
    t = texto_clausula.rstrip()
    return t.endswith(",") or t.endswith(".")


# ---------------------------------------------------------------------------
# GESTIÓN DE MOTOR F5-TTS (MOTOR PRIMARIO)
# ---------------------------------------------------------------------------
def _inicializar_f5_tts() -> bool:
    """Carga F5-TTS en GPU con aceleración CUDA y realiza un precalentamiento rápido."""
    global _f5_model, _tts_listo
    with _lock_init:
        if _tts_listo and _f5_model is not None:
            return True

        try:
            _asegurar_parche_pytorch()
            import torch
            from f5_tts.api import F5TTS
            import f5_tts.infer.utils_infer as _f5_utils
            from huggingface_hub import hf_hub_download

            # Silenciar los prints internos de f5_tts (ref_text, gen_text, vocab/model paths) en la consola de Gaby
            _f5_utils.print = lambda *a, **kw: None

            device = "cuda" if torch.cuda.is_available() else "cpu"
            print(f"🎙️  [Voz] Conectando motor F5-TTS Español en {device.upper()}...")

            ckpt_spanish = hf_hub_download(repo_id="jpgallegoar/F5-Spanish", filename="model_1250000.safetensors")
            vocab_spanish = hf_hub_download(repo_id="jpgallegoar/F5-Spanish", filename="vocab.txt")

            modelo_cargado = F5TTS(
                model="F5TTS_Base",
                ckpt_file=ckpt_spanish,
                vocab_file=vocab_spanish,
                device=device,
            )

            speaker_ref = _obtener_ruta_speaker()
            speaker_nombre = os.path.basename(speaker_ref) if speaker_ref else "gaby_limpia.wav"

            # Precalentamiento de kernels CUDA protegido por _lock_generacion
            if speaker_ref and os.path.exists(speaker_ref):
                try:
                    with _lock_generacion:
                        modelo_cargado.infer(
                            ref_file=speaker_ref,
                            ref_text=_SPEAKER_TEXT_CONFIG,
                            gen_text="hola .",
                            nfe_step=8,
                            speed=1.05,
                            show_info=lambda *a: None,
                            progress=None,
                        )
                except Exception:
                    pass

            _f5_model = modelo_cargado
            _tts_listo = True
            print(f"✅ [Voz] F5-TTS listo en {device.upper()} (Voz: {speaker_nombre} | Pasos NFE: {_TTS_NFE_STEPS}).")
            return True
        except Exception as e:
            print(f"❌ [Voz] Error al conectar motor F5-TTS: {e}")
            _tts_listo = False
            return False


# ---------------------------------------------------------------------------
# GESTIÓN DE MOTOR XTTS-V2 (MOTOR SECUNDARIO)
# ---------------------------------------------------------------------------
def _asegurar_latentes_cacheados(speaker_path: str):
    """Precomputa y cachea los tensores gpt_cond_latent y speaker_embedding en VRAM."""
    global _cached_gpt_cond_latent, _cached_speaker_embedding, _cached_speaker_path

    if (_cached_gpt_cond_latent is not None and
        _cached_speaker_embedding is not None and
        _cached_speaker_path == speaker_path):
        return _cached_gpt_cond_latent, _cached_speaker_embedding

    try:
        import torch
        model = _xtts_model.synthesizer.tts_model
        with torch.inference_mode():
            gpt_cond, spk_emb = model.get_conditioning_latents(audio_path=[speaker_path])
        _cached_gpt_cond_latent = gpt_cond
        _cached_speaker_embedding = spk_emb
        _cached_speaker_path = speaker_path
        return gpt_cond, spk_emb
    except Exception as e:
        print(f"⚠️ [Voz] Error al precomputar latentes de voz: {e}")
        return None, None


def _inicializar_xtts() -> bool:
    """Carga el modelo XTTS-v2 en PyTorch con GPU CUDA."""
    global _xtts_model, _tts_listo
    if _xtts_model is not None:
        _tts_listo = True
        return True

    try:
        _asegurar_parche_pytorch()
        import torch
        from TTS.api import TTS

        device = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"🎙️  [Voz] Conectando motor XTTS-v2 en {device.upper()}...")
        _xtts_model = TTS(
            model_name="tts_models/multilingual/multi-dataset/xtts_v2",
            progress_bar=False,
        ).to(device)

        speaker_ref = _obtener_ruta_speaker()
        speaker_nombre = os.path.basename(speaker_ref) if speaker_ref else "Predeterminada"

        if speaker_ref and os.path.exists(speaker_ref):
            _asegurar_latentes_cacheados(speaker_ref)

        _tts_listo = True
        print(f"✅ [Voz] XTTS-v2 listo en {device.upper()} (Voz: {speaker_nombre}).")
        return True
    except Exception as e:
        print(f"❌ [Voz] Error al conectar motor XTTS-v2: {e}")
        _tts_listo = False
        return False


# ---------------------------------------------------------------------------
# GESTIÓN DEL SERVIDOR VOICEBOX (MOTOR TERCIARIO)
# ---------------------------------------------------------------------------
def _verificar_servidor_activo() -> bool:
    try:
        with urllib.request.urlopen(f"{_VOICEBOX_URL}/health", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def _obtener_perfil_gaby() -> str:
    """Busca el ID del perfil de Gaby en la base de datos de Voicebox."""
    global _gaby_profile_id
    if _gaby_profile_id:
        return _gaby_profile_id

    if os.path.exists(_DB_PATH):
        try:
            con = sqlite3.connect(_DB_PATH)
            row = con.execute("SELECT id FROM profiles WHERE name='Gaby' LIMIT 1").fetchone()
            if row:
                _gaby_profile_id = row[0]
                con.close()
                return _gaby_profile_id
            row_fallback = con.execute("SELECT id FROM profiles LIMIT 1").fetchone()
            if row_fallback:
                _gaby_profile_id = row_fallback[0]
                con.close()
                return _gaby_profile_id
            con.close()
        except Exception as e:
            print(f"⚠️ [Voz] Error consultando perfil en voicebox.db: {e}")

    _gaby_profile_id = "29cc8fbe-3c78-486b-854a-9926aad853e3"
    return _gaby_profile_id


def _asegurar_servidor_activo(timeout: int = 15) -> bool:
    """Verifica si el servidor Voicebox responde. Si no, lo levanta automáticamente en segundo plano."""
    global _server_proc, _gaby_inicia_servidor, _tts_listo
    if _verificar_servidor_activo():
        _tts_listo = True
        return True

    exe_path = _obtener_ejecutable_voicebox()
    if not exe_path or not os.path.exists(exe_path):
        return False

    try:
        os.makedirs(_LOGS_DIR, exist_ok=True)
        log_path = os.path.join(_LOGS_DIR, "voicebox_server.log")

        creationflags = 0
        if sys.platform == "win32":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        es_cuda = "cuda" in exe_path.lower()
        backend_nombre = "CUDA / RTX 4080" if es_cuda else "CPU"
        print(f"🎙️  [Voz] Levantando servidor Voicebox ({backend_nombre})...")

        cwd = os.path.dirname(exe_path)
        with open(log_path, "a", encoding="utf-8") as log_file:
            _server_proc = subprocess.Popen(
                [exe_path, "--port", str(_VOICEBOX_PORT), "--data-dir", _DATA_DIR],
                cwd=cwd,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=creationflags
            )
        _gaby_inicia_servidor = True

        for _ in range(timeout):
            time.sleep(1)
            if _verificar_servidor_activo():
                _tts_listo = True
                print(f"✅ [Voz] Servidor Voicebox listo ({backend_nombre}).")
                return True

        desktop_app = r"C:\Program Files\Voicebox\Voicebox.exe"
        if not _verificar_servidor_activo() and os.path.exists(desktop_app) and hasattr(os, "startfile"):
            try:
                print("🎙️  [Voz] Abriendo la aplicación Voicebox en Windows...")
                os.startfile(desktop_app)
                for _ in range(timeout):
                    time.sleep(1)
                    if _verificar_servidor_activo():
                        _tts_listo = True
                        print(f"✅ [Voz] Servidor Voicebox listo ({backend_nombre}).")
                        return True
            except Exception:
                pass

    except Exception as e:
        print(f"⚠️ [Voz] No se pudo arrancar el servidor Voicebox: {e}")
    return False


def _cerrar_servidor_si_corresponde():
    global _server_proc
    if _server_proc and _gaby_inicia_servidor:
        try:
            _server_proc.terminate()
            _server_proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                _server_proc.kill()
            except Exception:
                pass
        except Exception:
            pass
        _server_proc = None

atexit.register(_cerrar_servidor_si_corresponde)


# ---------------------------------------------------------------------------
# INICIALIZACIÓN UNIFICADA DE TTS
# ---------------------------------------------------------------------------
def _inicializar_gtts() -> bool:
    """Verifica la disponibilidad de gTTS y soundfile para síntesis ligera sin GPU/VRAM."""
    global _tts_listo
    with _lock_init:
        try:
            from gtts import gTTS  # noqa: F401
            import soundfile  # noqa: F401
            _tts_listo = True
            print(f"✅ [Voz] gTTS listo (Idioma: {_GTTS_LANG} | TLD: {_GTTS_TLD} | 0 GB VRAM).")
            return True
        except Exception as e:
            print(f"❌ [Voz] Error al inicializar motor gTTS: {e}")
            _tts_listo = False
            return False


def inicializar_tts() -> bool:
    """Inicializa el motor de voz activo según config.json."""
    global _tts_listo
    engine = _TTS_ENGINE.lower()
    if engine in _GTTS_ALIASES:
        return _inicializar_gtts()
    elif engine in ("f5", "f5-tts", "f5_tts"):
        return _inicializar_f5_tts()
    elif engine in ("xtts", "xtts-v2", "xttsv2"):
        return _inicializar_xtts()
    else:
        print("🎙️  [Voz] Conectando con motor Voicebox (Qwen3-TTS 1.7B)...")
        if _asegurar_servidor_activo(timeout=20):
            perfil = _obtener_perfil_gaby()
            _tts_listo = True
            print(f"✅ [Voz] Qwen3-TTS listo (Perfil: {perfil[:8]}...).")
            return True
        else:
            print("⚠️ [Voz] Voicebox server no disponible.")
            return False


# ---------------------------------------------------------------------------
# CONTROL DE ESTADO DE REPRODUCCIÓN E INTERRUPCIÓN
# ---------------------------------------------------------------------------
def interrumpir_voz():
    """Detiene cualquier síntesis o reproducción en curso inmediatamente."""
    global _reproduciendo, _procesando_voz, _stop_event, _tiempo_inicio_procesamiento, _ultimo_latido_tts
    _siguiente_turno_voz()
    _stop_event.set()

    # Despertar y vaciar la cola de reproducción
    try:
        while not _cola_audio.empty():
            try:
                _cola_audio.get_nowait()
                _cola_audio.task_done()
            except Exception:
                break
        _cola_audio.put_nowait(None)
    except Exception:
        pass

    try:
        import sounddevice as sd
        sd.stop()
    except Exception:
        pass

    _reproduciendo = False
    _procesando_voz = False
    _tiempo_inicio_procesamiento = 0.0
    _ultimo_latido_tts = 0.0
    _emitir_fin_habla_ui()
    print("  🔇 [Voz] Reproducción interrumpida.")


def esta_hablando() -> bool:
    """Indica si Gaby está actualmente sintetizando o reproduciendo voz."""
    global _procesando_voz, _reproduciendo
    if not (_procesando_voz or _reproduciendo):
        return False
    # Watchdog de seguridad inteligente: solo resetea si lleva más de 25s continuos
    # SIN actividad de síntesis ni reproducción (congelamiento real).
    if _procesando_voz and not _reproduciendo:
        if obtener_segundos_inactividad_tts() >= 25.0:
            print("⚠️ [Voz] Watchdog: Inactividad TTS excedió 25s. Reseteando estado de voz.")
            interrumpir_voz()
            return False
    return True


def _esperar_playback_con_latido(hilo_playback: threading.Thread, max_inactividad: float = 25.0) -> None:
    """Espera a que el hilo reproductor termine mientras siga emitiendo latidos de audio."""
    if _stop_event.is_set():
        hilo_playback.join(timeout=3.0)
        return
    while hilo_playback.is_alive() and not _stop_event.is_set():
        hilo_playback.join(timeout=1.0)
        if hilo_playback.is_alive() and obtener_segundos_inactividad_tts() > max_inactividad:
            break


# ---------------------------------------------------------------------------
# TUBERÍA ASÍNCRONA DE REPRODUCCIÓN (CONSUMIDOR DE AUDIO)
# ---------------------------------------------------------------------------
def _worker_reproduccion_pipeline(turno_id=None):
    """
    Hilo consumidor daemon que reproduce los fragmentos de audio a medida que
    la GPU los genera, emitiendo en tiempo real la amplitud a la interfaz.
    """
    global _reproduciendo, _stop_event
    import sounddevice as sd

    try:
        while True:
            if _turno_cancelado(turno_id):
                break

            try:
                item = _cola_audio.get(timeout=0.15)
            except queue.Empty:
                continue

            if item is None:
                _cola_audio.task_done()
                break

            audio_np, sample_rate = item
            if _turno_cancelado(turno_id) or len(audio_np) == 0:
                _cola_audio.task_done()
                continue

            _reproduciendo = True
            _registrar_latido_tts()
            chunk_size = int(sample_rate * 0.08)  # Bloques de 80ms
            channels = 1 if audio_np.ndim == 1 else audio_np.shape[1]

            try:
                with sd.OutputStream(samplerate=sample_rate, channels=channels, dtype='float32') as stream:
                    for i in range(0, len(audio_np), chunk_size):
                        if _turno_cancelado(turno_id):
                            break
                        chunk = audio_np[i:i + chunk_size]
                        _registrar_latido_tts()
                        _emitir_amplitud_ui(chunk)
                        stream.write(chunk)
            except Exception as e:
                print(f"⚠️ [Voz] Error en reproducción de audio: {e}")
            finally:
                if turno_id is None or turno_id == _obtener_turno_voz_actual():
                    _reproduciendo = False
                _cola_audio.task_done()

    except Exception as e:
        print(f"⚠️ [Voz] Error en consumidor de audio: {e}")
    finally:
        if turno_id is None or turno_id == _obtener_turno_voz_actual():
            _reproduciendo = False
            _emitir_fin_habla_ui()


def _reproducir_audio_archivo(ruta_wav: str) -> None:
    """Reproduce un archivo WAV (utilizado para Voicebox) emitiendo amplitud a la UI."""
    try:
        import soundfile as sf
        import sounddevice as sd
        if not os.path.exists(ruta_wav) or _stop_event.is_set():
            return
        data, fs = sf.read(ruta_wav, dtype='float32')
        chunk_size = int(fs * 0.08)
        channels = 1 if data.ndim == 1 else data.shape[1]
        _registrar_latido_tts()
        with sd.OutputStream(samplerate=fs, channels=channels, dtype='float32') as stream:
            for i in range(0, len(data), chunk_size):
                if _stop_event.is_set():
                    break
                chunk = data[i:i + chunk_size]
                _registrar_latido_tts()
                _emitir_amplitud_ui(chunk)
                stream.write(chunk)
    except Exception as e:
        print(f"⚠️ [Voz] Error leyendo archivo de audio: {e}")


# ---------------------------------------------------------------------------
# SÍNTESIS Y PRODUCCIÓN DE AUDIO
# ---------------------------------------------------------------------------
def _ejecutar_pipeline_sintesis(fragmentos, sintetizar_fn, turno_id, nombre_motor: str) -> None:
    """Ejecuta síntesis por fragmentos en paralelo con el consumidor de audio y control de cancelación."""
    hilo_playback = threading.Thread(
        target=_worker_reproduccion_pipeline,
        args=(turno_id,),
        daemon=True,
        name="Gaby-Audio-Consumer",
    )
    hilo_playback.start()

    try:
        for frag in fragmentos:
            if _turno_cancelado(turno_id):
                break
            frag_s = frag.strip()
            if not frag_s:
                continue

            _registrar_latido_tts()
            resultado = sintetizar_fn(frag_s)
            _registrar_latido_tts()

            if _turno_cancelado(turno_id):
                break
            if resultado is None:
                continue
            audio_np, sr = resultado
            if len(audio_np) == 0:
                continue
            if not _encolar_audio_seguro((audio_np, sr), turno_id=turno_id, hilo_playback=hilo_playback):
                break

        _encolar_audio_seguro(None, turno_id=turno_id, hilo_playback=hilo_playback)
        _esperar_playback_con_latido(hilo_playback)
    except Exception as e:
        print(f"⚠️ [Voz] Excepción durante síntesis con {nombre_motor}: {e}")
        _encolar_audio_seguro(None, turno_id=turno_id, hilo_playback=hilo_playback)
        hilo_playback.join(timeout=1.0)


def _sintetizar_y_reproducir(texto_limpio: str, turno_id=None) -> None:
    """Sintetiza y reproduce el texto según el motor activo."""
    global _procesando_voz, _reproduciendo, _stop_event, _tiempo_inicio_procesamiento, _ultimo_latido_tts

    if not _tts_listo:
        _registrar_latido_tts()
        if not inicializar_tts():
            print("⚠️ [Voz] No se pudo inicializar el motor de voz.")
            if turno_id is None or turno_id == _obtener_turno_voz_actual():
                _procesando_voz = False
                _reproduciendo = False
                _emitir_fin_habla_ui()
            return

    adquirido = _lock_generacion.acquire(timeout=20.0)
    if not adquirido:
        print("⚠️ [Voz] Timeout adquiriendo lock de generación TTS. Descartando sintetizado anterior.")
        if turno_id is None or turno_id == _obtener_turno_voz_actual():
            _procesando_voz = False
            _reproduciendo = False
            _tiempo_inicio_procesamiento = 0.0
            _ultimo_latido_tts = 0.0
            _emitir_fin_habla_ui()
        return

    try:
        # Si mientras esperaba la carga inicial se solicitó interrupción por un mensaje más nuevo, salir
        if _turno_cancelado(turno_id):
            return

        # Drenar completamente cualquier residuo o centinela None de interrupciones previas
        # para garantizar que el nuevo hilo consumidor nunca aborte prematuramente
        while not _cola_audio.empty():
            try:
                _cola_audio.get_nowait()
                _cola_audio.task_done()
            except Exception:
                break

        _procesando_voz = True
        _registrar_latido_tts()
        engine = _TTS_ENGINE.lower()

        # =====================================================================
        # 0. MOTOR GTTS (Google Translate TTS ligero sin GPU/VRAM)
        # =====================================================================
        if engine in _GTTS_ALIASES:
            if not _tts_listo and not _inicializar_gtts():
                return

            import soundfile as sf
            from gtts import gTTS

            fragmentos = _dividir_en_fragmentos(texto_limpio) or [texto_limpio]

            def _sint_gtts(frag_s: str):
                texto_envio = re.sub(r"\s+([.,])", r"\1", frag_s)
                if not re.search(r"[a-zA-Záéíóúñü0-9]", texto_envio):
                    return None
                buf = io.BytesIO()
                gTTS(
                    text=texto_envio,
                    lang=_GTTS_LANG,
                    tld=_GTTS_TLD,
                    slow=False,
                    timeout=10,
                ).write_to_fp(buf)
                buf.seek(0)
                audio_np, sr = sf.read(buf, dtype="float32")
                if getattr(audio_np, "ndim", 1) > 1:
                    audio_np = np.mean(audio_np, axis=1).astype(np.float32)
                silencio = np.zeros(int(sr * 0.14), dtype=np.float32)
                return np.concatenate([audio_np, silencio]), int(sr)

            _ejecutar_pipeline_sintesis(fragmentos, _sint_gtts, turno_id, "gTTS")

        # =====================================================================
        # 1. MOTOR F5-TTS (Flow Matching en GPU + Tubería Paralela)
        # =====================================================================
        elif engine in ("f5", "f5-tts", "f5_tts"):
            if not _tts_listo or _f5_model is None:
                if not _inicializar_f5_tts():
                    return

            speaker_ref = _obtener_ruta_speaker()
            if not speaker_ref or not os.path.exists(speaker_ref):
                print(f"⚠️ [Voz] No se encontró archivo WAV de referencia: {_SPEAKER_WAV}")
                return

            fragmentos = _dividir_para_pipeline(texto_limpio) or [texto_limpio]

            def _sint_f5(frag_s: str):
                es_pausa_coma = frag_s.endswith(",")
                # F5-TTS cierra mejor la entonación si el fragmento termina en ' .'
                gen_frag = frag_s[:-1].rstrip() + " ." if es_pausa_coma else (frag_s if frag_s.endswith(".") else frag_s + " .")
                wav, sr, _ = _f5_model.infer(
                    ref_file=speaker_ref,
                    ref_text=_SPEAKER_TEXT_CONFIG,
                    gen_text=gen_frag,
                    nfe_step=_TTS_NFE_STEPS,
                    speed=0.97,
                    show_info=lambda *a: None,
                    progress=None,
                )
                audio_np = np.array(wav, dtype=np.float32)
                # Insertar colchón acústico real para pausas de coma (180ms) y punto (320ms)
                duracion_pausa = 0.18 if es_pausa_coma else 0.32
                silencio = np.zeros(int(sr * duracion_pausa), dtype=np.float32)
                return np.concatenate([audio_np, silencio]), sr

            _ejecutar_pipeline_sintesis(fragmentos, _sint_f5, turno_id, "F5-TTS")

        # =====================================================================
        # 2. MOTOR XTTS-V2 (Secundario)
        # =====================================================================
        elif engine in ("xtts", "xtts-v2", "xttsv2"):
            if not _tts_listo or _xtts_model is None:
                if not _inicializar_xtts():
                    return

            import torch
            speaker_ref = _obtener_ruta_speaker()
            model = _xtts_model.synthesizer.tts_model
            gpt_cond, spk_emb = _asegurar_latentes_cacheados(speaker_ref)

            fragmentos = _dividir_para_pipeline(texto_limpio) or [texto_limpio]

            def _sint_xtts(frag_s: str):
                with torch.inference_mode():
                    out = model.inference(
                        text=frag_s,
                        language="es",
                        gpt_cond_latent=gpt_cond,
                        speaker_embedding=spk_emb,
                        temperature=0.7,
                        repetition_penalty=4.0,
                        speed=1.05,
                    )
                return np.array(out["wav"], dtype=np.float32), _SAMPLE_RATE_TTS

            _ejecutar_pipeline_sintesis(fragmentos, _sint_xtts, turno_id, "XTTS-v2")

        # =====================================================================
        # 3. MOTOR VOICEBOX / QWEN (Terciario)
        # =====================================================================
        else:
            if not _verificar_servidor_activo():
                if not _asegurar_servidor_activo(timeout=10):
                    print("⚠️ [Voz] Servidor Voicebox no disponible.")
                    return

            perfil_id = _obtener_perfil_gaby()
            payload = {
                "profile_id": perfil_id,
                "text": texto_limpio,
                "language": "es",
                "engine": _TTS_ENGINE,
                "model_size": _TTS_MODEL_SIZE
            }

            try:
                req = urllib.request.Request(
                    f"{_VOICEBOX_URL}/generate",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"}
                )
                gen_id = None
                try:
                    with urllib.request.urlopen(req, timeout=6) as r:
                        res_data = json.loads(r.read())
                        gen_id = res_data.get("id")
                except Exception:
                    return

                if not gen_id:
                    return

                audio_path_rel = None
                t_inicio = time.time()
                while time.time() - t_inicio < 60:
                    if _turno_cancelado(turno_id):
                        break
                    _registrar_latido_tts()
                    time.sleep(0.3)
                    try:
                        con = sqlite3.connect(_DB_PATH)
                        r = con.execute("SELECT status, audio_path FROM generations WHERE id=?", (gen_id,)).fetchone()
                        con.close()
                        if r:
                            st, pth = r[0], r[1]
                            if st == "completed":
                                audio_path_rel = pth
                                break
                            elif st == "failed":
                                break
                    except Exception:
                        pass

                if audio_path_rel and not _turno_cancelado(turno_id):
                    audio_full_path = os.path.join(_DATA_DIR, audio_path_rel)
                    _reproducir_audio_archivo(audio_full_path)

            except Exception as e:
                print(f"⚠️ [Voz] Excepción durante síntesis con Voicebox: {e}")

    finally:
        if turno_id is None or turno_id == _obtener_turno_voz_actual():
            _procesando_voz = False
            _reproduciendo = False
            _tiempo_inicio_procesamiento = 0.0
            _ultimo_latido_tts = 0.0
            _emitir_fin_habla_ui()
        _lock_generacion.release()


def hablar(texto: str):
    """
    Función principal llamada por Gaby para hablar.
    Limpia el texto fonéticamente y ejecuta la síntesis en segundo plano sin bloquear el bucle interactivo.
    """
    global _procesando_voz, _stop_event, _tts_listo

    texto_limpio = _limpiar_texto_para_tts(texto)
    # Filtro de seguridad anti-ruido: no hablar si el texto resultante está vacío o solo contiene tokens residuales
    if not texto_limpio or texto_limpio.strip() in ("nn .", "nn.", "nn", ".", "", ". ."):
        return

    print(f"\n🏛️ Gaby > {texto_limpio}")

    # Si había una reproducción anterior activa, solicitar corte ordenado
    if _procesando_voz or _reproduciendo:
        interrumpir_voz()
        time.sleep(0.06)

    mi_turno = _siguiente_turno_voz()
    _stop_event.clear()
    _procesando_voz = True
    _registrar_latido_tts()

    t = threading.Thread(
        target=_sintetizar_y_reproducir,
        args=(texto_limpio, mi_turno),
        name="Gaby-TTS-Thread",
        daemon=True
    )
    t.start()


def iniciar_modulo_voz_en_segundo_plano():
    """Inicia la carga y el precalentamiento del motor de voz en segundo plano."""
    t = threading.Thread(target=inicializar_tts, name="Gaby-TTS-Init", daemon=True)
    t.start()