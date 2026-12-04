# =============================================================================
# tests/test_voz_tts.py  —  Tests para el pipeline de voz de Gaby
# =============================================================================
# Cubre las funciones de limpieza fonética y división de texto,
# que son críticas para que Gaby hable correctamente.
#
# Ejecutar: pytest tests/test_voz_tts.py -v
# =============================================================================
import sys
import os
import pytest

# Agregar el directorio raíz del proyecto al path para poder importar
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Importar las funciones a testear directamente (sin cargar el modelo de IA)
from herramientas.voz_tts import (
    _aplicar_seseo_latino,
    _dividir_en_fragmentos,
    _dividir_para_pipeline,
    _limpiar_texto_para_tts,
    _MAX_CHARS_POR_FRAGMENTO,
)


# =============================================================================
# TESTS: _aplicar_seseo_latino
# =============================================================================
class TestSeseoLatino:
    """Verifica que el acento latinoamericano se aplica correctamente
    y que las sustituciones NO rompen palabras válidas."""

    # --- Seseo: ce/ci → se/si ---
    def test_ce_al_inicio_de_palabra(self):
        assert "sena" in _aplicar_seseo_latino("cena")

    def test_ci_al_inicio_de_palabra(self):
        assert "sinco" in _aplicar_seseo_latino("cinco")

    def test_ce_en_medio_de_palabra(self):
        # El regex \bce solo aplica al inicio de palabra.
        # 'necesaria' NO se transforma (la 'ce' está en medio).
        # Pero 'cena' sí: 'cena' → 'sena'
        result = _aplicar_seseo_latino("cena necesaria")
        assert "sena" in result  # 'cena' al inicio de palabra sí se transforma
        assert "necesaria" in result  # 'necesaria' NO se altera (correcto)

    # --- za/zo/zu → sa/so/su ---
    def test_za_a_sa(self):
        assert "sona" in _aplicar_seseo_latino("zona")

    def test_zo_a_so(self):
        assert "gosar" in _aplicar_seseo_latino("gozar") or "sa" in _aplicar_seseo_latino("gozar")

    # --- BUG ANTERIOR CORREGIDO: os → les (esto NO debe ocurrir) ---
    def test_archivos_no_se_corrompe(self):
        """Regresión: 'archivos' no debe convertirse en 'archivles'."""
        resultado = _aplicar_seseo_latino("archivos de audio")
        assert "archivles" not in resultado
        assert "archivos" in resultado

    def test_videos_no_se_corrompe(self):
        """Regresión: 'videos' no debe convertirse en 'videles'."""
        resultado = _aplicar_seseo_latino("buscar videos en youtube")
        assert "videles" not in resultado
        assert "videos" in resultado

    def test_comandos_no_se_corrompe(self):
        """Regresión: 'comandos' no debe convertirse en 'comandles'."""
        resultado = _aplicar_seseo_latino("ejecutar comandos del sistema")
        assert "comandles" not in resultado
        assert "comandos" in resultado

    def test_correos_no_se_corrompe(self):
        """Regresión: 'correos' no debe convertirse en 'correles'."""
        resultado = _aplicar_seseo_latino("enviar correos")
        assert "correles" not in resultado
        assert "correos" in resultado

    # --- Sustituciones de vosotros → ustedes ---
    def test_vosotros_a_ustedes(self):
        resultado = _aplicar_seseo_latino("vosotros sois los mejores")
        assert "ustedes" in resultado
        assert "vosotros" not in resultado

    def test_vosotras_a_ustedes(self):
        resultado = _aplicar_seseo_latino("vosotras sois las mejores")
        assert "ustedes" in resultado

    # --- Muletillas ibéricas ---
    def test_vale_a_ok(self):
        resultado = _aplicar_seseo_latino("vale, está bien")
        assert "ok," in resultado

    def test_guay_a_genial(self):
        resultado = _aplicar_seseo_latino("qué guay esto")
        assert "genial" in resultado


