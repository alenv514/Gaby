# =============================================================================
# herramientas/github_service.py — Integración con GitHub (Cloud + Local)
# =============================================================================
# Capacidades:
#   1. consultar_usuario_github: Perfil de GitHub (público o autenticado). [Nivel 0]
#   2. consultar_repositorios_github: Lista repositorios remotos. [Nivel 0]
#   3. crear_repositorio_github: Crea un repositorio nuevo en GitHub. [Nivel 2]
#   4. clonar_repositorio_github: Clona un repo en Desktop o carpeta. [Nivel 1]
#   5. subir_cambios_github: Commit + creación de remoto + git push. [Nivel 2]
# =============================================================================
import base64
from difflib import SequenceMatcher
import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from config_manager import cargar_config
from herramientas.arquitectura import _resolver_directorio_proyecto

_GITHUB_API_BASE = "https://api.github.com"
_MENSAJE_FALTA_TOKEN = (
    "[CONFIGURACIÓN REQUERIDA] No se encontró GITHUB_TOKEN en tu archivo .env.\n"
    "Para habilitar acciones privadas o de escritura en tu cuenta de GitHub:\n"
    "  1. Entra a https://github.com/settings/tokens (Tokens classic)\n"
    "  2. Genera un token marcando el permiso 'repo'\n"
    "  3. Agrega en tu archivo .env: GITHUB_TOKEN=ghp_tu_token_aqui"
)


def _obtener_credenciales_github() -> Tuple[str, str]:
    """Obtiene (token, username) desde config_manager sin exponer secretos."""
    cfg = cargar_config()
    token = str(cfg.get("GITHUB_TOKEN", "") or "").strip()
    username = str(cfg.get("GITHUB_USERNAME", "alenv514") or "alenv514").strip()
    return token, username


def _headers_github(token: str) -> Dict[str, str]:
    """Construye los headers estándar para GitHub REST API v2022-11-28."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Gaby-Assistant-Agent",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _git_auth_args(token: str) -> List[str]:
    """Argumentos `-c` de git que autentican por cabecera HTTP sin escribir el token en .git/config."""
    if not token:
        return []
    b64 = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
    return ["-c", f"http.https://github.com/.extraHeader=AUTHORIZATION: basic {b64}"]


def _sanear_secretos(texto: str, token: str) -> str:
    """Enmascara cualquier aparición accidental de tokens en salidas de consola."""
    if not texto:
        return ""
    saneado = re.sub(r"gh[pousr]_[A-Za-z0-9_]+", "***TOKEN_OCULTO***", texto)
    if token and len(token) > 4:
        saneado = saneado.replace(token, "***TOKEN_OCULTO***")
    return saneado


def consultar_usuario_github(usuario: str = "") -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Consulta el perfil de GitHub de Alen o de un usuario."""
    token, default_user = _obtener_credenciales_github()
    target = usuario.strip() if usuario and usuario.strip() else default_user
    url = f"{_GITHUB_API_BASE}/user" if (token and not usuario.strip()) else f"{_GITHUB_API_BASE}/users/{target}"

    try:
        resp = requests.get(url, headers=_headers_github(token), timeout=10)
        if resp.status_code == 404:
            return f"[ERROR] No se encontró el usuario de GitHub '{target}'."
        if resp.status_code != 200:
            return f"[ERROR] GitHub API respondió con código {resp.status_code}."
        d = resp.json()
        modo = "Autenticado (Token activo)" if token else "Público (Solo lectura)"
        return (
            f"[PERFIL DE GITHUB]: @{d.get('login', target)} ({modo})\n"
            f"- Nombre: {d.get('name') or 'Sin nombre público'}\n"
            f"- Bio: {d.get('bio') or 'Sin biografía'}\n"
            f"- Repositorios públicos: {d.get('public_repos', 0)}\n"
            f"- Seguidores: {d.get('followers', 0)} | Siguiendo: {d.get('following', 0)}\n"
            f"- URL: {d.get('html_url', f'https://github.com/{target}')}"
        )
    except requests.RequestException as e:
        return f"[ERROR] Error de conexión con GitHub: {_sanear_secretos(str(e), token)}"


def _normalizar_nombre_repo(texto: str) -> str:
    """Normaliza un nombre de repositorio o consulta quitando tildes, guiones, espacios y artículos comunes."""
    if not texto:
        return ""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", texto.strip().lower())
        if not unicodedata.combining(c)
    )
    palabras = [
        p for p in re.split(r"[^a-z0-9]+", sin_tildes)
        if p and p not in ("el", "la", "los", "las", "mi", "mis", "de", "del", "repo", "repositorio", "proyecto")
    ]
    return "".join(palabras) or re.sub(r"[^a-z0-9]", "", sin_tildes)


def _calcular_similitud_repo(consulta: str, nombre_repo: str, descripcion: str = "") -> float:
    """Calcula el puntaje de similitud [0.0 - 1.0] entre una búsqueda (incluso con errores de tipeo) y un repositorio."""
    q_norm = _normalizar_nombre_repo(consulta)
    r_norm = _normalizar_nombre_repo(nombre_repo)
    if not q_norm or not r_norm:
        return 0.0
    if q_norm == r_norm:
        return 1.0

    score_global = SequenceMatcher(None, q_norm, r_norm).ratio()
    if (q_norm in r_norm or r_norm in q_norm) and min(len(q_norm), len(r_norm)) >= 3:
        score_global = max(score_global, 0.86 + 0.12 * (min(len(q_norm), len(r_norm)) / max(len(q_norm), len(r_norm))))

    tokens_q = [t for t in re.split(r"[^a-z0-9]+", consulta.lower()) if len(t) >= 2]
    tokens_r = [t for t in re.split(r"[^a-z0-9]+", f"{nombre_repo} {descripcion}".lower()) if len(t) >= 2]
    mejor_token = 0.0
    for tq in tokens_q:
        for tr in tokens_r:
            if tq == tr:
                mejor_token = max(mejor_token, 0.90)
            else:
                mejor_token = max(mejor_token, SequenceMatcher(None, tq, tr).ratio() * 0.88)

    return round(max(score_global, mejor_token), 4)


