import os
import re
import ctypes
import threading
import time
import queue
from collections import deque
import numpy as np

try:
    import sounddevice as sd
    import soundfile as sf
    from faster_whisper import WhisperModel
    _DEPS_DISPONIBLES = True
except ImportError:
    _DEPS_DISPONIBLES = False

_stt_listo = False
_whisper_motor = None

# Cola para comunicarse con el hilo principal de cerebro.py
cola_eventos_audio = queue.Queue()

# --- Estado Push-to-Talk (Tecla M en ventana Gaby o Alt+M global) ---
_ptt_lock = threading.Lock()
_ptt_ui_activo = False
_ptt_chat_bloqueado = False
_VK_M = 0x4D        # Código virtual Win32 de la tecla 'M'
_VK_MENU = 0x12     # Código virtual Win32 de la tecla 'Alt'
_VK_CONTROL = 0x11  # Código virtual Win32 de la tecla 'Ctrl'


def set_ptt_ui_estado(activo: bool) -> None:
    """Actualiza el estado Push-to-Talk enviado por eventos keydown/keyup de la ventana UI."""
    global _ptt_ui_activo
    with _ptt_lock:
        _ptt_ui_activo = bool(activo)


def set_ptt_chat_bloqueado(bloqueado: bool) -> None:
    """Bloquea o habilita Push-to-Talk cuando el usuario está dentro de la vista de chat."""
    global _ptt_chat_bloqueado, _ptt_ui_activo
    with _ptt_lock:
        _ptt_chat_bloqueado = bool(bloqueado)
        if _ptt_chat_bloqueado:
            _ptt_ui_activo = False


def get_ptt_chat_bloqueado() -> bool:
    """Indica si Push-to-Talk está temporalmente bloqueado por foco/apertura del chat."""
    with _ptt_lock:
        return _ptt_chat_bloqueado


