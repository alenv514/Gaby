# =============================================================================

# herramientas/_sistema_archivos.py — Rutas, Búsqueda, Archivos, Checkpoints y ZIP

# =============================================================================

import datetime
import json
import os
import shutil
import sys
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import send2trash
except ImportError:
    send2trash = None



# =============================================================================
# 3. BÚSQUEDA ULTRARRÁPIDA DE ARCHIVOS Y TEXTO INTERNO (GREP)
# =============================================================================
def _formatear_tamano(bytes_tam: int) -> str:
    """Devuelve el tamaño formateado en KB, MB o GB."""
    if bytes_tam < 1024:
        return f"{bytes_tam} B"
    elif bytes_tam < 1024 * 1024:
        return f"{bytes_tam / 1024:.1f} KB"
    elif bytes_tam < 1024 * 1024 * 1024:
        return f"{bytes_tam / (1024 * 1024):.1f} MB"
    else:
        return f"{bytes_tam / (1024 * 1024 * 1024):.2f} GB"


_IGNORAR_DIRS = {
    "node_modules", ".venv", "venv", ".git", "__pycache__",
    "appdata", ".cache", ".cargo", ".dotnet", ".android",
    ".antigravity", ".antigravity-ide", ".cursor", ".claude",
    "build", "dist", ".idea", ".vscode", "bin", "obj",
    "windows", "program files", "program files (x86)",
}


def _obtener_carpeta_base_usuario(nombre: str) -> Path:
    """Devuelve la ruta absoluta de las carpetas estándar del usuario en Windows."""
    home = Path.home()
    n = nombre.lower().strip()
    if n in ("desktop", "escritorio"):
        d_onedrive = home / "OneDrive" / "Desktop"
        if not (home / "Desktop").exists() and d_onedrive.exists():
            return d_onedrive
        return home / "Desktop"
    elif n in ("downloads", "descargas"):
        return home / "Downloads"
    elif n in ("documents", "documentos", "mis documentos"):
        d_onedrive = home / "OneDrive" / "Documents"
        if not (home / "Documents").exists() and d_onedrive.exists():
            return d_onedrive
        return home / "Documents"
    elif n in ("pictures", "imagenes", "imágenes", "fotos"):
        return home / "Pictures"
    elif n in ("music", "musica", "música"):
        return home / "Music"
    elif n in ("videos", "vídeos"):
        return home / "Videos"
    return home / "Desktop"


def _resolver_ruta(ruta_str: str, destino_defecto: str = "Desktop") -> str:
    r"""
    Normaliza y resuelve rutas para evitar errores comunes de la IA y del sistema operativo:
    1. Si la IA inventa 'C:\Users\Alen\...' lo redirige al perfil real del sistema ('C:\Users\Acer Predator\...').
    2. Convierte alias en español ('Escritorio', 'Descargas', 'Documentos').
    3. Si solo se proporciona un nombre de archivo ('HolaMundo.txt'), lo ubica en el Escritorio.
    4. Expande variables de entorno (~, %USERPROFILE%, %APPDATA%).
    """
    if not ruta_str or not ruta_str.strip():
        return str(_obtener_carpeta_base_proxy(destino_defecto))

    limpia = ruta_str.strip().strip('"\' ')
    expandida = os.path.expanduser(os.path.expandvars(limpia))
    if limpia in (".", "..") or limpia.startswith(("./", ".\\", "../", "..\\")):
        return str((Path.cwd() / expandida).resolve())
    p = Path(expandida)

    # 1. Si es ruta absoluta con Users\<alguien>
    partes = list(p.parts)
    if len(partes) >= 3 and partes[1].lower() == "users":
        usuario_actual = Path.home().name
        if partes[2].lower() != usuario_actual.lower():
            # Corregir usuario inventado (ej. 'Alen' -> usuario real del sistema)
            partes[2] = usuario_actual
            # Si el siguiente componente es en español (ej. Escritorio), traducirlo a carpeta real
            if len(partes) >= 4 and partes[3].lower() in ("escritorio", "desktop"):
                base = _obtener_carpeta_base_proxy("desktop")
                return str(base.joinpath(*partes[4:])) if len(partes) > 4 else str(base)
            elif len(partes) >= 4 and partes[3].lower() in ("descargas", "downloads"):
                base = _obtener_carpeta_base_proxy("downloads")
                return str(base.joinpath(*partes[4:])) if len(partes) > 4 else str(base)
            elif len(partes) >= 4 and partes[3].lower() in ("documentos", "documents"):
                base = _obtener_carpeta_base_proxy("documents")
                return str(base.joinpath(*partes[4:])) if len(partes) > 4 else str(base)
            p = Path(*partes)

    # 2. Si es una ruta relativa que empieza por alias comunes (ej: 'Escritorio/notas.txt')
    if not p.is_absolute():
        primera_parte = partes[0].lower() if partes else ""
        if primera_parte in ("escritorio", "desktop"):
            resto = partes[1:] if len(partes) > 1 else []
            base = _obtener_carpeta_base_proxy("desktop")
            p = base.joinpath(*resto) if resto else base
        elif primera_parte in ("descargas", "downloads"):
            resto = partes[1:] if len(partes) > 1 else []
            base = _obtener_carpeta_base_proxy("downloads")
            p = base.joinpath(*resto) if resto else base
        elif primera_parte in ("documentos", "documents"):
            resto = partes[1:] if len(partes) > 1 else []
            base = _obtener_carpeta_base_proxy("documents")
            p = base.joinpath(*resto) if resto else base
        elif len(partes) == 1:
            # Solo un nombre de archivo: ubicarlo en el Escritorio por defecto
            base = _obtener_carpeta_base_proxy(destino_defecto)
            p = base / partes[0]
        else:
            p = Path.home() / p

    return str(p)


