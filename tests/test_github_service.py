# =============================================================================
# tests/test_github_service.py — Pruebas Unitarias de Integración con GitHub
# =============================================================================
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import herramientas
from herramientas.github_service import (
    _sanear_secretos,
    clonar_repositorio_github,
    consultar_repositorios_github,
    consultar_usuario_github,
    crear_repositorio_github,
    subir_cambios_github,
    DEFINICION_HERRAMIENTAS,
    TOOLS_MAP,
)


def test_sanear_secretos_oculta_tokens():
    """Verifica que cualquier token ghp_ o personalizado quede enmascarado."""
    texto = "Error al conectar a https://ghp_1234567890abcdefghijklmnop@github.com/alenv514/repo.git"
    limpio = _sanear_secretos(texto, "ghp_1234567890abcdefghijklmnop")
    assert "ghp_" not in limpio
    assert "***TOKEN_OCULTO***" in limpio


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("", "alenv514"))
def test_acciones_escritura_sin_token_devuelven_guia(mock_cred):
    """Verifica que crear repo o hacer push sin token muestre la guía amigable."""
    res_crear = crear_repositorio_github("nuevo_repo")
    res_push = subir_cambios_github(".")
    assert "[CONFIGURACIÓN REQUERIDA]" in res_crear
    assert "GITHUB_TOKEN" in res_crear
    assert "[CONFIGURACIÓN REQUERIDA]" in res_push


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_test", "alenv514"))
@patch("requests.get")
def test_consultar_usuario_github_mock(mock_get, mock_cred):
    """Verifica el formateo del perfil de GitHub."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "login": "alenv514",
        "name": "Alen",
        "bio": "Software Architecture & AI",
        "public_repos": 12,
        "followers": 5,
        "following": 8,
        "html_url": "https://github.com/alenv514",
    }
    mock_get.return_value = mock_resp

    salida = consultar_usuario_github()
    assert "[PERFIL DE GITHUB]: @alenv514 (Autenticado (Token activo))" in salida
    assert "Repositorios públicos: 12" in salida


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_test", "alenv514"))
@patch("requests.get")
def test_consultar_repositorios_github_mock(mock_get, mock_cred):
    """Verifica el listado de repositorios públicos y privados."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [
        {
            "name": "gaby-assistant",
            "private": True,
            "language": "Python",
            "description": "Asistente autónoma JARVIS",
            "updated_at": "2026-10-21T15:00:00Z",
            "html_url": "https://github.com/alenv514/gaby-assistant",
        }
    ]
    mock_get.return_value = mock_resp

    salida = consultar_repositorios_github()
    assert "gaby-assistant [Privado | Python]" in salida
    assert "Asistente autónoma JARVIS" in salida


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_test", "alenv514"))
@patch("requests.post")
def test_crear_repositorio_github_mock(mock_post, mock_cred):
    """Verifica la creación de un nuevo repositorio remoto vía POST /user/repos."""
    mock_resp = MagicMock()
    mock_resp.status_code = 201
    mock_resp.json.return_value = {
        "name": "sistema-reservas",
        "private": True,
        "html_url": "https://github.com/alenv514/sistema-reservas",
        "clone_url": "https://github.com/alenv514/sistema-reservas.git",
    }
    mock_post.return_value = mock_resp

    salida = crear_repositorio_github("sistema-reservas", "Sistema UTA", privado=True)
    assert "[OK] Repositorio 'sistema-reservas' (Privado) creado exitosamente" in salida
    assert "https://github.com/alenv514/sistema-reservas.git" in salida


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("", "alenv514"))
@patch("subprocess.run")
def test_clonar_repositorio_github_mock(mock_run, mock_cred, tmp_path: Path):
    """Verifica la invocación de git clone hacia una carpeta temporal con timeout=180."""
    mock_run.return_value = MagicMock(returncode=0, stderr="")
    salida = clonar_repositorio_github("mi-repo", ruta_destino=str(tmp_path))
    assert "[OK] Repositorio 'mi-repo' clonado exitosamente" in salida
    assert mock_run.called
    assert mock_run.call_args.kwargs.get("timeout") == 180