def _es_ventana_gaby_activa() -> bool:
    """Verifica con Win32 si la ventana actualmente en primer plano es la interfaz de Gaby."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return False
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        titulo = (buf.value or "").strip().upper()
        return (
            titulo == "GABY"
            or titulo == "GABY ARQUITECTA"
            or titulo.startswith("GABY -")
            or titulo.startswith("GABY ARQUITECTA")
            or "LOCALHOST:5000" in titulo
            or "127.0.0.1:5000" in titulo
            or "LOCALHOST:5050" in titulo
            or "127.0.0.1:5050" in titulo
        )
    except Exception:
        return False


def _esta_ptt_presionado() -> bool:
    """
    Devuelve True mientras Alen mantiene presionada la tecla M:
    0. Si _ptt_chat_bloqueado está activo (usuario escribiendo en el chat), devuelve False siempre.
    1. Si la UI de Gaby reportó keydown de 'M' (_ptt_ui_activo), o
    2. Si físicamente en Windows (GetAsyncKeyState) está presionada 'M' con la ventana de Gaby activa, o
    3. Si físicamente está presionado el atajo global 'Alt + M' desde cualquier aplicación.
    """
    with _ptt_lock:
        if _ptt_chat_bloqueado:
            return False
        if _ptt_ui_activo:
            return True

    if os.name != "nt":
        return False

    try:
        user32 = ctypes.windll.user32
        m_down = bool(user32.GetAsyncKeyState(_VK_M) & 0x8000)
        if not m_down:
            return False
        alt_down = bool(user32.GetAsyncKeyState(_VK_MENU) & 0x8000)
        ctrl_down = bool(user32.GetAsyncKeyState(_VK_CONTROL) & 0x8000)
        if ctrl_down:
            return False
        if alt_down:
            return True  # Atajo global Alt + M desde cualquier ventana
        return _es_ventana_gaby_activa()  # Tecla M sola cuando la ventana de Gaby tiene el foco
    except Exception:
        return False

_tts_mod_cache = None
_ui_mod_cache = None


def _obtener_mod_tts():
    global _tts_mod_cache
    if _tts_mod_cache is None:
        try:
            import herramientas.voz_tts as _mod
            _tts_mod_cache = _mod
        except Exception:
            return None
    return _tts_mod_cache


def _obtener_mod_ui():
    global _ui_mod_cache
    if _ui_mod_cache is None:
        try:
            import ui.server as _mod
            _ui_mod_cache = _mod
        except Exception:
            return None
    return _ui_mod_cache


def _esta_hablando_gaby() -> bool:
    """Consulta de forma segura si el motor de TTS está reproduciendo o generando audio."""
    mod = _obtener_mod_tts()
    if mod is None:
        return False
    try:
        return bool(mod.esta_hablando())
    except Exception:
        return False


def _obtener_inactividad_tts() -> float:
    """Consulta cuántos segundos lleva el motor TTS sin actividad de síntesis ni reproducción."""
    mod = _obtener_mod_tts()
    if mod is None:
        return 0.0
    try:
        return float(mod.obtener_segundos_inactividad_tts())
    except Exception:
        return 0.0

# Configuración de audio y modelo STT (CPU int8 para reservar 100% VRAM a TTS/LLM)
_SAMPLE_RATE = 16000       # Hz - estándar para Whisper
_BLOCK_SIZE = 1024         # Frames por bloque (~64 ms)
_SILENCIO_THRESHOLD = 0.006 # Umbral sensible para captar habla rápida o en voz baja
_SILENCIO_MAX_SEG = 2.5    # Segundos de silencio para cortar la grabación
_MIN_VOZ_FRAMES = 8        # Mínimo de frames con voz (evita capturar sonidos cortos)
_MODELO_STT_PRIMARIO = "large-v3-turbo"
_MODELO_STT_FALLBACK = "small"
_CPU_THREADS = min(12, max(4, (os.cpu_count() or 8) // 2))
_PRE_ROLL_BLOQUES = 6      # ~384 ms de memoria previa para no comer la primera sílaba al presionar [M]
_DEBUG = False             # Cambiar a True para ver detalles de transcripción


def inicializar_escucha():
    """Carga Whisper (large-v3-turbo con fallback a small) en CPU int8 usando múltiples hilos para máxima precisión en habla rápida sin usar VRAM."""
    global _whisper_motor, _stt_listo
    if not _DEPS_DISPONIBLES:
        print("⚠️ [Escucha] Faltan librerías: sounddevice o faster-whisper.")
        return
    try:
        print(f"👂 [Escucha] Cargando cerebro auditivo (Whisper '{_MODELO_STT_PRIMARIO}' en CPU int8, {_CPU_THREADS} hilos)...")
        _whisper_motor = WhisperModel(
            _MODELO_STT_PRIMARIO,
            device="cpu",
            compute_type="int8",
            cpu_threads=_CPU_THREADS,
        )
        _stt_listo = True
        print(f"✅ [Escucha] Motor Whisper '{_MODELO_STT_PRIMARIO}' listo en CPU.")
    except Exception as e_primario:
        print(f"⚠️ [Escucha] No se pudo cargar '{_MODELO_STT_PRIMARIO}' ({e_primario}). Activando fallback '{_MODELO_STT_FALLBACK}' en CPU...")
        try:
            _whisper_motor = WhisperModel(
                _MODELO_STT_FALLBACK,
                device="cpu",
                compute_type="int8",
                cpu_threads=_CPU_THREADS,
            )
            _stt_listo = True
            print(f"✅ [Escucha] Motor Whisper '{_MODELO_STT_FALLBACK}' listo en CPU.")
        except Exception as e:
            print(f"⚠️ [Escucha] Fallo crítico al inicializar Whisper: {e}")

def _grabar_hasta_silencio(max_segundos=10):
    """
    Graba audio desde el micrófono hasta detectar silencio prolongado.
    Devuelve un array de numpy con el audio grabado, o None si no hubo voz.
    """
    grabando = []
    frames_silencio = 0
    frames_voz = 0
    limite_silencio = int(_SAMPLE_RATE / _BLOCK_SIZE * _SILENCIO_MAX_SEG)
    limite_total = int(_SAMPLE_RATE / _BLOCK_SIZE * max_segundos)
    hubo_voz = False

    try:
        with sd.InputStream(samplerate=_SAMPLE_RATE, channels=1, dtype='float32',
                            blocksize=_BLOCK_SIZE) as stream:
            for _ in range(limite_total):
                bloque, _ = stream.read(_BLOCK_SIZE)
                amplitud = float(np.abs(bloque).mean())
                grabando.append(bloque.copy())

                if amplitud > _SILENCIO_THRESHOLD:
                    frames_voz += 1
                    frames_silencio = 0
                    hubo_voz = True
                else:
                    if hubo_voz:
                        frames_silencio += 1
                        if frames_silencio >= limite_silencio:
                            break  # Silencio detectado después de voz
    except Exception as e:
        print(f"⚠️ [Escucha] Error al acceder al micrófono: {e}")
        return None

    if not hubo_voz or frames_voz < _MIN_VOZ_FRAMES:
        return None  # Solo ruido o audio muy breve, no hay voz real

    return np.concatenate(grabando, axis=0)

# Prompt contextual para guiar el decodificador de Whisper hacia el vocabulario de Alen
_WHISPER_INITIAL_PROMPT = (
    "Gaby, Alen, GitHub, repositorio, clonar, commit, pull request, rama, "
    "Blueprint, Red Team, ATAM, TurnoYa, FacturasSRI, JuvoMOS, NestJS, Angular, "
    "Flutter, Kotlin, PostgreSQL, Prisma, OpenAPI, PowerShell, UTA."
)

# Alucinaciones clásicas de Whisper en español ante silencios o ruidos de micrófono
_ALUCINACIONES_WHISPER = (
    "amara.org",
    "subtítulos realizados",
    "subtitulos realizados",
    "subtítulos por la comunidad",
    "subtitulos por la comunidad",
    "gracias por ver el video",
    "gracias por ver este video",
    "gracias por ver",
    "suscríbete al canal",
    "suscribete al canal",
    "no olvides suscribirte",
    "copyright",
    "all rights reserved",
    "transcripción por",
    "transcripcion por",
)

# Correcciones fonéticas Spanglish frecuentes cuando Whisper transcribe en español
_REEMPLAZOS_FONETICOS_STT = [
    (re.compile(r"\b(?:guijab|git\s*jab|guit\s*jab|gui\s*jab|githab|git\s*hub|jid\s*jab)\b", re.IGNORECASE), "GitHub"),
    (re.compile(r"\b(?:bluprint|blu\s*print|blue\s*print)\b", re.IGNORECASE), "Blueprint"),
    (re.compile(r"\b(?:red\s*tim|red\s*tin|ret\s*tim|redteam)\b", re.IGNORECASE), "Red Team"),
    (re.compile(r"\b(?:pul\s*ricuest|pull\s*ricuest|pul\s*request)\b", re.IGNORECASE), "Pull Request"),
    (re.compile(r"\b(?:gabi|gabbi|gabby|javi)\b", re.IGNORECASE), "Gaby"),
    (re.compile(r"\b(?:alan|allen)\b", re.IGNORECASE), "Alen"),
    (re.compile(r"\b(?:turno\s*ya|turnolla)\b", re.IGNORECASE), "TurnoYa"),
    (re.compile(r"\b(?:facturas\s*sri|factura\s*sri)\b", re.IGNORECASE), "FacturasSRI"),
    (re.compile(r"\b(?:juvo\s*mos|jubo\s*mos|yubo\s*mos)\b", re.IGNORECASE), "JuvoMOS"),
    (re.compile(r"\b(?:nest\s*j\s*s|nes\s*js|nestjs)\b", re.IGNORECASE), "NestJS"),
    (re.compile(r"\b(?:postgre\s*s\s*q\s*l|posgres|postgres\s*sql)\b", re.IGNORECASE), "PostgreSQL"),
    (re.compile(r"\b(?:open\s*api|openapi)\b", re.IGNORECASE), "OpenAPI"),
    (re.compile(r"\b(?:flater|fluter)\b", re.IGNORECASE), "Flutter"),
    (re.compile(r"\b(?:pauer\s*shel|power\s*shel)\b", re.IGNORECASE), "PowerShell"),
    (re.compile(r"^\s*esto\s+vamos\s+(haciendo|hablando|viendo|trabajando|revisando)\b", re.IGNORECASE), r"¿qué estábamos \1"),
    (re.compile(r"\besto\s+vamos\s+(haciendo|hablando|viendo|trabajando|revisando)\b", re.IGNORECASE), r"estábamos \1"),
]

_MONOSILABOS_VALIDOS = {"sí", "si", "no", "ya", "ok", "ve", "ir"}
_POST_ROLL_BLOQUES = 4  # ~256 ms adicionales al soltar [M] para no cortar la última sílaba


def _corregir_fonetica_stt(texto: str) -> str:
    """Corrige deformaciones fonéticas de términos técnicos e ingleses transcritos en español."""
    if not texto:
        return ""
    resultado = texto
    for patron, reemplazo in _REEMPLAZOS_FONETICOS_STT:
        resultado = patron.sub(reemplazo, resultado)
    return re.sub(r"\s{2,}", " ", resultado).strip()


def _filtrar_ruido_y_realzar_voz(audio: np.ndarray) -> np.ndarray:
    """
    Aplica en el dominio de frecuencia (FFT con transición suave sin efecto Gibbs):
    1. Filtro pasa-altos (<80 Hz) para eliminar el zumbido grave de los ventiladores
       de la laptop y golpes de escritorio sin alterar los formantes vocales (e/a/o).
    2. Realce suave (+18% entre 2000 Hz y 5500 Hz) para dar nitidez a las consonantes
       rápidas (s, c, t, p, r, f).
    """
    if audio is None or len(audio) < 64:
        return audio

    n = len(audio)
    espectro = np.fft.rfft(audio)
    freqs = np.fft.rfftfreq(n, d=1.0 / _SAMPLE_RATE)

    ganancia = np.ones_like(freqs, dtype=np.float32)
    # 1. Atenuar retumbo grave de ventiladores (<80 Hz)
    mask_grave = freqs < 80.0
    ganancia[mask_grave] = np.clip((freqs[mask_grave] / 80.0) ** 2, 0.02, 1.0)
    # 2. Realzar banda de consonantes rápidas (1800 Hz - 5500 Hz) sin distorsionar vocales
    mask_consonantes = (freqs >= 1800.0) & (freqs <= 5500.0)
    ganancia[mask_consonantes] = 1.20

    filtrado = np.fft.irfft(espectro * ganancia, n=n)
    return filtrado.astype(np.float32)


def _normalizar_audio(audio_array, agregar_padding: bool = True, filtrar_ruido: bool = True):
    """
    Normaliza el volumen del audio calculando el percentil 98.5 sobre los frames
    activos de voz (para que el silencio del pre-roll/post-roll ni el clic mecánico
    de la tecla [M] distorsionen las vocales iniciales como '¿Qué estábamos...').
    """
    if audio_array is None or len(audio_array) == 0:
        return audio_array

    audio = np.asarray(audio_array, dtype=np.float32).reshape(-1)
    # 1. Eliminar desplazamiento DC del micrófono
    audio = audio - float(np.mean(audio))

    # 2. Calcular nivel de referencia sobre las muestras con voz activa
    abs_previo = np.abs(audio)
    muestras_activas = abs_previo[abs_previo > _SILENCIO_THRESHOLD]
    if len(muestras_activas) >= 32:
        ref_previo = float(np.percentile(muestras_activas, 98.5))
    else:
        ref_previo = float(np.percentile(abs_previo, 98.5))

    # Solo recortar transitorios mecánicos extremos (>2.2x el nivel de voz) sin aplastar vocales
    if ref_previo > 0.005:
        techo_pico = ref_previo * 2.2
        audio = np.clip(audio, -techo_pico, techo_pico).astype(np.float32)

    # 3. Filtrar zumbido grave del ventilador y realzar consonantes rápidas
    if filtrar_ruido and len(audio) >= 64:
        audio = _filtrar_ruido_y_realzar_voz(audio)

    # 4. Normalizar ganancia usando el percentil 98.5 de las muestras activas de voz
    abs_audio = np.abs(audio)
    activas_post = abs_audio[abs_audio > _SILENCIO_THRESHOLD]
    if len(activas_post) >= 32:
        ref_val = float(np.percentile(activas_post, 98.5))
    else:
        ref_val = float(np.percentile(abs_audio, 98.5))

    if ref_val <= 0.005:
        ref_val = float(np.max(abs_audio))

    if ref_val > 0.005:
        audio = np.clip((audio / ref_val) * 0.85, -0.95, 0.95).astype(np.float32)

    # 5. Padding acústico de 200ms al inicio y al final para que Silero VAD no
    #    recorte la primera consonante ni la última sílaba
    if agregar_padding:
        pad = np.zeros(int(_SAMPLE_RATE * 0.20), dtype=np.float32)
        audio = np.concatenate([pad, audio, pad])

    return audio


def _es_texto_valido(texto: str) -> bool:
    """Filtra falsas transcripciones (ruido, alucinaciones de subtítulos, sílabas sueltas)."""
    if not texto:
        return False

    texto_limpio = texto.strip()
    if not texto_limpio:
        return False

    texto_lower = texto_limpio.lower()
    for alucinacion in _ALUCINACIONES_WHISPER:
        if alucinacion in texto_lower:
            return False

    palabras = [p.strip(".,¿?¡!;:-") for p in texto_limpio.split() if p.strip(".,¿?¡!;:-")]
    if len(palabras) < 1:
        return False

    # Si es una sola palabra de 1-2 letras, solo permitir monosílabos reales de comando ("sí", "no", "ok", "ya")
    if len(palabras) == 1 and len(palabras[0]) <= 2:
        if palabras[0].lower() not in _MONOSILABOS_VALIDOS:
            return False

    # Rechazar si menos del 40% son caracteres alfabéticos
    letras = sum(1 for c in texto_limpio if c.isalpha() or c in "áéíóúñü ")
    if letras / max(len(texto_limpio), 1) < 0.4:
        return False
    return True


def _transcribir_audio(audio_array):
    """Transcribe un array de numpy usando faster-whisper con parámetros optimizados para habla rápida."""
    if not _stt_listo or _whisper_motor is None:
        return ""
    try:
        # Normalizar volumen por percentil 98.5, filtrar ventilador y añadir padding acústico
        audio_norm = _normalizar_audio(audio_array, agregar_padding=True, filtrar_ruido=True)
        if audio_norm is None or len(audio_norm) == 0:
            return ""

        # Transcribir con parámetros calibrados para habla rápida en español y Spanglish:
        #   beam_size=5 + patience=1.4: explora hipótesis fonéticas cuando Alen enlaza palabras rápido
        #   temperature=0.0: decodificación determinista
        #   initial_prompt: sesga el decodificador hacia nombres y términos técnicos de Alen
        #   vad_filter=True con threshold=0.25 y speech_pad_ms=400: evita que se coman sílabas suaves
        segmentos, _ = _whisper_motor.transcribe(
            audio_norm,
            beam_size=5,
            best_of=5,
            patience=1.4,
            temperature=0.0,
            language="es",
            task="transcribe",
            initial_prompt=_WHISPER_INITIAL_PROMPT,
            compression_ratio_threshold=2.4,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters=dict(
                threshold=0.15,              # Muy sensible para jamás cortar el inicio de una frase rápida ("¿Qué...")
                min_speech_duration_ms=50,   # Captura desde la primera sílaba corta
                min_silence_duration_ms=600, # No parte frases cuando hay micro-pausas al pensar
                speech_pad_ms=600,           # Colchón amplio de 600ms alrededor de la voz
            ),
        )
        texto = " ".join(s.text for s in segmentos).strip()
        texto = _corregir_fonetica_stt(texto)

        # Solo devolver texto si pasa el filtro de validez y anti-alucinaciones
        return texto if _es_texto_valido(texto) else ""
    except Exception:
        return ""


def _grabar_mientras_ptt(max_segundos: int = 120, pre_roll=None, stream_activo=None):
    """
    Graba audio continuamente desde el micrófono MIENTRAS la tecla M (o Alt+M)
    se mantenga presionada.
    - Si recibe `pre_roll` (~384ms previos) y `stream_activo`, arranca con 0ms de
      latencia sin perder la primera sílaba aunque Alen hable al mismo instante de pulsar [M].
    - Al soltar la tecla M, captura una cola breve (Post-Roll ~256ms) para no
      cortar la última sílaba y devuelve el audio grabado.
    """
    grabando = []
    frames_voz = 0
    post_roll_restante = _POST_ROLL_BLOQUES
    limite_total = int(_SAMPLE_RATE / _BLOCK_SIZE * max_segundos)

    if pre_roll and not _esta_hablando_gaby():
        for bloque_previo in pre_roll:
            grabando.append(bloque_previo.copy())
            if float(np.abs(bloque_previo).mean()) > _SILENCIO_THRESHOLD:
                frames_voz += 1

    mod_ui = _obtener_mod_ui()
    emitir_estado = getattr(mod_ui, "emitir_estado", lambda *a: None) if mod_ui else (lambda *a: None)
    emitir_amplitud = getattr(mod_ui, "emitir_amplitud", lambda *a: None) if mod_ui else (lambda *a: None)

    def _capturar_bucle(stream_obj):
        nonlocal frames_voz, post_roll_restante
        for _ in range(limite_total):
            # Protección anti-eco: si Gaby empieza a hablar, cortar de inmediato
            if _esta_hablando_gaby():
                break
            if not _esta_ptt_presionado():
                if not grabando or post_roll_restante <= 0:
                    break
                post_roll_restante -= 1
            else:
                post_roll_restante = _POST_ROLL_BLOQUES

            bloque, _ = stream_obj.read(_BLOCK_SIZE)
            amplitud = float(np.abs(bloque).mean())
            grabando.append(bloque.copy())
            if amplitud > _SILENCIO_THRESHOLD:
                frames_voz += 1
            # Hacer que el orbe reaccione suavemente a la voz de Alen mientras mantiene M
            emitir_amplitud(min(1.0, amplitud * 8.0))

    try:
        emitir_estado("escuchando")
        if stream_activo is not None:
            _capturar_bucle(stream_activo)
        else:
            with sd.InputStream(
                samplerate=_SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=_BLOCK_SIZE,
            ) as stream:
                _capturar_bucle(stream)
    except Exception as e:
        print(f"⚠️ [Escucha] Error al acceder al micrófono en modo PTT: {e}")
        return None
    finally:
        try:
            emitir_amplitud(0.0)
        except Exception:
            pass

    if not grabando or frames_voz < 2:
        return None

    return np.concatenate(grabando, axis=0)


_modo_consola_original = None


def _silenciar_eco_consola_win32(silenciar: bool) -> None:
    """Desactiva temporalmente ENABLE_ECHO_INPUT (0x0004) en Windows mientras se mantiene presionada [M]."""
    global _modo_consola_original
    if os.name != "nt":
        return
    try:
        kernel32 = ctypes.windll.kernel32
        h_stdin = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        if not h_stdin or h_stdin == -1:
            return
        modo_actual = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(h_stdin, ctypes.byref(modo_actual)):
            return
        if silenciar:
            if _modo_consola_original is None:
                _modo_consola_original = modo_actual.value
            # Desactivar ENABLE_ECHO_INPUT (0x0004) para que el CMD no pinte 'mmmmmm...'
            nuevo_modo = modo_actual.value & ~0x0004
            kernel32.SetConsoleMode(h_stdin, nuevo_modo)
        else:
            if _modo_consola_original is not None:
                kernel32.SetConsoleMode(h_stdin, _modo_consola_original)
                _modo_consola_original = None
    except Exception:
        pass


def _limpiar_eco_consola_ptt() -> None:
    """Limpia el buffer de consola y borra visualmente las letras 'm' repetidas si el CMD tenía el foco."""
    if os.name != "nt":
        return
    try:
        import msvcrt
        while msvcrt.kbhit():
            msvcrt.getwch()
    except Exception:
        pass
    try:
        kernel32 = ctypes.windll.kernel32
        h_stdin = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        if h_stdin and h_stdin != -1:
            kernel32.FlushConsoleInputBuffer(h_stdin)
    except Exception:
        pass
    _silenciar_eco_consola_win32(False)


def _es_error_transitorio_dispositivo_audio(exc: Exception) -> bool:
    """Detecta desconexiones temporales de Windows (suspensión, MME error 6 o cambio de salida)."""
    msg = str(exc or "").lower()
    marcadores = (
        "paerrorcode -9999",
        "paerrorcode -9996",
        "paerrorcode -9985",
        "mme error 6",
        "no driver installed",
        "device unavailable",
        "invalid device",
        "unanticipated host error",
    )
    return any(m in msg for m in marcadores)


def _reiniciar_portaudio_seguro() -> None:
    """Refresca la tabla de dispositivos de PortAudio si Gaby no está reproduciendo voz."""
    if sd is None or _esta_hablando_gaby():
        return
    try:
        sd._terminate()
        sd._initialize()
    except Exception:
        pass


def bucle_escucha_continua():
    """
    Bucle principal en modo Push-to-Talk (Walkie-Talkie con tecla M):
    - Mantiene un Pre-Buffer circular de ~384ms en memoria (que se descarta de inmediato
      si no se presiona [M] o si Gaby está hablando) para tener 0ms de latencia y nunca
      perder la primera palabra cuando Alen empieza a hablar rápido al presionar [M].
    - Al soltar 'M':
      1. Captura el Post-Roll (~256ms) para no cortar la última sílaba.
      2. Filtra ruido de ventilador, normaliza y transcribe con Whisper en CPU int8.
    """
    if not _stt_listo:
        return

    _WAKE_PREFIXES = [
        "oye gaby", "oye gabby", "oye gabi", "oye gabe",
        "hola gaby", "gaby", "gabby", "gabi", "gabe",
    ]

    mod_ui = _obtener_mod_ui()
    emitir_estado = getattr(mod_ui, "emitir_estado", lambda *a: None) if mod_ui else (lambda *a: None)
    emitir_mensaje = getattr(mod_ui, "emitir_mensaje", lambda *a: None) if mod_ui else (lambda *a: None)

    print("\n🎙️ [Push-to-Talk Instantáneo Activo] Pre-Buffer 384ms + Post-Roll 256ms listos.")
    print("   👉 Mantén presionada la tecla [M] en la ventana de Gaby (o [Alt + M] en cualquier app) para hablar; suéltala para enviar.")
    emitir_estado("durmiendo")

    pre_roll = deque(maxlen=_PRE_ROLL_BLOQUES)
    reconexion_pendiente = False
    ts_ultimo_aviso_mic = 0.0

    while True:
        try:
            with sd.InputStream(
                samplerate=_SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=_BLOCK_SIZE,
            ) as stream_caliente:
                if reconexion_pendiente:
                    reconexion_pendiente = False
                    print("  [Mic] 🔄 Dispositivo de micrófono reconectado y listo.", flush=True)
                while True:
                    if not _esta_ptt_presionado():
                        # Leer bloque hacia el pre-buffer circular para que si Alen presiona [M]
                        # en el siguiente instante no se pierda la primera sílaba
                        bloque_espera, _ = stream_caliente.read(_BLOCK_SIZE)
                        if _esta_hablando_gaby():
                            pre_roll.clear()
                        else:
                            pre_roll.append(bloque_espera.copy())
                        continue

                    # Silenciar eco de consola para que mantener [M] no imprima 'mmmmmm...'
                    _silenciar_eco_consola_win32(True)

                    # Si Gaby estaba hablando y Alen presiona M, callarla de inmediato y esperar
                    # hasta 180ms a que el reproductor libere _esta_hablando_gaby() antes de grabar
                    if _esta_hablando_gaby():
                        pre_roll.clear()
                        try:
                            mod_tts = _obtener_mod_tts()
                            if mod_tts is not None:
                                mod_tts.interrumpir_voz()
                            for _ in range(12):
                                if not _esta_hablando_gaby():
                                    break
                                time.sleep(0.015)
                        except Exception:
                            pass

                    print("\n🔴 [Mic ON] Escuchando... (Suelta [M] para terminar y enviar)", flush=True)
                    audio = _grabar_mientras_ptt(
                        max_segundos=120,
                        pre_roll=list(pre_roll),
                        stream_activo=stream_caliente,
                    )
                    pre_roll.clear()
                    _limpiar_eco_consola_ptt()
                    print("\r" + (" " * 110) + "\r⚪ [Mic OFF] Procesando voz...", flush=True)

                    if audio is None:
                        if not _esta_hablando_gaby():
                            emitir_estado("durmiendo")
                        continue

                    emitir_estado("pensando")
                    texto = _transcribir_audio(audio)

                    if not texto:
                        if not _esta_hablando_gaby():
                            emitir_estado("durmiendo")
                        continue

                    # Limpiar prefijo de wake word opcional por si Alen dice "Oye Gaby..." por costumbre
                    comando = texto.strip()
                    comando_lower = comando.lower()
                    for pref in _WAKE_PREFIXES:
                        if comando_lower.startswith(pref):
                            resto = comando[len(pref):].lstrip(" ,.¿?¡!")
                            if resto:
                                comando = resto
                            break

                    print(f"🗣️ Te escuché: '{comando}'", flush=True)
                    try:
                        emitir_mensaje("alen", comando)
                    except Exception:
                        pass
                    cola_eventos_audio.put(comando)

        except Exception as e:
            pre_roll.clear()
            ahora = time.time()
            if _es_error_transitorio_dispositivo_audio(e):
                reconexion_pendiente = True
                _reiniciar_portaudio_seguro()
                time.sleep(1.2)
            else:
                if ahora - ts_ultimo_aviso_mic > 15.0:
                    ts_ultimo_aviso_mic = ahora
                    print(f"  [Mic] ⚠️ Error recuperable en bucle Push-to-Talk: {e}")
                time.sleep(0.5)


def iniciar_modulo_escucha_en_segundo_plano():
    """Inicia la carga e hilo de escucha de forma no bloqueante."""
    def _iniciar():
        inicializar_escucha()
        if _stt_listo:
            bucle_escucha_continua()

    t = threading.Thread(target=_iniciar, daemon=True)
    t.start()