def _simplificar_nombre_archivo(nombre: str) -> str:
    """Normaliza un nombre de archivo eliminando espacios, guiones y tildes para búsqueda flexible."""
    texto = unicodedata.normalize("NFD", nombre)
    sin_tildes = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return sin_tildes.lower().replace(" ", "").replace("_", "").replace("-", "")


def _localizar_archivo_existente(ruta_res: str) -> str:
    """
    Si la ruta exacta existe, la devuelve. Si no, busca en la misma carpeta si existe
    un archivo con nombre equivalente (ej: 'HolaMundo.txt' vs 'hola mundo.txt').
    """
    if os.path.exists(ruta_res):
        return ruta_res

    parent = os.path.dirname(ruta_res)
    target_nombre = os.path.basename(ruta_res)
    target_clean = _simplificar_nombre_archivo(target_nombre)

    if parent and os.path.exists(parent):
        try:
            for f in os.listdir(parent):
                if _simplificar_nombre_archivo(f) == target_clean:
                    return os.path.join(parent, f)
        except Exception:
            pass

    return ruta_res


def buscar_archivos(patron: str, ruta_base: str = "", limite: int = 15) -> str:
    """
    [Nivel 0 — Solo lectura]
    Busca archivos o carpetas en la laptop rápidamente.
    Filtra directorios pesados/basura (node_modules, .venv, AppData, etc.) para responder en milisegundos.
    """
    t0 = time.time()
    patron_s = patron.strip().lower().replace("*", "")
    if not patron_s:
        return "Error: Especifica un nombre o patrón de archivo a buscar."

    home = Path.home()
    carpetas_buscar: List[Path] = []

    if ruta_base.strip():
        base_path = Path(_resolver_ruta(ruta_base))
        if base_path.exists():
            carpetas_buscar.append(base_path)
        else:
            return f"La ruta base especificada no existe: {ruta_base}"
    else:
        candidatos_primarios = [
            home / "Desktop",
            home / "Escritorio",
            home / "Documents",
            home / "Documentos",
            home / "Downloads",
            home / "Descargas",
            home / "Pictures",
            home / "Imágenes",
            home / "Videos",
            home / "Music",
            home / "Música",
            home / "OneDrive",
            Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        ]
        carpetas_buscar = [c for c in candidatos_primarios if c.exists()]

    encontrados: List[Dict[str, Any]] = []

    for base in carpetas_buscar:
        for root, dirs, files in os.walk(base):
            dirs[:] = [
                d for d in dirs
                if d.lower() not in _IGNORAR_DIRS and not d.startswith(".")
            ]

            for f in files:
                if _es_archivo_secreto_bloqueado(f):
                    continue
                if patron_s in f.lower():
                    full_p = os.path.join(root, f)
                    try:
                        st = os.stat(full_p)
                        tam = _formatear_tamano(st.st_size)
                        fecha = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
                    except Exception:
                        tam = "Desc."
                        fecha = "Desc."

                    encontrados.append({
                        "nombre": f,
                        "ruta": full_p,
                        "tamano": tam,
                        "fecha": fecha
                    })
                    if len(encontrados) >= limite:
                        break

            if len(encontrados) >= limite:
                break
        if len(encontrados) >= limite:
            break

    duracion = time.time() - t0

    if not encontrados:
        return f"🔍 No se encontraron archivos que coincidan con '{patron}' ({duracion:.2f}s)."

    lineas = [f"🔍 Se encontraron {len(encontrados)} archivo(s) para '{patron}' ({duracion:.2f}s):"]
    for i, item in enumerate(encontrados, 1):
        lineas.append(f"{i}. {item['nombre']}  [{item['tamano']} | {item['fecha']}]\n   📁 {item['ruta']}")

    return "\n".join(lineas)