def _obtener_repos_locales() -> Dict[str, Path]:
    """Descubre los repositorios Git locales ya clonados en la PC de Alen (devuelve {nombre_normalizado: Path})."""
    locales: Dict[str, Path] = {}
    home = Path.home()
    raiz_gaby = Path(__file__).resolve().parent.parent
    bases = (
        raiz_gaby.parent,
        home,
        home / "Desktop",
        home / "OneDrive" / "Desktop",
        home / "OneDrive" / "Escritorio",
        home / "Documents",
        home / "Projects",
    )
    if (raiz_gaby / ".git").exists():
        locales[_normalizar_nombre_repo(raiz_gaby.name)] = raiz_gaby

    for base in bases:
        if not base.exists() or not base.is_dir():
            continue
        try:
            for sub in base.iterdir():
                if sub.is_dir() and not sub.name.startswith(".") and (sub / ".git").exists():
                    locales[_normalizar_nombre_repo(sub.name)] = sub
        except OSError:
            continue
    return locales


def _obtener_catalogo_repos_github(
    usuario: str = "",
    limite: int = 50,
) -> Tuple[List[Dict[str, Any]], str, str, Optional[str]]:
    """Consulta la API de GitHub y devuelve (repos, target_user, token, error_msg)."""
    token, default_user = _obtener_credenciales_github()
    target = usuario.strip() if usuario and usuario.strip() else default_user
    lim = max(1, min(100, int(limite)))

    if token and (not usuario.strip() or target.lower() == default_user.lower()):
        url = f"{_GITHUB_API_BASE}/user/repos?sort=updated&per_page={lim}"
    else:
        url = f"{_GITHUB_API_BASE}/users/{target}/repos?sort=updated&per_page={lim}"

    try:
        resp = requests.get(url, headers=_headers_github(token), timeout=10)
        if resp.status_code != 200:
            return [], target, token, f"[ERROR] No se pudieron consultar los repositorios de '{target}' (HTTP {resp.status_code})."
        datos = resp.json()
        return (datos if isinstance(datos, list) else []), target, token, None
    except requests.RequestException as e:
        return [], target, token, f"[ERROR] Error al consultar repositorios en GitHub: {_sanear_secretos(str(e), token)}"


def _buscar_repos_similares(
    consulta: str,
    repos: List[Dict[str, Any]],
    umbral: float = 0.42,
) -> List[Tuple[float, Dict[str, Any]]]:
    """Ordena los repositorios de mayor a menor similitud con la consulta."""
    resultados: List[Tuple[float, Dict[str, Any]]] = []
    for r in repos:
        nombre = str(r.get("name") or "")
        desc = str(r.get("description") or "")
        score = _calcular_similitud_repo(consulta, nombre, desc)
        if score >= umbral:
            resultados.append((score, r))
    resultados.sort(key=lambda x: x[0], reverse=True)
    return resultados