def test_git_auth_por_cabecera_no_expone_token_en_url():
    """El token viaja por http.extraHeader (Base64) y nunca dentro de la URL del remoto."""
    from herramientas.github_service import _git_auth_args
    args = _git_auth_args("ghp_fake_token_test")
    assert args[0] == "-c" and args[1].startswith("http.https://github.com/.extraHeader=AUTHORIZATION: basic ")
    assert "ghp_fake_token_test" not in args[1]
    assert _git_auth_args("") == []


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_test", "alenv514"))
@patch("subprocess.run")
def test_publicar_archivo_commit_y_push_solo_del_md(mock_run, mock_cred, tmp_path: Path):
    from herramientas.github_service import publicar_archivo_en_repo_github
    (tmp_path / ".git").mkdir()
    md = tmp_path / "Blueprint_X.md"
    md.write_text("# x", encoding="utf-8")

    def fake(cmd, **kw):
        out = "https://github.com/alenv514/X.git" if cmd[:3] == ["git", "remote", "get-url"] else "main"
        return MagicMock(returncode=0, stdout=out, stderr="")

    mock_run.side_effect = fake
    res = publicar_archivo_en_repo_github(md)
    assert "[OK]" in res and "ghp_" not in res
    cmds = [c.args[0] for c in mock_run.call_args_list]
    assert ["git", "add", "--", "Blueprint_X.md"] in cmds
    assert any(c[:2] == ["git", "commit"] and c[-2:] == ["--", "Blueprint_X.md"] for c in cmds)
    push = next(c for c in cmds if "push" in c)
    assert "https://github.com/alenv514/X.git" not in push and push[-2:] == ["origin", "main"]


def test_watchdog_tts_latido_inteligente():
    """Verifica que el Watchdog de voz no corte mientras haya latidos recientes y sí corte si lleva >25s inactivo."""
    import time
    import herramientas.voz_tts as tts

    try:
        tts._procesando_voz = True
        tts._reproduciendo = False
        tts._registrar_latido_tts()

        # Latido recién registrado -> inactividad casi 0s -> sigue hablando sin cortar
        assert tts.obtener_segundos_inactividad_tts() < 2.0
        assert tts.esta_hablando() is True

        # Simular congelamiento real de 30s sin latidos ni reproducción
        tts._ultimo_latido_tts = time.time() - 30.0
        tts._tiempo_inicio_procesamiento = time.time() - 30.0
        assert tts.obtener_segundos_inactividad_tts() >= 29.0
        with patch.object(tts, "interrumpir_voz", wraps=tts.interrumpir_voz) as mock_int:
            assert tts.esta_hablando() is False
            assert mock_int.called
    finally:
        tts._procesando_voz = False
        tts._reproduciendo = False
        tts._ultimo_latido_tts = 0.0
        tts._tiempo_inicio_procesamiento = 0.0


def test_registro_en_herramientas_init():
    """Verifica que las herramientas de GitHub (incluida buscar_repositorio_github) estén registradas globalmente."""
    esperadas = [
        "consultar_usuario_github",
        "consultar_repositorios_github",
        "buscar_repositorio_github",
        "crear_repositorio_github",
        "clonar_repositorio_github",
        "subir_cambios_github",
    ]
    nombres_schemas = [s["function"]["name"] for s in DEFINICION_HERRAMIENTAS]
    for nombre in esperadas:
        assert nombre in TOOLS_MAP
        assert nombre in herramientas.HERRAMIENTAS_MAP
        assert nombre in nombres_schemas


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_test", "alenv514"))
@patch("requests.get")
def test_busqueda_inteligente_difusa_repositorios_github(mock_get, mock_cred):
    """Verifica que si el usuario se equivoca en el nombre del repo ('facutras', 'trunoya'), se sugieran las opciones correctas."""
    from herramientas.github_service import buscar_repositorio_github

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [
        {
            "name": "FacturasSRI-Ecuador",
            "private": True,
            "language": "C#",
            "description": "Sistema de facturación electrónica del SRI",
            "updated_at": "2026-10-25T12:00:00Z",
            "html_url": "https://github.com/alenv514/FacturasSRI-Ecuador",
        },
        {
            "name": "TurnoYa-Backend",
            "private": True,
            "language": "TypeScript",
            "description": "API de agendamiento y reservas multi-tenant",
            "updated_at": "2026-10-30T12:00:00Z",
            "html_url": "https://github.com/alenv514/TurnoYa-Backend",
        },
        {
            "name": "PuntoDeVenta-Blazor",
            "private": False,
            "language": "C#",
            "description": "POS en Blazor Server",
            "updated_at": "2026-10-20T12:00:00Z",
            "html_url": "https://github.com/alenv514/PuntoDeVenta-Blazor",
        },
    ]
    mock_get.return_value = mock_resp

    # 1. Error de escritura en 'facutras sri' -> debe sugerir FacturasSRI-Ecuador
    res_typo = buscar_repositorio_github("facutras sri")
    assert "FacturasSRI-Ecuador" in res_typo
    assert "similitud" in res_typo

    # 2. Filtro con error en consultar_repositorios_github ('truno ya') -> sugiere TurnoYa-Backend
    res_filtro = consultar_repositorios_github(filtro="truno ya")
    assert "TurnoYa-Backend" in res_filtro
    assert "coincidencia" in res_filtro


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_test", "alenv514"))
@patch("requests.get")
@patch("subprocess.run")
def test_clonar_repo_con_nombre_equivocado_sugiere_opciones(mock_run, mock_get, mock_cred, tmp_path: Path):
    """Verifica que si git clone falla porque el nombre tiene un typo, consulte el catálogo y sugiera los repos parecidos."""
    mock_run.return_value = MagicMock(returncode=128, stderr="fatal: repository not found")
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [
        {
            "name": "TurnoYa-Backend",
            "private": True,
            "language": "TypeScript",
            "description": "Reservas",
            "html_url": "https://github.com/alenv514/TurnoYa-Backend",
        },
        {
            "name": "FacturasSRI",
            "private": True,
            "language": "C#",
            "description": "Facturación",
            "html_url": "https://github.com/alenv514/FacturasSRI",
        },
    ]
    mock_get.return_value = mock_resp

    salida = clonar_repositorio_github("trunoya-bakend", ruta_destino=str(tmp_path))
    assert "[NO ENCONTRADO]" in salida
    assert "BÚSQUEDA INTELIGENTE" in salida
    assert "TurnoYa-Backend" in salida