def buscar_texto_en_archivos(
    texto_a_buscar: str,
    ruta_base: str = "",
    extensiones: str = "",
    limite: int = 15
) -> str:
    """
    [Nivel 0 — Solo lectura]
    Busca texto o código DENTRO de los archivos (estilo Grep / Select-String).
    Ideal para encontrar frases, funciones, claves o notas dentro de documentos o proyectos.
    """
    t0 = time.time()
    t_lower = texto_a_buscar.strip().lower()
    if not t_lower:
        return "Error: Especifica el texto a buscar dentro de los archivos."

    base_dir = _resolver_ruta(ruta_base) if ruta_base.strip() else str(_obtener_carpeta_base_proxy("desktop"))
    if not os.path.exists(base_dir):
        return f"Error: La ruta base no existe: '{base_dir}'"

    exts_filtro = tuple(
        e.strip().lower() if e.strip().startswith(".") else f".{e.strip().lower()}"
        for e in extensiones.split(",")
        if e.strip()
    ) if extensiones.strip() else ()

    coincidencias: List[Dict[str, Any]] = []

    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [
            d for d in dirs
            if d.lower() not in _IGNORAR_DIRS and not d.startswith(".")
        ]

        for f in files:
            if _es_archivo_secreto_bloqueado(f):
                continue
            if exts_filtro and not f.lower().endswith(exts_filtro):
                continue

            full_p = os.path.join(root, f)
            try:
                with open(full_p, "r", encoding="utf-8", errors="ignore") as fp:
                    for num_linea, linea in enumerate(fp, 1):
                        if t_lower in linea.lower():
                            coincidencias.append({
                                "archivo": f,
                                "ruta": full_p,
                                "linea": num_linea,
                                "texto": linea.strip()[:140]
                            })
                            if len(coincidencias) >= limite:
                                break
            except Exception:
                continue

            if len(coincidencias) >= limite:
                break
        if len(coincidencias) >= limite:
            break

    duracion = time.time() - t0

    if not coincidencias:
        return f"🔍 No se encontró '{texto_a_buscar}' en los archivos de '{base_dir}' ({duracion:.2f}s)."

    lineas = [f"🔍 Se encontraron {len(coincidencias)} coincidencia(s) de '{texto_a_buscar}' ({duracion:.2f}s):"]
    for i, c in enumerate(coincidencias, 1):
        lineas.append(f"{i}. {c['archivo']} [Línea {c['linea']}]\n   📁 {c['ruta']}\n   💬 \"{c['texto']}\"")

    return "\n".join(lineas)


def obtener_arbol_directorios(ruta: str = "", max_profundidad: int = 2) -> str:
    """
    [Nivel 0 — Solo lectura]
    Genera un árbol visual (ASCII) de carpetas y archivos en una ruta.
    Respeta la profundidad máxima y oculta carpetas basura de sistema.
    """
    ruta_dir = _resolver_ruta(ruta) if ruta.strip() else str(_obtener_carpeta_base_proxy("desktop"))
    if not os.path.exists(ruta_dir):
        return f"Error: La ruta no existe: '{ruta_dir}'"
    if not os.path.isdir(ruta_dir):
        return f"Error: La ruta no es una carpeta: '{ruta_dir}'"

    arbol = [f"📦 {os.path.abspath(ruta_dir)}"]

    def _explorar(camino_actual: str, prefijo: str, prof: int):
        if prof > max_profundidad:
            return
        try:
            items = os.listdir(camino_actual)
        except Exception:
            return

        items = [i for i in items if not i.startswith(".") and i.lower() not in _IGNORAR_DIRS]
        items.sort(key=lambda x: (not os.path.isdir(os.path.join(camino_actual, x)), x.lower()))

        total = len(items)
        for i, item in enumerate(items):
            es_ultimo = (i == total - 1)
            conector = "└── " if es_ultimo else "├── "
            nuevo_prefijo = prefijo + ("    " if es_ultimo else "│   ")
            item_path = os.path.join(camino_actual, item)

            if os.path.isdir(item_path):
                arbol.append(f"{prefijo}{conector}📁 {item}/")
                _explorar(item_path, nuevo_prefijo, prof + 1)
            else:
                arbol.append(f"{prefijo}{conector}📄 {item}")

    _explorar(ruta_dir, "", 1)
    return "\n".join(arbol[:120])  # Limitar a 120 líneas para no desbordar



# =============================================================================
# 5. CONTROL Y MANIPULACIÓN DIRECTA DE ARCHIVOS (JARVIS FILE SYSTEM)
# =============================================================================
def abrir_archivo(ruta_o_nombre: str) -> str:
    """[Nivel 1 — Reversible / Cotidiano] Abre cualquier archivo (PDF, documento, imagen, código, etc.) con su aplicación predeterminada."""
    if _es_archivo_secreto_bloqueado(ruta_o_nombre):
        return "🛑 Acceso bloqueado por seguridad: No está permitido abrir archivos de secretos (.env, .key o credenciales)."
    ruta_res = _resolver_ruta(ruta_o_nombre)
    ruta = _localizar_archivo_existente(ruta_res)
    if _es_archivo_secreto_bloqueado(ruta):
        return "🛑 Acceso bloqueado por seguridad: No está permitido abrir archivos de secretos (.env, .key o credenciales)."

    if not os.path.exists(ruta):
        nombre_buscar = os.path.basename(ruta_res)
        res = buscar_archivos(nombre_buscar, limite=1)
        lineas = res.splitlines()
        ruta_encontrada = None
        for l in lineas:
            if "📁 " in l:
                ruta_encontrada = l.split("📁 ")[-1].strip()
                break
        if ruta_encontrada and os.path.exists(ruta_encontrada):
            ruta = ruta_encontrada
        else:
            return f"❌ No se encontró el archivo: '{ruta_o_nombre}'."

    if _es_archivo_secreto_bloqueado(ruta):
        return "🛑 Acceso bloqueado por seguridad: No está permitido abrir archivos de secretos (.env, .key o credenciales)."

    try:
        os.startfile(ruta)
        return f"✅ Archivo abierto exitosamente con su programa predeterminado:\n📁 {ruta}"
    except Exception as e:
        return f"❌ Error al abrir el archivo '{ruta}': {str(e)}"