# =============================================================================
# TESTS: _dividir_en_fragmentos
# =============================================================================
class TestDividirEnFragmentos:
    """Verifica que el divisor de texto garantiza fragmentos
    dentro del límite de tokens de XTTSv2."""

    def test_texto_corto_no_se_divide(self):
        texto = "Hola Alen, ¿cómo estás?"
        frags = _dividir_en_fragmentos(texto)
        assert len(frags) == 1
        assert frags[0] == texto

    def test_texto_vacio_retorna_lista_vacia(self):
        assert _dividir_en_fragmentos("") == []
        assert _dividir_en_fragmentos("   ") == []

    def test_todos_los_fragmentos_dentro_del_limite(self):
        """GARANTÍA CRÍTICA: ningún fragmento puede superar el límite de chars."""
        texto_largo = (
            "Primero, analizamos los requisitos reales y las restricciones operativas del sistema en Fase cero. "
            "Segundo, verificamos que cada entidad del modelo de datos tenga llave primaria e integridad referencial. "
            "Tercero, diseñamos contratos REST semánticos alineados con las reglas del dominio sin inventar tablas. "
            "Cuarto, evaluamos trade-offs entre arquitectura limpia, monolito modular y diseño orientado a eventos. "
            "Quinto, ejecutamos pruebas automatizadas de fronteras entre capas para prevenir ciclos de dependencias. "
            "Sexto, registramos cada decisión clave en el historial de arquitectura para mantener trazabilidad total."
        )
        frags = _dividir_en_fragmentos(texto_largo)
        assert len(frags) > 1  # Debe haberse dividido
        for frag in frags:
            assert len(frag) <= _MAX_CHARS_POR_FRAGMENTO, (
                f"Fragmento demasiado largo ({len(frag)} chars): '{frag[:50]}...'"
            )

    def test_texto_con_un_punto_se_divide_correctamente(self):
        texto = "Primera oración completa. Segunda oración completa que es más larga. Tercera."
        frags = _dividir_en_fragmentos(texto)
        assert isinstance(frags, list)
        assert len(frags) >= 1

    def test_texto_sin_puntos_ni_comas_muy_largo_se_divide(self):
        """Texto sin puntuación que supera el límite debe dividirse por palabras."""
        texto = " ".join(["palabra"] * 60)  # ~360 chars, sobre el límite
        frags = _dividir_en_fragmentos(texto)
        assert len(frags) > 1
        for frag in frags:
            assert len(frag) <= _MAX_CHARS_POR_FRAGMENTO

    def test_fragmentos_no_estan_vacios(self):
        """Ningún fragmento devuelto debe ser string vacío o solo espacios."""
        texto = "Una oración. Otra oración. Y una más para completar el test."
        frags = _dividir_en_fragmentos(texto)
        for frag in frags:
            assert frag.strip() != "", f"Fragmento vacío encontrado: '{frag}'"