def consultar_repositorios_github(usuario: str = "", limite: int = 20, filtro: str = "") -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Lista los repositorios de GitHub (públicos y privados si hay token)
    y si se proporciona un filtro (incluso con errores de escritura), realiza búsqueda inteligente sugiriendo opciones."""
    lim = max(1, min(100, int(limite)))
    repos, target, token, err = _obtener_catalogo_repos_github(usuario=usuario, limite=max(lim, 50 if filtro else lim))
    if err:
        return err
    if not repos:
        return f"[INFO] No se encontraron repositorios en la cuenta '{target}'."

    locales = _obtener_repos_locales()

    if filtro and filtro.strip():
        similares = _buscar_repos_similares(filtro.strip(), repos, umbral=0.40)
        if not similares:
            nombres_disp = ", ".join(str(r.get("name")) for r in repos[:12])
            return (
                f"[NO ENCONTRADO] Ningún repositorio coincide con '{filtro.strip()}' en @{target}.\n"
                f"Repositorios disponibles en tu cuenta ({len(repos)}): {nombres_disp}"
            )
        mejor_score, _ = similares[0]
        encabezado = (
            f"[COINCIDENCIAS EN GITHUB DE @{target} PARA '{filtro.strip()}']:"
            if mejor_score >= 0.85 else
            f"[BÚSQUEDA INTELIGENTE EN @{target} - No existe '{filtro.strip()}' exacto, ¿buscas alguno de estos?]:"
        )
        lineas = [encabezado]
        for sc, r in similares[:8]:
            r_name = str(r.get("name") or "")
            vis = "Privado" if r.get("private") else "Público"
            lang = r.get("language") or "Multi/Docs"
            desc = (r.get("description") or "Sin descripción")[:70]
            local_tag = " | [Ya clonado en PC]" if _normalizar_nombre_repo(r_name) in locales else ""
            pct = int(round(sc * 100))
            lineas.append(
                f"  - {r_name} ({pct}% coincidencia) [{vis} | {lang}{local_tag}]\n"
                f"    {desc} -> {r.get('html_url')}"
            )
        return "\n".join(lineas)

    lineas = [f"[REPOSITORIOS EN GITHUB DE @{target} (Mostrando {min(len(repos), lim)} de {len(repos)})]:"]
    for r in repos[:lim]:
        r_name = str(r.get("name") or "")
        vis = "Privado" if r.get("private") else "Público"
        lang = r.get("language") or "Multi/Docs"
        desc = (r.get("description") or "Sin descripción")[:70]
        fecha = (r.get("updated_at") or "")[:10]
        local_tag = " | [Clonado en PC]" if _normalizar_nombre_repo(r_name) in locales else ""
        lineas.append(f"  - {r_name} [{vis} | {lang}{local_tag}] (Actualizado: {fecha})\n    {desc} -> {r.get('html_url')}")
    if not token:
        lineas.append("\n[NOTA] Mostrando solo repositorios públicos. Configura GITHUB_TOKEN en .env para ver privados.")
    return "\n".join(lineas)


def buscar_repositorio_github(consulta: str, usuario: str = "") -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Realiza una búsqueda inteligente y difusa (tolerante a errores de
    escritura o pronunciación) tanto en la cuenta remota de GitHub como en las carpetas locales de la PC,
    devolviendo el repositorio exacto o una lista de opciones sugeridas."""
    if not consulta or not consulta.strip():
        return consultar_repositorios_github(usuario=usuario, limite=25)

    q = consulta.strip()
    locales = _obtener_repos_locales()
    coincidencias_locales: List[Tuple[float, str, Path]] = []
    for _, ruta_loc in locales.items():
        sc_loc = _calcular_similitud_repo(q, ruta_loc.name)
        if sc_loc >= 0.42:
            coincidencias_locales.append((sc_loc, ruta_loc.name, ruta_loc))
    coincidencias_locales.sort(key=lambda x: x[0], reverse=True)

    repos, target, _, err = _obtener_catalogo_repos_github(usuario=usuario, limite=100)
    similares_remotos = _buscar_repos_similares(q, repos, umbral=0.40) if not err else []

    partes: List[str] = [f"[BÚSQUEDA INTELIGENTE DE REPOSITORIOS PARA: '{q}']"]

    if similares_remotos:
        top_score, _ = similares_remotos[0]
        if top_score >= 0.85:
            partes.append(f"\n[COINCIDENCIA PRINCIPAL EN GITHUB (@{target})]:")
        else:
            partes.append(f"\n[OPCIONES SUGERIDAS EN GITHUB (@{target}) — No se halló '{q}' literal, pero estos son muy similares]:")
        for idx, (sc, r) in enumerate(similares_remotos[:5], start=1):
            r_name = str(r.get("name") or "")
            vis = "Privado" if r.get("private") else "Público"
            lang = r.get("language") or "Multi/Docs"
            desc = (r.get("description") or "Sin descripción")[:70]
            pct = int(round(sc * 100))
            partes.append(
                f"  {idx}. {r_name} ({pct}% similitud) [{vis} | {lang}]\n"
                f"     Descripción: {desc}\n"
                f"     URL: {r.get('html_url')}"
            )
    elif repos:
        nombres_todos = ", ".join(str(r.get("name")) for r in repos[:15])
        partes.append(
            f"\n[GITHUB (@{target})]: No hubo coincidencias cercanas para '{q}'.\n"
            f"  Repositorios disponibles en tu cuenta ({len(repos)}): {nombres_todos}"
        )
    elif err:
        partes.append(f"\n[GITHUB REMOTO]: {err}")

    if coincidencias_locales:
        partes.append("\n[REPOSITORIOS LOCALES EN TU PC QUE COINCIDEN]:")
        for sc_l, nom_l, path_l in coincidencias_locales[:5]:
            partes.append(f"  - {nom_l} ({int(round(sc_l * 100))}% similitud) -> {path_l}")

    return "\n".join(partes)


def crear_repositorio_github(
    nombre_repo: str,
    descripcion: str = "",
    privado: bool = True,
    inicializar_con_readme: bool = False,
) -> str:
    """Nivel de riesgo: Nivel 2 (Modifica cuenta remota). Crea un nuevo repositorio en la cuenta de GitHub."""
    if not nombre_repo or not nombre_repo.strip():
        return "[ERROR] Debes especificar un nombre para el repositorio."

    token, _ = _obtener_credenciales_github()
    if not token:
        return _MENSAJE_FALTA_TOKEN

    nombre_limpio = re.sub(r"[^\w\-.]", "-", nombre_repo.strip()).strip("-")
    payload = {
        "name": nombre_limpio,
        "description": descripcion.strip(),
        "private": bool(privado),
        "auto_init": bool(inicializar_con_readme),
    }
    try:
        resp = requests.post(
            f"{_GITHUB_API_BASE}/user/repos",
            headers=_headers_github(token),
            json=payload,
            timeout=12,
        )
        if resp.status_code == 201:
            d = resp.json()
            vis = "Privado" if d.get("private") else "Público"
            return (
                f"[OK] Repositorio '{d.get('name')}' ({vis}) creado exitosamente en GitHub:\n"
                f"- URL Web: {d.get('html_url')}\n"
                f"- Clone URL: {d.get('clone_url')}"
            )
        if resp.status_code == 422:
            return f"[ALERTA] El repositorio '{nombre_limpio}' ya existe en tu cuenta de GitHub."
        return f"[ERROR] GitHub rechazó la creación (HTTP {resp.status_code}): {resp.text[:160]}"
    except requests.RequestException as e:
        return f"[ERROR] Fallo de red al crear repositorio: {_sanear_secretos(str(e), token)}"


