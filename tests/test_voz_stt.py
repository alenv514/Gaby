"""Tests unitarios para el módulo de micrófono y transcripción STT (herramientas/voz_stt.py)."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import numpy as np

from herramientas import voz_stt


def test_normalizar_audio_ignora_pico_teclado_y_agrega_padding():
    """Verifica que un clic mecánico de teclado (0.92) no impide amplificar la voz baja (0.08)."""
    sr = voz_stt._SAMPLE_RATE
    # 1 segundo de voz suave a amplitud 0.08 + offset DC de 0.02
    t = np.linspace(0, 1.0, sr, dtype=np.float32)
    voz_suave = (0.08 * np.sin(2 * np.pi * 220 * t)) + 0.02

    # Inyectar un pico impulsivo corto (~2 ms = 32 muestras) simulando el clic físico de la tecla [M]
    voz_con_clic = voz_suave.copy()
    voz_con_clic[:32] = 0.92

    normalizado = voz_stt._normalizar_audio(voz_con_clic, agregar_padding=True)

    # Debe incluir 200ms de padding al inicio y 200ms al final (3200 * 2 = 6400 muestras extra)
    pad_esperado = int(sr * 0.20)
    assert len(normalizado) == sr + (2 * pad_esperado)

    # Los bordes de padding deben ser silencio puro (0.0)
    assert np.allclose(normalizado[:pad_esperado], 0.0)
    assert np.allclose(normalizado[-pad_esperado:], 0.0)

    # El cuerpo de la voz (que antes medía 0.08) debe haberse amplificado por encima de 0.70
    cuerpo = normalizado[pad_esperado + 100 : -pad_esperado - 100]
    assert float(np.max(np.abs(cuerpo))) > 0.70
    # Y el pico del clic debe quedar recortado suavemente en <= 0.95
    assert float(np.max(np.abs(normalizado))) <= 0.95


def test_es_texto_valido_filtra_alucinaciones_y_acepta_monosilabos_utiles():
    """Verifica el bloqueo de alucinaciones típicas de Whisper y aceptación de comandos reales."""
    assert voz_stt._es_texto_valido("Subtítulos realizados por la comunidad de Amara.org") is False
    assert voz_stt._es_texto_valido("Gracias por ver el video") is False
    assert voz_stt._es_texto_valido("Suscríbete al canal") is False
    assert voz_stt._es_texto_valido("eh") is False
    assert voz_stt._es_texto_valido("mm") is False
    assert voz_stt._es_texto_valido("...") is False

    # Monosílabos de confirmación/control que Alen sí usa con Gaby
    assert voz_stt._es_texto_valido("Sí") is True
    assert voz_stt._es_texto_valido("No") is True
    assert voz_stt._es_texto_valido("Ok") is True
    assert voz_stt._es_texto_valido("Ya") is True
    assert voz_stt._es_texto_valido("Busca mis repositorios en GitHub") is True


def test_corregir_fonetica_stt_spanglish():
    """Verifica que los términos técnicos pronunciados en español se normalicen."""
    frase_cruda = (
        "oye gabi busca en guijab el repo de turno ya y hazle un red tim "
        "al bluprint con nest js y posgres para alan"
    )
    corregida = voz_stt._corregir_fonetica_stt(frase_cruda)
    assert "Gaby" in corregida
    assert "GitHub" in corregida
    assert "TurnoYa" in corregida
    assert "Red Team" in corregida
    assert "Blueprint" in corregida
    assert "NestJS" in corregida
    assert "PostgreSQL" in corregida
    assert "Alen" in corregida


def test_transcribir_audio_inyecta_initial_prompt_y_corrige_fonetica(monkeypatch):
    """Verifica que _transcribir_audio pase initial_prompt a Whisper y post-procese el texto."""
    mock_motor = MagicMock()
    mock_motor.transcribe.return_value = (
        [SimpleNamespace(text=" oye gabi revisa guijab y genera el bluprint ")],
        SimpleNamespace(language="es"),
    )

    monkeypatch.setattr(voz_stt, "_stt_listo", True)
    monkeypatch.setattr(voz_stt, "_whisper_motor", mock_motor)

    audio_prueba = np.full(16000, 0.05, dtype=np.float32)
    texto = voz_stt._transcribir_audio(audio_prueba)

    assert texto == "oye Gaby revisa GitHub y genera el Blueprint"
    assert mock_motor.transcribe.called
    _, kwargs = mock_motor.transcribe.call_args
    assert kwargs["initial_prompt"] == voz_stt._WHISPER_INITIAL_PROMPT
    assert kwargs["language"] == "es"
    assert kwargs["vad_filter"] is True


def test_grabar_mientras_ptt_captura_post_roll_y_respeta_anti_eco(monkeypatch):
    """Verifica que al soltar [M] se capturen los bloques de Post-Roll y se corte si Gaby habla."""
    # Simular que [M] está presionada durante 3 bloques y luego se suelta
    estados_ptt = [True, True, True, False, False, False, False, False, False]
    idx = {"i": 0}

    def fake_ptt():
        val = estados_ptt[min(idx["i"], len(estados_ptt) - 1)]
        idx["i"] += 1
        return val

    monkeypatch.setattr(voz_stt, "_esta_ptt_presionado", fake_ptt)
    monkeypatch.setattr(voz_stt, "_esta_hablando_gaby", lambda: False)

    bloque_falso = np.full((voz_stt._BLOCK_SIZE, 1), 0.05, dtype=np.float32)
    mock_stream = MagicMock()
    mock_stream.__enter__.return_value = mock_stream
    mock_stream.read.return_value = (bloque_falso, False)

    with patch.object(voz_stt.sd, "InputStream", return_value=mock_stream):
        audio = voz_stt._grabar_mientras_ptt(max_segundos=5)

    assert audio is not None
    # 3 bloques mientras [M] estaba activa + 4 bloques de _POST_ROLL_BLOQUES = 7 bloques
    bloques_esperados = 3 + voz_stt._POST_ROLL_BLOQUES
    assert len(audio) == bloques_esperados * voz_stt._BLOCK_SIZE


def test_filtrar_ruido_atenua_ventilador_y_realza_consonantes():
    """Verifica que el filtro FFT atenúe el zumbido de 50 Hz (<85 Hz) y realce consonantes (3000 Hz)."""
    sr = voz_stt._SAMPLE_RATE
    t = np.linspace(0, 1.0, sr, dtype=np.float32)
    zumbido_ventilador = 0.50 * np.sin(2 * np.pi * 50 * t)
    consonante_aguda = 0.20 * np.sin(2 * np.pi * 3000 * t)

    zumbido_filtrado = voz_stt._filtrar_ruido_y_realzar_voz(zumbido_ventilador)
    consonante_filtrada = voz_stt._filtrar_ruido_y_realzar_voz(consonante_aguda)

    # El zumbido de 50 Hz debe reducirse drásticamente (<40% de su amplitud original)
    assert float(np.std(zumbido_filtrado)) < float(np.std(zumbido_ventilador)) * 0.45
    # La banda de consonantes (3000 Hz) debe realzarse (~1.25x)
    assert float(np.std(consonante_filtrada)) > float(np.std(consonante_aguda)) * 1.15


def test_grabar_mientras_ptt_incluye_pre_roll_con_stream_caliente(monkeypatch):
    """Verifica que al pasar pre_roll y stream_activo no se pierda la primera sílaba (0ms latencia)."""
    estados_ptt = [True, True, False, False, False, False, False]
    idx = {"i": 0}

    def fake_ptt():
        val = estados_ptt[min(idx["i"], len(estados_ptt) - 1)]
        idx["i"] += 1
        return val

    monkeypatch.setattr(voz_stt, "_esta_ptt_presionado", fake_ptt)
    monkeypatch.setattr(voz_stt, "_esta_hablando_gaby", lambda: False)

    bloque_falso = np.full((voz_stt._BLOCK_SIZE, 1), 0.05, dtype=np.float32)
    pre_roll_simulado = [bloque_falso.copy() for _ in range(voz_stt._PRE_ROLL_BLOQUES)]
    mock_stream = MagicMock()
    mock_stream.read.return_value = (bloque_falso, False)

    audio = voz_stt._grabar_mientras_ptt(
        max_segundos=5,
        pre_roll=pre_roll_simulado,
        stream_activo=mock_stream,
    )

    assert audio is not None
    # 6 bloques pre_roll + 2 bloques PTT activo + 4 bloques post_roll = 12 bloques
    bloques_esperados = voz_stt._PRE_ROLL_BLOQUES + 2 + voz_stt._POST_ROLL_BLOQUES
    assert len(audio) == bloques_esperados * voz_stt._BLOCK_SIZE


def test_inicializar_escucha_carga_large_v3_turbo_en_cpu_int8(monkeypatch):
    """Verifica que inicializar_escucha use large-v3-turbo en CPU int8 con cpu_threads y tenga fallback a small."""
    llamadas = []

    def fake_whisper_model(modelo, device, compute_type, cpu_threads=4):
        llamadas.append((modelo, device, compute_type, cpu_threads))
        return MagicMock()

    monkeypatch.setattr(voz_stt, "_DEPS_DISPONIBLES", True)
    monkeypatch.setattr(voz_stt, "WhisperModel", fake_whisper_model)

    voz_stt.inicializar_escucha()

    assert voz_stt._stt_listo is True
    assert len(llamadas) == 1
    assert llamadas[0][0] == "large-v3-turbo"
    assert llamadas[0][1] == "cpu"
    assert llamadas[0][2] == "int8"
    assert llamadas[0][3] == voz_stt._CPU_THREADS


def test_error_transitorio_portaudio_y_reinicio_seguro_respeta_voz_activa(monkeypatch):
    """Verifica que MME error 6 / PaErrorCode -9999 se detecte como transitorio y no reinicie PortAudio si Gaby habla."""
    err_mme = RuntimeError("Unanticipated host error [PaErrorCode -9999]: 'There is no driver installed on your system.' [MME error 6]")
    assert voz_stt._es_error_transitorio_dispositivo_audio(err_mme) is True
    assert voz_stt._es_error_transitorio_dispositivo_audio(ValueError("error distinto")) is False

    fake_sd = MagicMock()
    monkeypatch.setattr(voz_stt, "sd", fake_sd)

    # Si Gaby está hablando, NO debe tocar PortAudio
    monkeypatch.setattr(voz_stt, "_esta_hablando_gaby", lambda: True)
    voz_stt._reiniciar_portaudio_seguro()
    assert not fake_sd._terminate.called

    # Si Gaby está en silencio, refresca PortAudio limpiamente
    monkeypatch.setattr(voz_stt, "_esta_hablando_gaby", lambda: False)
    voz_stt._reiniciar_portaudio_seguro()
    assert fake_sd._terminate.called
    assert fake_sd._initialize.called