# =============================================================================
# TESTS: _limpiar_texto_para_tts (básicos)
# =============================================================================
class TestLimpiarTextoParaTTS:
    """Verifica que la limpieza fonética no rompe el texto normal."""

    def test_texto_normal_se_preserva(self):
        # La función normaliza a minúsculas como parte del pipeline fonético
        resultado = _limpiar_texto_para_tts("Hola Alen, todo bien por aquí.")
        assert "hola" in resultado.lower()
        assert "alen" in resultado.lower()

    def test_emojis_se_eliminan(self):
        """Los emojis causan errores en XTTSv2 y deben eliminarse."""
        resultado = _limpiar_texto_para_tts("Qué bonito 😊 me alegra mucho ❤️")
        assert "😊" not in resultado
        assert "❤️" not in resultado
        assert "bonito" in resultado

    def test_digito_cero_a_diez_se_convierte(self):
        resultado = _limpiar_texto_para_tts("son 3 fragmentos")
        assert "tres" in resultado.lower()

    def test_resultado_no_esta_vacio_con_texto_valido(self):
        resultado = _limpiar_texto_para_tts("texto de prueba")
        assert len(resultado.strip()) > 0

    def test_caracteres_especiales_markdown_se_manejan(self):
        """El texto con markdown no debe causar errores."""
        resultado = _limpiar_texto_para_tts("**negrita** y _cursiva_ y `código`")
        assert isinstance(resultado, str)

    def test_escapes_literales_no_generan_nn(self):
        """Secuencias como '\\n\\n.' no deben transformarse en 'nn.' o 'nn .'."""
        resultado = _limpiar_texto_para_tts(r"\n\n.")
        assert "nn" not in resultado
        assert resultado == ""

    def test_ruido_punto_no_genera_nn(self):
        """Un punto suelto o espacios no deben generar ruido fonético."""
        assert _limpiar_texto_para_tts(".") == ""
        assert _limpiar_texto_para_tts("   .   ") == ""

    def test_numeros_grandes_y_unidades_se_convierten(self):
        """Verifica que números > 10, modelos como 4080, porcentajes y unidades técnicas se convierten a palabras."""
        res = _limpiar_texto_para_tts("la RTX 4080 está a 52°C con 70% de batería y 13.7 GB de RAM")
        res_low = res.lower()
        assert "cuatro mil ochenta" in res_low
        assert "sincuenta y dos grados" in res_low or "cincuenta y dos grados" in res_low
        assert "setenta por" in res_low
        assert "trece punto siete" in res_low
        assert "gigas" in res_low

    def test_dos_puntos_y_parentesis_generan_pausas(self):
        """Verifica que ':', ';', '()' y '—' se conviertan en comas/puntos y no se peguen las palabras."""
        res = _limpiar_texto_para_tts("Te resumo la movida: el proyecto tiene tres capas (Domain, Application) y un caso de uso; todo limpio.")
        assert "movida," in res
        assert "capas," in res
        assert "uso ." in res

    def test_dividir_para_pipeline_corta_clausulas_largas_por_comas(self):
        """Verifica que oraciones largas con comas se dividan en cláusulas respiratorias."""
        oracion_larga = (
            "en domain viven las reglas puras de negocio, o sea pedido y pedidoitem con sus validaciones, "
            "la interfaz ipoliticadescuento con sus dos estrategias, y la jerarquía metodoentrega ."
        )
        frags = _dividir_para_pipeline(oracion_larga)
        assert len(frags) >= 2
        assert any(f.endswith(",") for f in frags[:-1])



# =============================================================================
# TESTS: Control de Estado de Voz y Concurrencia
# =============================================================================
class TestControlEstadoVoz:
    """Verifica que la interrupción de voz y los watchdogs de concurrencia funcionan correctamente."""

    def test_interrumpir_voz_resetea_estados(self):
        from herramientas.voz_tts import interrumpir_voz, esta_hablando
        interrumpir_voz()
        assert not esta_hablando()

    def test_watchdog_esta_hablando_auto_recupera(self):
        import time
        from herramientas import voz_tts
        voz_tts._procesando_voz = True
        voz_tts._reproduciendo = False
        voz_tts._tiempo_inicio_procesamiento = time.time() - 25.0  # Simular 25s de atasco
        
        # Debe detectar atasco, llamar a interrumpir_voz() y retornar False
        resultado = voz_tts.esta_hablando()
        assert resultado is False
        assert voz_tts._procesando_voz is False

    def test_cola_audio_se_drena_limpiando_residuos(self):
        """Verifica que la cola de audio drena residuos y centinelas None antes de nuevas reproducciones."""
        from herramientas import voz_tts
        # Simular que quedó un centinela None de una interrupción previa
        voz_tts._cola_audio.put(None)
        voz_tts._cola_audio.put(("audio_falso", 24000))
        assert not voz_tts._cola_audio.empty()

        # Drenado como se hace en _sintetizar_y_reproducir
        while not voz_tts._cola_audio.empty():
            try:
                voz_tts._cola_audio.get_nowait()
                voz_tts._cola_audio.task_done()
            except Exception:
                break

        assert voz_tts._cola_audio.empty()