_NOMBRES_SECRETOS_BLOQUEADOS = frozenset({
    ".env", ".bitacora_key", "config.json"
})
_NOMBRES_SAGRADOS_PROTEGIDOS = frozenset({
    "bitacora.db", "memoria_alen.json", "relacion.json", "historial.json", "memoria_episodica.db"
})


def _es_archivo_secreto_bloqueado(ruta: str) -> bool:
    """Impide leer o modificar archivos con credenciales, tokens o llaves de cifrado."""
    nombre = os.path.basename(str(ruta or "").strip().rstrip("\\/")).lower()
    if nombre in _NOMBRES_SECRETOS_BLOQUEADOS or nombre.startswith(".env.") or nombre.endswith(".key"):
        return True
    return False


def _es_dato_sagrado_protegido(ruta: str) -> bool:
    """Impide sobrescribir, borrar o mover directamente las bases de datos y memorias sagradas de Alen."""
    nombre = os.path.basename(str(ruta or "").strip().rstrip("\\/")).lower()
    if nombre in _NOMBRES_SAGRADOS_PROTEGIDOS or _es_archivo_secreto_bloqueado(ruta):
        return True
    return False


def leer_archivo(ruta: str, lineas_max: int = 100) -> str:
    """[Nivel 0 — Solo lectura] Lee el contenido de un archivo de texto o código en la laptop."""
    if _es_archivo_secreto_bloqueado(ruta):
        return "🛑 Acceso bloqueado por seguridad: No está permitido leer archivos de secretos (.env, .key o credenciales)."
    ruta_res = _resolver_ruta(ruta)
    ruta_limpia = _localizar_archivo_existente(ruta_res)
    if _es_archivo_secreto_bloqueado(ruta_limpia):
        return "🛑 Acceso bloqueado por seguridad: No está permitido leer archivos de secretos (.env, .key o credenciales)."

    if not os.path.exists(ruta_limpia):
        return f"❌ El archivo no existe: '{ruta_limpia}'"
    if os.path.isdir(ruta_limpia):
        return f"❌ '{ruta_limpia}' es una carpeta, no un archivo. Usa listar_carpeta."

    contenido = None
    for enc in ["utf-8", "latin-1", "cp1252"]:
        try:
            with open(ruta_limpia, "r", encoding=enc) as f:
                contenido = f.readlines()
            break
        except Exception:
            continue

    if contenido is None:
        return f"❌ No se pudo leer el archivo '{ruta_limpia}' (posiblemente sea un archivo binario o esté protegido)."

    total_lineas = len(contenido)
    fragmento = contenido[:lineas_max]
    texto = "".join(fragmento)

    res = f"📄 Archivo: {os.path.basename(ruta_limpia)} ({total_lineas} líneas totales)\n\n{texto}"
    if total_lineas > lineas_max:
        res += f"\n\n... [Truncado: se mostraron {lineas_max} de {total_lineas} líneas]."
    return res


_CHECKPOINTS_DIR = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) / ".gaby_checkpoints"
_MAX_CHECKPOINTS_GUARDADOS = 20