def test_todos_los_parametros_schemas_github_declaran_type():
    for entry in DEFINICION_HERRAMIENTAS:
        props = entry["function"]["parameters"]["properties"]
        for nombre_param, meta in props.items():
            assert "type" in meta, f"Falta 'type' en {entry['function']['name']}.{nombre_param}"


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_test", "alenv514"))
@patch("herramientas.github_service.crear_repositorio_github", return_value="[ERROR] GitHub rechazó la creación (HTTP 403): Forbidden")
@patch("subprocess.run")
def test_subir_cambios_github_aborta_si_falla_crear_remoto(mock_run, _mock_crear, _mock_cred, tmp_path: Path):
    (tmp_path / ".git").mkdir()

    def fake_git(cmd, **kw):
        if cmd[:3] == ["git", "status", "--porcelain"]:
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[:3] == ["git", "branch", "--show-current"]:
            return MagicMock(returncode=0, stdout="main", stderr="")
        if cmd[:4] == ["git", "remote", "get-url", "origin"]:
            return MagicMock(returncode=2, stdout="", stderr="No such remote")
        return MagicMock(returncode=0, stdout="", stderr="")

    mock_run.side_effect = fake_git
    res = subir_cambios_github(str(tmp_path))
    assert res.startswith("[ERROR]")
    assert "HTTP 403" in res
    cmds = [c.args[0] for c in mock_run.call_args_list]
    assert not any("push" in c for c in cmds)


@patch("herramientas.github_service._obtener_credenciales_github", return_value=("ghp_fake_token_test", "alenv514"))
@patch("herramientas.github_service.requests.post")
@patch("subprocess.run")
def test_crear_pr_aborta_antes_de_post_si_falla_git_push(mock_run, mock_post, _mock_cred, tmp_path: Path):
    from herramientas.github_service import crear_pull_request_github

    (tmp_path / ".git").mkdir()

    def fake_git(cmd, **kw):
        if cmd[:3] == ["git", "branch", "--show-current"]:
            return MagicMock(returncode=0, stdout="feat/nueva", stderr="")
        if cmd[:4] == ["git", "remote", "get-url", "origin"]:
            return MagicMock(returncode=0, stdout="https://github.com/alenv514/demo.git", stderr="")
        if "push" in cmd:
            return MagicMock(returncode=1, stdout="", stderr="rejected: non-fast-forward")
        return MagicMock(returncode=0, stdout="", stderr="")

    mock_run.side_effect = fake_git
    res = crear_pull_request_github("feat: prueba", rama_destino="main", ruta_proyecto=str(tmp_path))
    assert res.startswith("[ERROR]")
    assert "Falló el git push previo al PR" in res
    assert not mock_post.called