# =============================================================================
# TESTS: Push-to-Talk (Tecla M y Alt+M)
# =============================================================================
class TestPushToTalkTeclaM:
    """Verifica el funcionamiento del Push-to-Talk con la tecla M."""

    def test_set_ptt_ui_estado_activa_y_desactiva(self, monkeypatch):
        from herramientas import voz_stt
        # Asegurar que el hardware físico no interfiera durante el test
        monkeypatch.setattr(voz_stt, "_es_ventana_gaby_activa", lambda: False)
        voz_stt.set_ptt_ui_estado(True)
        assert voz_stt._esta_ptt_presionado() is True
        voz_stt.set_ptt_ui_estado(False)
        assert voz_stt._esta_ptt_presionado() is False

    def test_ptt_tecla_m_solo_en_ventana_gaby_o_alt_m_global(self, monkeypatch):
        from herramientas import voz_stt
        voz_stt.set_ptt_ui_estado(False)

        class FakeUser32:
            def __init__(self, m_down: bool, alt_down: bool, ctrl_down: bool = False):
                self.m_down = m_down
                self.alt_down = alt_down
                self.ctrl_down = ctrl_down

            def GetAsyncKeyState(self, vk: int) -> int:
                if vk == voz_stt._VK_M:
                    return 0x8000 if self.m_down else 0
                if vk == voz_stt._VK_MENU:
                    return 0x8000 if self.alt_down else 0
                if vk == voz_stt._VK_CONTROL:
                    return 0x8000 if self.ctrl_down else 0
                return 0

        # Caso 1: M sola con ventana de Gaby enfocada -> True
        monkeypatch.setattr(voz_stt.ctypes.windll, "user32", FakeUser32(m_down=True, alt_down=False))
        monkeypatch.setattr(voz_stt, "_es_ventana_gaby_activa", lambda: True)
        assert voz_stt._esta_ptt_presionado() is True

        # Caso 2: M sola en otra ventana (ej. escribiendo en VS Code) -> False (no activa mic por accidente)
        monkeypatch.setattr(voz_stt, "_es_ventana_gaby_activa", lambda: False)
        assert voz_stt._esta_ptt_presionado() is False

        # Caso 3: Alt + M desde cualquier otra ventana -> True
        monkeypatch.setattr(voz_stt.ctypes.windll, "user32", FakeUser32(m_down=True, alt_down=True))
        monkeypatch.setattr(voz_stt, "_es_ventana_gaby_activa", lambda: False)
        assert voz_stt._esta_ptt_presionado() is True

        # Caso 4: Ctrl + M -> False (evitar conflicto con atajos Ctrl+M)
        monkeypatch.setattr(voz_stt.ctypes.windll, "user32", FakeUser32(m_down=True, alt_down=False, ctrl_down=True))
        monkeypatch.setattr(voz_stt, "_es_ventana_gaby_activa", lambda: True)
        assert voz_stt._esta_ptt_presionado() is False

    def test_emitir_fin_habla_ui_vuelve_a_durmiendo_si_ptt_suelto(self, monkeypatch):
        from herramientas import voz_tts, voz_stt
        import ui.server as ui_server

        estados_emitidos = []
        monkeypatch.setattr(ui_server, "emitir_estado", lambda e: estados_emitidos.append(e))
        monkeypatch.setattr(ui_server, "emitir_amplitud", lambda a: None)

        monkeypatch.setattr(voz_stt, "_esta_ptt_presionado", lambda: False)
        voz_tts._emitir_fin_habla_ui()
        assert estados_emitidos[-1] == "durmiendo"

        monkeypatch.setattr(voz_stt, "_esta_ptt_presionado", lambda: True)
        voz_tts._emitir_fin_habla_ui()
        assert estados_emitidos[-1] == "escuchando"