def _crear_checkpoint_archivo(ruta_limpia: str) -> Optional[str]:
    """
    Guarda un snapshot transparente del archivo antes de que Gaby lo modifique o sobrescriba.
    Mantiene como máximo los últimos _MAX_CHECKPOINTS_GUARDADOS snapshots en disco.
    """
    if not os.path.exists(ruta_limpia) or os.path.isdir(ruta_limpia):
        return None
    try:
        import hashlib
        _obtener_checkpoints_dir().mkdir(parents=True, exist_ok=True)
        ruta_abs = os.path.abspath(ruta_limpia)
        clave_hash = hashlib.sha256(ruta_abs.lower().encode("utf-8")).hexdigest()[:12]
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        nombre_bak = f"{clave_hash}_{ts}.bak"
        ruta_bak = _obtener_checkpoints_dir() / nombre_bak
        shutil.copy2(ruta_abs, str(ruta_bak))

        index_path = _obtener_checkpoints_dir() / "index.json"
        index_data: List[Dict[str, Any]] = []
        if index_path.exists():
            try:
                index_data = json.loads(index_path.read_text(encoding="utf-8"))
            except Exception:
                index_data = []

        index_data.append({
            "ruta_original": ruta_abs,
            "clave_hash": clave_hash,
            "archivo_bak": nombre_bak,
            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })

        if len(index_data) > _MAX_CHECKPOINTS_GUARDADOS:
            antiguos = index_data[:-_MAX_CHECKPOINTS_GUARDADOS]
            index_data = index_data[-_MAX_CHECKPOINTS_GUARDADOS:]
            for item in antiguos:
                viejo_bak = _obtener_checkpoints_dir() / item.get("archivo_bak", "")
                if viejo_bak.exists():
                    try:
                        viejo_bak.unlink()
                    except Exception:
                        pass

        index_path.write_text(json.dumps(index_data, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(ruta_bak)
    except Exception:
        return None


def _validar_sintaxis_post_edicion(ruta_limpia: str, contenido: str) -> str:
    """
    Valida en memoria la sintaxis del archivo recién editado (.py, .json, .java/.ts/.js/.cs/.php).
    Devuelve cadena vacía si es válido o un aviso claro si se introdujo un error de sintaxis.
    """
    ext = os.path.splitext(ruta_limpia)[1].lower()
    if ext == ".py":
        try:
            import ast
            ast.parse(contenido, filename=os.path.basename(ruta_limpia))
            return " | ✅ Sintaxis Python AST verificada."
        except SyntaxError as se:
            return f"\n⚠️ ALERTA DE SINTAXIS PYTHON (Línea {se.lineno}): {se.msg}. Corrige este error o usa deshacer_cambio_archivo."
    elif ext == ".json":
        try:
            json.loads(contenido)
            return " | ✅ Sintaxis JSON verificada."
        except Exception as je:
            return f"\n⚠️ ALERTA DE SINTAXIS JSON: {je}. Corrige este error o usa deshacer_cambio_archivo."
    elif ext in (".java", ".ts", ".tsx", ".js", ".jsx", ".cs", ".php", ".kt"):
        abiertas = contenido.count("{")
        cerradas = contenido.count("}")
        if abiertas != cerradas:
            return (
                f"\n⚠️ ALERTA DE BALANCE DE LLAVES: '{os.path.basename(ruta_limpia)}' tiene {abiertas} '{{' "
                f"y {cerradas} '}}'. Revisa el bloque o usa deshacer_cambio_archivo."
            )
        return f" | ✅ Balance estructural ({ext}) verificado."
    return ""


def _reemplazar_con_fuzzy_match(contenido: str, buscar: str, reemplazo: str) -> Optional[str]:
    """
    Intenta reemplazar 'buscar' por 'reemplazo' en 'contenido' con 3 niveles:
    1. Coincidencia exacta literal.
    2. Coincidencia normalizando saltos de línea CRLF/LF.
    3. Coincidencia línea por línea ignorando espacios finales y diferencias menores de indentación.
    """
    if buscar in contenido:
        return contenido.replace(buscar, reemplazo, 1)

    usa_crlf = "\r\n" in contenido
    contenido_lf = contenido.replace("\r\n", "\n")
    buscar_lf = buscar.replace("\r\n", "\n")
    reemplazo_lf = reemplazo.replace("\r\n", "\n")

    if buscar_lf in contenido_lf:
        res_lf = contenido_lf.replace(buscar_lf, reemplazo_lf, 1)
        return res_lf.replace("\n", "\r\n") if usa_crlf else res_lf

    lineas_cont = contenido_lf.splitlines()
    lineas_busc = [l.strip() for l in buscar_lf.splitlines() if l.strip()]
    if not lineas_busc:
        return None

    lineas_busc_raw = buscar_lf.splitlines()
    n_busc = len(lineas_busc_raw)
    if n_busc <= len(lineas_cont):
        for idx in range(len(lineas_cont) - n_busc + 1):
            ventana = lineas_cont[idx : idx + n_busc]
            if all(a.strip() == b.strip() for a, b in zip(ventana, lineas_busc_raw)):
                nuevas_lineas = lineas_cont[:idx] + reemplazo_lf.splitlines() + lineas_cont[idx + n_busc:]
                sep = "\r\n" if usa_crlf else "\n"
                final_nl = sep if contenido.endswith(("\n", "\r\n")) else ""
                return sep.join(nuevas_lineas) + final_nl

    return None


def escribir_archivo(ruta: str, contenido: str, sobrescribir: bool = True) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Crea o sobreescribe un archivo en cualquier ruta de la laptop, creando un checkpoint previo si ya existía.
    """
    if _es_dato_sagrado_protegido(ruta):
        return "🛑 Operación bloqueada por seguridad: No está permitido sobrescribir directamente secretos (.env, .key) ni bases de datos sagradas de Alen (bitacora.db, memoria_alen.json, relacion.json)."
    ruta_limpia = _resolver_ruta(ruta)
    if _es_dato_sagrado_protegido(ruta_limpia):
        return "🛑 Operación bloqueada por seguridad: No está permitido sobrescribir directamente secretos (.env, .key) ni bases de datos sagradas de Alen (bitacora.db, memoria_alen.json, relacion.json)."
    if os.path.exists(ruta_limpia) and not sobrescribir:
        return f"⚠️ El archivo '{ruta_limpia}' ya existe y sobrescribir está desactivado."

    try:
        directorio = os.path.dirname(ruta_limpia)
        if directorio:
            os.makedirs(directorio, exist_ok=True)

        tenia_previo = os.path.exists(ruta_limpia)
        if tenia_previo:
            _crear_checkpoint_archivo(ruta_limpia)

        with open(ruta_limpia, "w", encoding="utf-8") as f:
            f.write(contenido)

        tam = _formatear_tamano(os.path.getsize(ruta_limpia))
        aviso_lint = _validar_sintaxis_post_edicion(ruta_limpia, contenido)
        nota_chk = " (Checkpoint previo guardado)" if tenia_previo else ""
        return f"✅ Archivo guardado exitosamente ({tam}){nota_chk}{aviso_lint}:\n📁 {ruta_limpia}"
    except Exception as e:
        return f"❌ Error al escribir en '{ruta_limpia}': {str(e)}"


def modificar_archivo(ruta: str, texto_a_reemplazar: str, nuevo_texto: str) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Reemplaza un bloque de texto o código en un archivo existente con soporte para
    coincidencia exacta o difusa (CRLF/indentación), checkpoint previo automático y validación de sintaxis.
    """
    if _es_dato_sagrado_protegido(ruta):
        return "🛑 Operación bloqueada por seguridad: No está permitido modificar directamente secretos (.env, .key) ni bases de datos sagradas de Alen."
    ruta_res = _resolver_ruta(ruta)
    ruta_limpia = _localizar_archivo_existente(ruta_res)
    if _es_dato_sagrado_protegido(ruta_limpia):
        return "🛑 Operación bloqueada por seguridad: No está permitido modificar directamente secretos (.env, .key) ni bases de datos sagradas de Alen."

    if not os.path.exists(ruta_limpia):
        return f"❌ El archivo no existe: '{ruta_limpia}'"

    try:
        with open(ruta_limpia, "r", encoding="utf-8") as f:
            contenido = f.read()

        nuevo_contenido = _reemplazar_con_fuzzy_match(contenido, texto_a_reemplazar, nuevo_texto)
        if nuevo_contenido is None:
            return (
                f"⚠️ No se encontró el bloque especificado en '{os.path.basename(ruta_limpia)}'. "
                f"Usa leer_archivo para verificar las líneas exactas antes de volver a intentar."
            )

        _crear_checkpoint_archivo(ruta_limpia)

        with open(ruta_limpia, "w", encoding="utf-8") as f:
            f.write(nuevo_contenido)

        aviso_lint = _validar_sintaxis_post_edicion(ruta_limpia, nuevo_contenido)
        return f"✅ Archivo modificado quirúrgicamente (Checkpoint guardado){aviso_lint}:\n📁 {ruta_limpia}"
    except Exception as e:
        return f"❌ Error al modificar el archivo: {str(e)}"


def deshacer_cambio_archivo(ruta: str) -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Restaura un archivo a su versión inmediatamente anterior usando el último checkpoint
    guardado antes de que Gaby lo modificara o sobrescribiera.
    """
    ruta_res = _resolver_ruta(ruta)
    ruta_limpia = _localizar_archivo_existente(ruta_res)
    ruta_abs = os.path.abspath(ruta_limpia)
    nombre_base = os.path.basename(ruta_abs).lower()

    index_path = _obtener_checkpoints_dir() / "index.json"
    if not index_path.exists():
        return "⚠️ No hay checkpoints registrados todavía para deshacer cambios."

    try:
        index_data: List[Dict[str, Any]] = json.loads(index_path.read_text(encoding="utf-8"))
    except Exception:
        return "❌ Error al leer el índice de checkpoints."

    candidato_idx = None
    for i in range(len(index_data) - 1, -1, -1):
        orig = index_data[i].get("ruta_original", "")
        if os.path.abspath(orig).lower() == ruta_abs.lower() or os.path.basename(orig).lower() == nombre_base:
            candidato_idx = i
            break

    if candidato_idx is None:
        return f"⚠️ No se encontró ningún checkpoint previo para '{os.path.basename(ruta_abs)}'."

    registro = index_data.pop(candidato_idx)
    ruta_bak = _obtener_checkpoints_dir() / registro.get("archivo_bak", "")
    destino_real = registro.get("ruta_original", ruta_abs)

    if not ruta_bak.exists():
        return f"❌ El archivo de respaldo '{ruta_bak.name}' ya no existe en disco."

    try:
        shutil.copy2(str(ruta_bak), destino_real)
        try:
            ruta_bak.unlink()
        except Exception:
            pass
        index_path.write_text(json.dumps(index_data, ensure_ascii=False, indent=2), encoding="utf-8")
        return (
            f"⏪ Cambio deshecho exitosamente. El archivo fue restaurado a su estado del {registro.get('timestamp')}:\n"
            f"📁 {destino_real}"
        )
    except Exception as e:
        return f"❌ Error al restaurar el checkpoint: {e}"


def borrar_archivo(ruta: str, enviar_papelera: bool = True) -> str:
    """
    [Nivel 1 / Nivel 3 — Papelera o borrado permanente]
    Elimina un archivo o carpeta.
    Por defecto lo envía a la Papelera de Reciclaje (seguro para poder recuperarlo).
    """
    if _es_dato_sagrado_protegido(ruta):
        return "🛑 Operación bloqueada por seguridad: No está permitido borrar secretos (.env, .key) ni bases de datos sagradas de Alen (bitacora.db, memoria_alen.json, relacion.json)."
    ruta_res = _resolver_ruta(ruta)
    ruta_limpia = _localizar_archivo_existente(ruta_res)
    if _es_dato_sagrado_protegido(ruta_limpia):
        return "🛑 Operación bloqueada por seguridad: No está permitido borrar secretos (.env, .key) ni bases de datos sagradas de Alen (bitacora.db, memoria_alen.json, relacion.json)."

    if not os.path.exists(ruta_limpia):
        return f"❌ No se encontró el elemento a borrar: '{ruta_limpia}'"

    try:
        es_directorio = os.path.isdir(ruta_limpia)
        nombre = os.path.basename(ruta_limpia)

        if enviar_papelera:
            if _obtener_send2trash() is None:
                return (
                    "❌ Operación cancelada por seguridad: 'send2trash' no está disponible "
                    "y no se eliminará permanentemente sin confirmación explícita (enviar_papelera=False)."
                )
            _obtener_send2trash().send2trash(ruta_limpia)
            tipo = "Carpeta enviada" if es_directorio else "Archivo enviado"
            return f"🗑️ {tipo} a la Papelera de Reciclaje exitosamente:\n{nombre}"
        else:
            if es_directorio:
                shutil.rmtree(ruta_limpia)
                return f"⚠️ Carpeta eliminada permanentemente: {nombre}"
            else:
                os.remove(ruta_limpia)
                return f"⚠️ Archivo eliminado permanentemente: {nombre}"
    except Exception as e:
        return f"❌ Error al borrar '{ruta_limpia}': {str(e)}"


def listar_carpeta(ruta: str = "", mostrar_ocultos: bool = False) -> str:
    """[Nivel 0 — Solo lectura] Muestra el contenido detallado de una carpeta (archivos, subcarpetas, tamaños y fechas)."""
    ruta_base = _resolver_ruta(ruta) if ruta.strip() else str(_obtener_carpeta_base_proxy("desktop"))

    if not os.path.exists(ruta_base):
        return f"❌ La ruta no existe: '{ruta_base}'"
    if not os.path.isdir(ruta_base):
        return f"❌ La ruta no es una carpeta: '{ruta_base}'"

    try:
        elementos = os.listdir(ruta_base)
        carpetas = []
        archivos = []

        for e in elementos:
            if not mostrar_ocultos and e.startswith("."):
                continue
            full_p = os.path.join(ruta_base, e)
            try:
                st = os.stat(full_p)
                fecha = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
                if os.path.isdir(full_p):
                    carpetas.append((e, fecha))
                else:
                    tam = _formatear_tamano(st.st_size)
                    archivos.append((e, tam, fecha))
            except Exception:
                pass

        carpetas.sort(key=lambda x: x[0].lower())
        archivos.sort(key=lambda x: x[0].lower())

        lineas = [f"📂 Carpeta: {ruta_base} ({len(carpetas)} carpetas, {len(archivos)} archivos):"]
        for c, f_date in carpetas:
            lineas.append(f"  📁 [{f_date}] {c}/")
        for a, tam, f_date in archivos:
            lineas.append(f"  📄 [{f_date}] {a} ({tam})")

        return "\n".join(lineas)
    except Exception as e:
        return f"❌ Error al listar la carpeta: {str(e)}"


def mover_o_renombrar_archivo(origen: str, destino: str) -> str:
    """[Nivel 1 — Reversible / Cotidiano] Mueve o renombra un archivo o carpeta a una nueva ubicación."""
    if _es_dato_sagrado_protegido(origen) or _es_dato_sagrado_protegido(destino):
        return "🛑 Operación bloqueada por seguridad: No está permitido mover o renombrar secretos (.env, .key) ni bases de datos sagradas de Alen."
    orig = _localizar_archivo_existente(_resolver_ruta(origen))
    dest = _resolver_ruta(destino)
    if _es_dato_sagrado_protegido(orig) or _es_dato_sagrado_protegido(dest):
        return "🛑 Operación bloqueada por seguridad: No está permitido mover o renombrar secretos (.env, .key) ni bases de datos sagradas de Alen."

    if not os.path.exists(orig):
        return f"❌ El elemento de origen no existe: '{orig}'"

    try:
        directorio_dest = os.path.dirname(dest)
        if directorio_dest:
            os.makedirs(directorio_dest, exist_ok=True)

        shutil.move(orig, dest)
        return f"✅ Elemento movido/renombrado exitosamente:\nDe: {orig}\nA:  {dest}"
    except Exception as e:
        return f"❌ Error al mover o renombrar: {str(e)}"


def comprimir_o_descomprimir(accion: str, ruta_origen: str, ruta_destino: str = "") -> str:
    """
    [Nivel 1 — Reversible / Cotidiano]
    Comprime o descomprime archivos en formato .zip.
    Acciones:
    - 'comprimir': crea un archivo ZIP a partir de un archivo o carpeta.
    - 'descomprimir': extrae un archivo ZIP en la carpeta de destino.
    """
    acc = accion.strip().lower()
    if _es_dato_sagrado_protegido(ruta_origen):
        return "🛑 Operación bloqueada por seguridad: No está permitido comprimir secretos (.env, .key) ni bases de datos sagradas de Alen."
    if ruta_destino.strip() and _es_dato_sagrado_protegido(ruta_destino):
        return "🛑 Operación bloqueada por seguridad: El destino apunta a un archivo protegido."

    orig = _localizar_archivo_existente(_resolver_ruta(ruta_origen))
    if _es_dato_sagrado_protegido(orig):
        return "🛑 Operación bloqueada por seguridad: No está permitido comprimir secretos (.env, .key) ni bases de datos sagradas de Alen."
    if not os.path.exists(orig):
        return f"Error: La ruta de origen no existe: '{orig}'"

    try:
        # 1. COMPRIMIR
        if acc in ("comprimir", "zip"):
            if ruta_destino.strip():
                dest_zip = _resolver_ruta(ruta_destino.strip().strip('\"'))
                if not dest_zip.lower().endswith(".zip"):
                    dest_zip = f"{dest_zip}.zip"
            else:
                dest_zip = f"{orig}.zip" if not orig.lower().endswith(".zip") else f"{orig[:-4]}_comprimido.zip"

            if _es_dato_sagrado_protegido(dest_zip):
                return "🛑 Operación bloqueada por seguridad: El destino apunta a un archivo protegido."

            dest_zip_abs = os.path.abspath(dest_zip)
            parent_zip = os.path.dirname(dest_zip_abs)
            if parent_zip:
                os.makedirs(parent_zip, exist_ok=True)

            if os.path.isdir(orig):
                orig_abs = os.path.abspath(orig)
                with zipfile.ZipFile(dest_zip_abs, "w", zipfile.ZIP_DEFLATED) as zf:
                    for root_w, dirs_w, files_w in os.walk(orig_abs):
                        dirs_w[:] = [
                            d for d in dirs_w
                            if d.lower() not in _IGNORAR_DIRS and not d.startswith(".")
                        ]
                        for f_w in files_w:
                            if _es_dato_sagrado_protegido(f_w):
                                continue
                            full_f = os.path.join(root_w, f_w)
                            if os.path.abspath(full_f) == dest_zip_abs or _es_dato_sagrado_protegido(full_f):
                                continue
                            arc_rel = os.path.relpath(full_f, orig_abs)
                            zf.write(full_f, arcname=arc_rel)
            else:
                with zipfile.ZipFile(dest_zip_abs, "w", zipfile.ZIP_DEFLATED) as zf:
                    zf.write(orig, arcname=os.path.basename(orig))

            tam = _formatear_tamano(os.path.getsize(dest_zip_abs))
            return f"✅ Archivo ZIP creado exitosamente ({tam}):\n📁 {dest_zip_abs}"

        # 2. DESCOMPRIMIR
        elif acc in ("descomprimir", "unzip", "extraer"):
            if not orig.lower().endswith(".zip"):
                return "Error: El archivo de origen debe tener extensión .zip."

            if ruta_destino.strip():
                dest_dir = _resolver_ruta(ruta_destino.strip().strip('\"'))
            else:
                dest_dir = os.path.splitext(orig)[0]

            dest_root = Path(dest_dir).resolve()
            with zipfile.ZipFile(orig, "r") as zf:
                for member in zf.infolist():
                    norm_member = member.filename.replace("\\", "/")
                    partes_m = [p for p in norm_member.split("/") if p]
                    if ".." in partes_m or norm_member.startswith("/"):
                        return f"🛑 Extracción bloqueada por seguridad (Zip Slip detectado): '{member.filename}'"
                    destino_miembro = (dest_root / norm_member).resolve()
                    if not destino_miembro.is_relative_to(dest_root):
                        return f"🛑 Extracción bloqueada por seguridad (Zip Slip detectado): '{member.filename}'"
                    if _es_dato_sagrado_protegido(str(destino_miembro)) or _es_dato_sagrado_protegido(member.filename):
                        return f"🛑 Extracción bloqueada por seguridad: el ZIP contiene un archivo protegido ('{member.filename}')."
                os.makedirs(dest_root, exist_ok=True)
                zf.extractall(dest_root)

            return f"✅ Archivo ZIP extraído exitosamente en:\n📁 {dest_root}"

        else:
            return f"Acción desconocida '{accion}'. Usa 'comprimir' o 'descomprimir'."
    except Exception as e:
        return f"❌ Error durante la compresión/descompresión: {str(e)}"

def _obtener_checkpoints_dir() -> Path:
    mod_sis = sys.modules.get("herramientas.sistema")
    return Path(getattr(mod_sis, "_CHECKPOINTS_DIR", _CHECKPOINTS_DIR))


def _obtener_send2trash():
    mod_sis = sys.modules.get("herramientas.sistema")
    if mod_sis is not None and hasattr(mod_sis, "send2trash"):
        return getattr(mod_sis, "send2trash")
    return send2trash


def _obtener_carpeta_base_proxy(nombre: str) -> Path:
    mod_sis = sys.modules.get("herramientas.sistema")
    fn = getattr(mod_sis, "_obtener_carpeta_base_usuario", None) if mod_sis is not None else None
    if fn is not None and fn is not _obtener_carpeta_base_usuario:
        return fn(nombre)
    return _obtener_carpeta_base_usuario(nombre)