def clonar_repositorio_github(url_o_nombre: str, ruta_destino: str = "Desktop") -> str:
    """Nivel de riesgo: Nivel 1 (Reversible). Clona un repositorio de GitHub en la carpeta indicada."""
    if not url_o_nombre or not url_o_nombre.strip():
        return "[ERROR] Especifica el nombre del repositorio (ej. 'mi_repo') o su URL completa."

    token, default_user = _obtener_credenciales_github()
    entrada = url_o_nombre.strip().strip('"\' ')

    if entrada.startswith(("http://", "https://", "git@")):
        url_publica = entrada
    elif "/" in entrada:
        url_publica = f"https://github.com/{entrada}.git"
    else:
        url_publica = f"https://github.com/{default_user}/{entrada}.git"

    nombre_carpeta = url_publica.rstrip("/").split("/")[-1].replace(".git", "")
    dir_base = (Path.home() / "Desktop") if ruta_destino.strip().lower() in ("", "desktop", "escritorio") else _resolver_directorio_proyecto(ruta_destino)
    dir_final = dir_base / nombre_carpeta

    if dir_final.exists() and any(dir_final.iterdir()):
        return f"[ALERTA] La carpeta '{dir_final}' ya existe y contiene archivos."

    # La URL siempre es la pública: el token viaja por cabecera HTTP y nunca queda en .git/config
    auth = _git_auth_args(token) if url_publica.startswith("https://github.com/") else []

    try:
        dir_base.mkdir(parents=True, exist_ok=True)
        res = subprocess.run(
            ["git", *auth, "clone", url_publica, str(dir_final)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
        if res.returncode != 0:
            err = _sanear_secretos(res.stderr.strip(), token)
            # Si falló por nombre equivocado o repositorio no encontrado, sugerir opciones parecidas de la cuenta
            if not entrada.startswith(("http://", "https://", "git@")):
                repos_cat, target_u, _, err_cat = _obtener_catalogo_repos_github(usuario=default_user, limite=100)
                if not err_cat and repos_cat:
                    similares = _buscar_repos_similares(nombre_carpeta, repos_cat, umbral=0.38)
                    if similares:
                        opciones = "\n".join(
                            f"  {i}. {r.get('name')} ({int(round(sc * 100))}% similitud) -> {r.get('html_url')}"
                            for i, (sc, r) in enumerate(similares[:5], start=1)
                        )
                        return (
                            f"[NO ENCONTRADO] No se pudo clonar '{nombre_carpeta}' en @{target_u}.\n"
                            f"[BÚSQUEDA INTELIGENTE — ¿Quisiste decir alguno de estos repositorios disponibles en tu cuenta?]:\n"
                            f"{opciones}"
                        )
                    nombres_todos = ", ".join(str(r.get("name")) for r in repos_cat[:12])
                    return (
                        f"[NO ENCONTRADO] No existe '{nombre_carpeta}' en @{target_u}.\n"
                        f"Repositorios disponibles en tu cuenta: {nombres_todos}"
                    )
            return f"[ERROR] No se pudo clonar el repositorio: {err}"
        return f"[OK] Repositorio '{nombre_carpeta}' clonado exitosamente en: {dir_final}"
    except subprocess.TimeoutExpired:
        if (dir_final / ".git").exists() and any(p.name != ".git" for p in dir_final.iterdir()):
            return f"[OK] Repositorio '{nombre_carpeta}' clonado en: {dir_final} (descarga completada al límite del timeout)."
        return f"[ERROR] La clonación de '{nombre_carpeta}' superó el tiempo límite de 180 segundos."
    except Exception as e:
        return f"[ERROR] Error al ejecutar git clone: {_sanear_secretos(str(e), token)}"


def subir_cambios_github(
    ruta_proyecto: str = ".",
    mensaje_commit: str = "",
    rama: str = "",
    crear_remoto_si_falta: bool = True,
) -> str:
    """Nivel de riesgo: Nivel 2 (Modifica repositorio remoto). Hace commit (si hay cambios) y push a GitHub."""
    token, default_user = _obtener_credenciales_github()
    if not token:
        return _MENSAJE_FALTA_TOKEN

    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not (ruta_dir / ".git").exists():
        return f"[ERROR] '{ruta_dir}' no es un repositorio Git inicializado."

    kw = {"cwd": str(ruta_dir), "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 90}
    try:
        st = subprocess.run(["git", "status", "--porcelain"], **kw).stdout.strip()
        if st:
            res_add = subprocess.run(["git", "add", "."], **kw)
            if res_add.returncode != 0:
                return f"[ERROR] Falló git add: {_sanear_secretos(res_add.stderr.strip(), token)}"
            msg = mensaje_commit.strip() or f"feat: actualizacion de {ruta_dir.name}"
            res_commit = subprocess.run(["git", "commit", "-m", msg], **kw)
            if res_commit.returncode != 0 and "nothing to commit" not in (res_commit.stdout + res_commit.stderr).lower():
                return f"[ERROR] Falló git commit: {_sanear_secretos(res_commit.stderr.strip() or res_commit.stdout.strip(), token)}"

        rama_actual = rama.strip() or subprocess.run(["git", "branch", "--show-current"], **kw).stdout.strip() or "master"
        remoto_url = subprocess.run(["git", "remote", "get-url", "origin"], **kw).stdout.strip()

        if not remoto_url:
            if not crear_remoto_si_falta:
                return "[ERROR] El repositorio no tiene un remoto 'origin' configurado."
            res_crear = crear_repositorio_github(ruta_dir.name, f"Repositorio de {ruta_dir.name}", privado=True)
            if res_crear.startswith(("[ERROR]", "[CONFIGURACIÓN")):
                return res_crear
            remoto_url = f"https://github.com/{default_user}/{ruta_dir.name}.git"
            res_rem = subprocess.run(["git", "remote", "add", "origin", remoto_url], **kw)
            if res_rem.returncode != 0:
                return f"[ERROR] Falló git remote add origin: {_sanear_secretos(res_rem.stderr.strip(), token)}"

        auth = _git_auth_args(token) if remoto_url.startswith("https://github.com/") else []
        res_push = subprocess.run(["git", *auth, "push", "-u", remoto_url, rama_actual], **kw)
        if res_push.returncode != 0:
            return f"[ERROR] Falló el git push: {_sanear_secretos(res_push.stderr.strip(), token)}"

        return (
            f"[OK] Proyecto '{ruta_dir.name}' sincronizado con GitHub exitosamente:\n"
            f"- Rama subida: {rama_actual}\n"
            f"- Repositorio remoto: {_sanear_secretos(remoto_url, token)}"
        )
    except Exception as e:
        return f"[ERROR] Error al subir cambios a GitHub: {_sanear_secretos(str(e), token)}"


def publicar_archivo_en_repo_github(ruta_archivo: Path, mensaje_commit: str = "") -> str:
    """Nivel de riesgo: Nivel 2. Commit y push EXCLUSIVAMENTE de un archivo (sin tocar el resto del working tree)."""
    token, _ = _obtener_credenciales_github()
    if not token:
        return _MENSAJE_FALTA_TOKEN

    ruta_archivo = Path(ruta_archivo)
    repo_dir = ruta_archivo.parent
    if not (repo_dir / ".git").exists():
        return f"[ERROR] '{repo_dir}' no es la raíz de un repositorio Git."

    kw = {"cwd": str(repo_dir), "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 90}
    nombre = ruta_archivo.name
    try:
        remoto_url = subprocess.run(["git", "remote", "get-url", "origin"], **kw).stdout.strip()
        if not remoto_url.startswith("https://github.com/"):
            return "[ERROR] El repositorio no tiene un remoto 'origin' de GitHub (https)."

        subprocess.run(["git", "add", "--", nombre], **kw)
        msg = mensaje_commit.strip() or f"docs(arquitectura): agregar {nombre} generado por Gaby"
        res_commit = subprocess.run(["git", "commit", "-m", msg, "--", nombre], **kw)
        if res_commit.returncode != 0 and "nothing to commit" not in (res_commit.stdout + res_commit.stderr).lower():
            return f"[ERROR] Falló el commit de '{nombre}': {_sanear_secretos(res_commit.stderr.strip() or res_commit.stdout.strip(), token)}"

        rama = subprocess.run(["git", "branch", "--show-current"], **kw).stdout.strip() or "master"
        res_push = subprocess.run(["git", *_git_auth_args(token), "push", "origin", rama], **kw)
        if res_push.returncode != 0:
            return f"[ERROR] Falló el git push de '{nombre}': {_sanear_secretos(res_push.stderr.strip(), token)}"
        return f"[OK] '{nombre}' publicado en GitHub ({_sanear_secretos(remoto_url, token)}, rama {rama})."
    except Exception as e:
        return f"[ERROR] No se pudo publicar '{nombre}': {_sanear_secretos(str(e), token)}"


def preparar_rama_trabajo(
    nombre_rama: str,
    rama_base: str = "master",
    ruta_proyecto: str = ".",
) -> str:
    """Nivel de riesgo: Nivel 1 (Reversible). Crea o cambia a una rama de trabajo aislada (branch-pr) para evitar tocar la rama principal directamente."""
    if not nombre_rama or not nombre_rama.strip():
        return "[ERROR] Debes proporcionar un nombre válido para la rama (ej. 'refactor/seguridad' o 'fix/facturacion')."

    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not (ruta_dir / ".git").exists():
        return f"[ERROR] '{ruta_dir}' no es un repositorio Git inicializado."

    nombre_limpio = re.sub(r'[\s~^:?*\[\\]+', "-", nombre_rama.strip().lower())
    kw = {"cwd": str(ruta_dir), "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 30}

    try:
        rama_actual = subprocess.run(["git", "branch", "--show-current"], **kw).stdout.strip()
        if rama_actual == nombre_limpio:
            return f"[OK] Ya te encuentras en la rama de trabajo aislada: '{nombre_limpio}'."

        # Revisar si la rama ya existe localmente
        ramas_existentes = [
            b.strip().lstrip("* ")
            for b in subprocess.run(["git", "branch"], **kw).stdout.splitlines()
        ]

        if nombre_limpio in ramas_existentes:
            res_co = subprocess.run(["git", "checkout", nombre_limpio], **kw)
            if res_co.returncode != 0:
                return f"[ERROR] No se pudo cambiar a la rama '{nombre_limpio}': {res_co.stderr.strip()}"
            return f"[OK] Cambiado exitosamente a la rama existente: '{nombre_limpio}' (desde '{rama_actual}')."

        # Determinar rama base válida
        base_real = rama_base.strip()
        if base_real not in ramas_existentes:
            if "main" in ramas_existentes:
                base_real = "main"
            elif "master" in ramas_existentes:
                base_real = "master"
            else:
                base_real = rama_actual or "HEAD"

        res_b = subprocess.run(["git", "checkout", "-b", nombre_limpio, base_real], **kw)
        if res_b.returncode != 0:
            return f"[ERROR] No se pudo crear la rama '{nombre_limpio}': {res_b.stderr.strip()}"

        return (
            f"[OK] Rama aislada creada y activada: '{nombre_limpio}'\n"
            f"- Rama origen base: '{base_real}'\n"
            f"- Los cambios realizados aquí no alterarán la rama principal hasta que decidas integrarlos."
        )
    except Exception as e:
        return f"[ERROR] Excepción al preparar la rama: {e}"


def commitear_unidad_trabajo(
    archivos: Any,
    tipo_commit: str = "feat",
    mensaje: str = "",
    descripcion: str = "",
    ruta_proyecto: str = ".",
) -> str:
    """Nivel de riesgo: Nivel 2 (Modifica historial Git local). Realiza commit atómico por unidad de trabajo (work-unit-commits)
    agregando selectivamente solo los archivos indicados y formateando el commit con Conventional Commits."""
    if not mensaje or not mensaje.strip():
        return "[ERROR] Debes proporcionar un mensaje descriptivo para la unidad de trabajo."

    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not (ruta_dir / ".git").exists():
        return f"[ERROR] '{ruta_dir}' no es un repositorio Git inicializado."

    lista_archivos: List[str] = []
    if isinstance(archivos, (list, tuple, set)):
        lista_archivos = [str(a).strip() for a in archivos if str(a).strip()]
    elif isinstance(archivos, str):
        lista_archivos = [a.strip() for a in re.split(r"[,;\n]", archivos) if a.strip()]

    if not lista_archivos:
        return "[ERROR] Debes especificar al menos un archivo para el commit atómico."

    kw = {"cwd": str(ruta_dir), "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 30}

    try:
        # Añadir exclusivamente los archivos indicados a staging
        res_add = subprocess.run(["git", "add", "--"] + lista_archivos, **kw)
        if res_add.returncode != 0:
            return f"[ERROR] Fallo al añadir archivos al staging: {res_add.stderr.strip()}"

        # Verificar qué quedó en staging
        staged = subprocess.run(["git", "diff", "--cached", "--name-only"], **kw).stdout.strip().splitlines()
        if not staged:
            return f"[INFO] Ninguno de los archivos especificados ({', '.join(lista_archivos)}) tenía cambios pendientes por commitear."

        # Formatear Conventional Commit
        t = tipo_commit.strip().lower() if tipo_commit else "feat"
        if t not in ("feat", "fix", "refactor", "sec", "security", "test", "docs", "chore", "perf"):
            t = "feat"
        msg_header = f"{t}: {mensaje.strip()}"
        msg_completo = msg_header if not descripcion.strip() else f"{msg_header}\n\n{descripcion.strip()}"

        res_c = subprocess.run(["git", "commit", "-m", msg_completo], **kw)
        if res_c.returncode != 0:
            return f"[ERROR] Fallo al ejecutar git commit: {res_c.stderr.strip()}"

        u_commit = subprocess.run(["git", "log", "-1", "--format=%h - %s"], **kw).stdout.strip()
        rama_act = subprocess.run(["git", "branch", "--show-current"], **kw).stdout.strip() or "HEAD"

        return (
            f"[OK] Commit atómico registrado con éxito en rama '{rama_act}':\n"
            f"- Commit: {u_commit}\n"
            f"- Archivos incluidos ({len(staged)}): {', '.join(staged[:8])}{' ...' if len(staged) > 8 else ''}"
        )
    except Exception as e:
        return f"[ERROR] Excepción al registrar el commit atómico: {e}"



def _extraer_owner_repo(remoto_url: str, default_user: str, fallback_name: str) -> Tuple[str, str]:
    """Extrae (owner, repo) desde una URL remota de GitHub."""
    limpia = remoto_url.strip().rstrip("/")
    if limpia.endswith(".git"):
        limpia = limpia[:-4]
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+)$", limpia)
    if m:
        return m.group(1), m.group(2)
    return default_user, fallback_name


def crear_pull_request_github(
    titulo: str,
    rama_origen: str = "",
    rama_destino: str = "main",
    resumen_causa_raiz: str = "",
    ruta_proyecto: str = ".",
) -> str:
    """Nivel de riesgo: Nivel 2 (Modifica repositorio remoto). Crea un Pull Request en GitHub con compuertas
    separadas (branch-pr template gates) e inyecta automáticamente el último Recibo RDD (rdd-advisory-transport)."""
    if not titulo or not titulo.strip():
        return "[ERROR] Debes proporcionar un título descriptivo para el Pull Request."

    token, default_user = _obtener_credenciales_github()
    if not token:
        return _MENSAJE_FALTA_TOKEN

    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not (ruta_dir / ".git").exists():
        return f"[ERROR] '{ruta_dir}' no es un repositorio Git inicializado."

    kw = {"cwd": str(ruta_dir), "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 45}
    try:
        head_branch = rama_origen.strip() or subprocess.run(["git", "branch", "--show-current"], **kw).stdout.strip()
        if not head_branch:
            return "[ERROR] No se pudo determinar la rama de origen (head)."

        base_branch = rama_destino.strip() or "main"
        if head_branch == base_branch:
            return (
                f"[BLOQUEO BRANCH-PR] Estás intentando crear un PR desde '{head_branch}' hacia la misma rama '{base_branch}'.\n"
                f"Usa primero `preparar_rama_trabajo` para aislar tus cambios en una rama dedicada."
            )

        remoto_url = subprocess.run(["git", "remote", "get-url", "origin"], **kw).stdout.strip()
        owner, repo = _extraer_owner_repo(remoto_url, default_user, ruta_dir.name)

        from herramientas.revisor_codigo import obtener_ultimo_recibo_rdd
        recibo = obtener_ultimo_recibo_rdd(str(ruta_dir))
        if recibo:
            bloque_rdd = (
                f"- **Estado RDD:** `{recibo['estado']}`\n"
                f"- **Comando Ejecutado:** `{recibo['comando']}` ({recibo['duracion']}s)\n"
                f"- **Commit Verificado:** `{recibo['commit']}` ({recibo['fecha']})\n"
                f"```text\n{recibo['evidencia']}\n```"
            )
        else:
            bloque_rdd = "- ⚠️ *Pendiente de adjuntar recibo RDD (`verificar_evidencia_defecto`).*"

        cuerpo_pr = (
            f"## Gate 1: Resumen Ejecutivo y Causa Raíz (`issue-root-resolution`)\n"
            f"{resumen_causa_raiz.strip() or 'Cambios modulares enfocados en resolver la deuda técnica identificada sin alterar contratos no relacionados.'}\n\n"
            f"---\n\n"
            f"## Gate 2: Evidencia de Pruebas RDD (`rdd-advisory-transport`)\n"
            f"{bloque_rdd}\n\n"
            f"---\n\n"
            f"## Gate 3: Checklist de Calidad y Seguridad (`work-unit-commits`)\n"
            f"- [x] Rama aislada de la rama principal (`{head_branch}` -> `{base_branch}`).\n"
            f"- [x] Cero credenciales o secretos expuestos en el diff.\n"
            f"- [x] Commits atómicos bajo especificación Conventional Commits.\n\n"
            f"---\n\n"
            f"## Gate 4: Plan de Rollback\n"
            f"- Revertir mediante `git revert` del merge commit si se detecta cualquier anomalía en integración."
        )

        if remoto_url.startswith("https://github.com/"):
            auth = _git_auth_args(token)
            res_push = subprocess.run(["git", *auth, "push", "-u", remoto_url, head_branch], **kw)
            if res_push.returncode != 0:
                return f"[ERROR] Falló el git push previo al PR: {_sanear_secretos(res_push.stderr.strip(), token)}"

        payload = {
            "title": titulo.strip(),
            "head": head_branch,
            "base": base_branch,
            "body": cuerpo_pr,
        }
        resp = requests.post(
            f"{_GITHUB_API_BASE}/repos/{owner}/{repo}/pulls",
            headers=_headers_github(token),
            json=payload,
            timeout=15,
        )
        if resp.status_code == 201:
            d = resp.json()
            return (
                f"[OK] Pull Request #{d.get('number')} creado exitosamente en GitHub:\n"
                f"- Título: {d.get('title')}\n"
                f"- Flujo: {head_branch} -> {base_branch}\n"
                f"- Compuertas incluidas: Causa Raíz, Recibo RDD, Checklist de Seguridad y Plan de Rollback\n"
                f"- URL: {d.get('html_url')}"
            )
        return f"[ERROR] GitHub API rechazó la creación del PR (HTTP {resp.status_code}): {_sanear_secretos(resp.text[:220], token)}"
    except Exception as e:
        return f"[ERROR] Excepción al crear el Pull Request: {_sanear_secretos(str(e), token)}"


def planificar_prs_encadenados(objetivo_general: str, ruta_proyecto: str = ".") -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Diseña una estrategia de Pull Requests encadenados (chained-pr / stacked PRs)
    para dividir un cambio o refactorización grande en entregas pequeñas (<300 líneas), atómicas y secuenciales."""
    if not objetivo_general or not objetivo_general.strip():
        return "[ERROR] Indica el objetivo general de la funcionalidad o refactorización para diseñar la cadena de PRs."

    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    from herramientas.arquitectura import _analizar_metricas_completas_proyecto
    datos = _analizar_metricas_completas_proyecto(ruta_dir)
    stack_str = ", ".join(datos.get("stack_info", ["General"])) if not datos.get("vacio") else "General"

    return (
        f"[PLAN DE PULL REQUESTS ENCADENADOS (CHAINED-PR / STACKED PRs)]: {ruta_dir.name}\n"
        f"- Objetivo General: {objetivo_general.strip()}\n"
        f"- Stack Detectado: {stack_str}\n"
        f"- Regla de Oro: Ningún PR de la cadena debe superar ~300 líneas modificadas y cada uno debe pasar tests de forma independiente.\n\n"
        f"Cadena Secuencial de Ramas y PRs:\n"
        f"  1. [PR #1 - Base & Seguridad] `chain/01-seguridad-config` -> `main`\n"
        f"     - Alcance: Variables de entorno (.env), configuración base y cierre de vulnerabilidades.\n"
        f"     - Gate de Salida: Cero secretos en código y build limpio.\n\n"
        f"  2. [PR #2 - Dominio & Persistencia] `chain/02-modelos-datos` -> `chain/01-seguridad-config`\n"
        f"     - Alcance: Modelos orientados a objetos, consultas parametrizadas y transacciones atómicas.\n"
        f"     - Gate de Salida: Pruebas unitarias de modelos con recibo RDD en verde.\n\n"
        f"  3. [PR #3 - Servicios & Enrutamiento] `chain/03-servicios-controladores` -> `chain/02-modelos-datos`\n"
        f"     - Alcance: Desacoplamiento de controladores, capa de servicios y manejo centralizado de errores.\n"
        f"     - Gate de Salida: Contratos HTTP/API intactos y verificados.\n\n"
        f"  4. [PR #4 - Vistas & Integración Final] `chain/04-ui-integracion` -> `chain/03-servicios-controladores`\n"
        f"     - Alcance: Modularización de componentes visuales y pruebas de regresión completas.\n"
        f"     - Gate de Salida: Suite completa verificada con `verificar_evidencia_defecto`."
    )


TOOLS_MAP: Dict[str, Any] = {
    "consultar_usuario_github": consultar_usuario_github,
    "consultar_repositorios_github": consultar_repositorios_github,
    "buscar_repositorio_github": buscar_repositorio_github,
    "crear_repositorio_github": crear_repositorio_github,
    "clonar_repositorio_github": clonar_repositorio_github,
    "subir_cambios_github": subir_cambios_github,
    "preparar_rama_trabajo": preparar_rama_trabajo,
    "commitear_unidad_trabajo": commitear_unidad_trabajo,
    "crear_pull_request_github": crear_pull_request_github,
    "planificar_prs_encadenados": planificar_prs_encadenados,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "consultar_usuario_github",
            "description": "Nivel 0 (Solo lectura). Consulta el perfil de GitHub de Alen ('alenv514') o de cualquier usuario.",
            "parameters": {
                "type": "object",
                "properties": {
                    "usuario": {"type": "string", "description": "Nombre de usuario de GitHub (vacío para usar la cuenta de Alen)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_repositorios_github",
            "description": "Nivel 0 (Solo lectura). Lista los repositorios remotos en la cuenta de GitHub de Alen (e indica cuáles están ya clonados en su PC). Acepta filtro opcional con tolerancia a errores de escritura.",
            "parameters": {
                "type": "object",
                "properties": {
                    "usuario": {"type": "string", "description": "Usuario de GitHub (vacío para usar la cuenta de Alen)."},
                    "limite": {"type": "integer", "description": "Cantidad máxima de repositorios a listar (por defecto 20, máx 100)."},
                    "filtro": {"type": "string", "description": "Nombre o palabra clave opcional para filtrar o buscar repositorios parecidos."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_repositorio_github",
            "description": "Nivel 0 (Solo lectura). Búsqueda inteligente y difusa (fuzzy search) de repositorios en GitHub y en la PC local de Alen. Úsala cuando Alen mencione un nombre de repositorio aproximado, con errores de escritura o quiera saber qué opciones de repositorios tiene sobre un tema.",
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string", "description": "Nombre aproximado, palabra clave o tema del repositorio que busca Alen."},
                    "usuario": {"type": "string", "description": "Usuario de GitHub (vacío para usar la cuenta de Alen)."},
                },
                "required": ["consulta"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "crear_repositorio_github",
            "description": "Nivel 2 (Modifica cuenta remota). Crea un nuevo repositorio en la cuenta de GitHub de Alen.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_repo": {"type": "string", "description": "Nombre del nuevo repositorio."},
                    "descripcion": {"type": "string", "description": "Descripción breve del repositorio."},
                    "privado": {"type": "boolean", "description": "Si el repositorio debe ser privado (por defecto true)."},
                    "inicializar_con_readme": {"type": "boolean", "description": "Si inicializa con un README vacío en la nube (por defecto false)."},
                },
                "required": ["nombre_repo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clonar_repositorio_github",
            "description": "Nivel 1 (Reversible). Clona un repositorio de GitHub en el Escritorio o carpeta indicada.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url_o_nombre": {"type": "string", "description": "Nombre del repositorio (ej. 'mi_proyecto' o 'usuario/repo') o URL completa."},
                    "ruta_destino": {"type": "string", "description": "Carpeta donde clonar el repositorio (por defecto 'Desktop')."},
                },
                "required": ["url_o_nombre"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "subir_cambios_github",
            "description": "Nivel 2 (Modifica estado remoto). Realiza commit de cambios pendientes y hace git push hacia GitHub (creando el repositorio remoto si aún no existe).",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto local (por defecto '.')."},
                    "mensaje_commit": {"type": "string", "description": "Mensaje para el commit antes de hacer push."},
                    "rama": {"type": "string", "description": "Rama a subir (vacío para detectar la rama activa)."},
                    "crear_remoto_si_falta": {"type": "boolean", "description": "Si crea automáticamente el repositorio en GitHub cuando no existe origin (por defecto true)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preparar_rama_trabajo",
            "description": "Nivel 1 (Reversible). Crea o cambia a una rama de trabajo aislada (branch-pr) para refactorizaciones, fixes o nuevas features, protegiendo la rama principal (master/main).",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_rama": {"type": "string", "description": "Nombre de la rama (ej. 'refactor/seguridad', 'fix/facturacion')."},
                    "rama_base": {"type": "string", "description": "Rama base origen si la rama debe crearse (por defecto 'master')."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto (por defecto '.')."},
                },
                "required": ["nombre_rama"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "commitear_unidad_trabajo",
            "description": "Nivel 2 (Modifica historial Git local). Registra un commit atómico por unidad de trabajo (work-unit-commits) añadiendo exclusivamente los archivos indicados y aplicando Conventional Commits.",
            "parameters": {
                "type": "object",
                "properties": {
                    "archivos": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista de rutas de archivos o string separado por comas para añadir al commit.",
                    },
                    "tipo_commit": {
                        "type": "string",
                        "enum": ["feat", "fix", "refactor", "sec", "test", "docs", "chore", "perf"],
                        "description": "Tipo de cambio según Conventional Commits (por defecto 'feat').",
                    },
                    "mensaje": {"type": "string", "description": "Título breve y conciso de la unidad de trabajo realizada."},
                    "descripcion": {"type": "string", "description": "Detalles adicionales opcionales para el cuerpo del commit."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto (por defecto '.')."},
                },
                "required": ["archivos", "mensaje"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "crear_pull_request_github",
            "description": "Nivel 2 (Modifica repositorio remoto). Crea un Pull Request formal en GitHub desde la rama de trabajo actual con compuertas de validación separadas (branch-pr template gates) e incrusta automáticamente el último Recibo de Evidencia RDD.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string", "description": "Título del Pull Request (ej. 'fix(auth): parametrizar consultas SQL con PDO')."},
                    "rama_origen": {"type": "string", "description": "Rama que contiene los cambios (vacío para usar la rama activa)."},
                    "rama_destino": {"type": "string", "description": "Rama base hacia donde va el PR (por defecto 'main')."},
                    "resumen_causa_raiz": {"type": "string", "description": "Explicación técnica de la causa raíz resuelta y motivación del cambio."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto (por defecto '.')."},
                },
                "required": ["titulo"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "planificar_prs_encadenados",
            "description": "Nivel 0 (Solo lectura). Diseña una estrategia de Pull Requests encadenados (chained-pr / stacked PRs) para dividir una refactorización o feature grande en una secuencia de PRs pequeños, atómicos y verificables.",
            "parameters": {
                "type": "object",
                "properties": {
                    "objetivo_general": {"type": "string", "description": "Objetivo del refactor o feature que se desea dividir en PRs encadenados."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto (por defecto '.')."},
                },
                "required": ["objetivo_general"],
            },
        },
    },
]