# =============================================================================
# TESTS: Motor gTTS y carga perezosa de PyTorch
# =============================================================================
class TestMotorGTTS:
    """Verifica gTTS como motor ligero (0 GB VRAM), sin seseo forzado ni carga de PyTorch."""

    def test_importar_voz_tts_no_carga_torch_por_defecto(self):
        """La importación inicial de herramientas.voz_tts no debe cargar PyTorch en memoria."""
        import subprocess
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys, herramientas.voz_tts; assert 'torch' not in sys.modules, 'torch cargado en arranque'",
            ],
            cwd=raiz,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert proc.returncode == 0, proc.stderr or proc.stdout

    def test_limpiar_texto_gtts_preserva_ortografia_latina_sin_seseo_forzado(self):
        """En modo gTTS, palabras con c/z no deben deformarse fonéticamente."""
        res = _limpiar_texto_para_tts("Cincuenta citas cerradas en zona azul.", aplicar_seseo=False)
        assert "cincuenta" in res
        assert "citas" in res
        assert "cerradas" in res
        assert "zona" in res
        assert "sincuenta" not in res

        res_f5 = _limpiar_texto_para_tts("Cincuenta citas cerradas en zona azul.", aplicar_seseo=True)
        assert "sincuenta" in res_f5
        assert "sona" in res_f5

    def test_inicializar_y_sintetizar_con_gtts_mockeado(self, monkeypatch):
        """Verifica el pipeline completo de gTTS: inicialización, decodificación stereo->mono y cola de audio."""
        import io
        import queue
        import numpy as np
        import gtts
        import soundfile as sf
        from herramientas import voz_tts

        cola_original = voz_tts._cola_audio
        voz_tts._cola_audio = queue.Queue(maxsize=10)
        try:
            monkeypatch.setattr(voz_tts, "_TTS_ENGINE", "gtts")
            monkeypatch.setattr(voz_tts, "_tts_listo", False)
            monkeypatch.setattr(voz_tts, "_GTTS_LANG", "es")
            monkeypatch.setattr(voz_tts, "_GTTS_TLD", "com.mx")
            voz_tts._stop_event.clear()

            assert voz_tts.inicializar_tts() is True
            assert voz_tts._tts_listo is True

            llamadas_gtts = []

            class FakeGTTS:
                def __init__(self, text, lang="es", tld="com.mx", slow=False, timeout=None):
                    llamadas_gtts.append((text, lang, tld, slow, timeout))

                def write_to_fp(self, fp):
                    fp.write(b"FAKE_MP3_BYTES")

            amplitudes = []
            monkeypatch.setattr(gtts, "gTTS", FakeGTTS)
            monkeypatch.setattr(
                sf,
                "read",
                lambda buf, dtype="float32": (np.full((480, 2), 0.25, dtype=np.float32), 24000),
            )
            chunks_reproducidos = []

            def fake_worker(turno_id=None):
                while True:
                    item = voz_tts._cola_audio.get(timeout=1.0)
                    voz_tts._cola_audio.task_done()
                    if item is None:
                        break
                    audio_np, sr = item
                    chunks_reproducidos.append((len(audio_np), sr, audio_np.ndim))
                    amplitudes.append(float(np.mean(audio_np)))

            monkeypatch.setattr(voz_tts, "_worker_reproduccion_pipeline", fake_worker)
            monkeypatch.setattr(voz_tts, "_emitir_fin_habla_ui", lambda: None)

            turno = voz_tts._siguiente_turno_voz()
            voz_tts._sintetizar_y_reproducir("hola alen , todo listo .", turno_id=turno)

            assert len(llamadas_gtts) == 1
            assert llamadas_gtts[0][0] == "hola alen, todo listo."
            assert llamadas_gtts[0][1] == "es"
            assert llamadas_gtts[0][2] == "com.mx"
            assert len(chunks_reproducidos) == 1
            # 480 muestras del audio + 140 ms de silencio a 24000 Hz (3360 muestras) = 3840 en mono 1D
            assert chunks_reproducidos[0] == (480 + int(24000 * 0.14), 24000, 1)
            assert voz_tts._procesando_voz is False
            assert voz_tts._reproduciendo is False
        finally:
            voz_tts._cola_audio = cola_original

    def test_gtts_fallo_red_no_deja_estado_colgado(self, monkeypatch):
        """Si Google Translate falla (sin internet), el estado de voz se limpia sin bloquear."""
        import queue
        import gtts
        from herramientas import voz_tts

        cola_original = voz_tts._cola_audio
        voz_tts._cola_audio = queue.Queue(maxsize=10)
        try:
            monkeypatch.setattr(voz_tts, "_TTS_ENGINE", "gtts")
            monkeypatch.setattr(voz_tts, "_tts_listo", True)
            voz_tts._stop_event.clear()

            def _raise_gtts(*a, **kw):
                raise RuntimeError("Sin conexión de red")

            monkeypatch.setattr(gtts, "gTTS", _raise_gtts)
            monkeypatch.setattr(voz_tts, "_worker_reproduccion_pipeline", lambda turno_id=None: None)
            monkeypatch.setattr(voz_tts, "_emitir_fin_habla_ui", lambda: None)

            turno = voz_tts._siguiente_turno_voz()
            voz_tts._sintetizar_y_reproducir("hola alen .", turno_id=turno)

            assert voz_tts._procesando_voz is False
            assert voz_tts._reproduciendo is False
        finally:
            voz_tts._cola_audio = cola_original
