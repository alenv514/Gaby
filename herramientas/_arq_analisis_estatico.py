# =============================================================================

# herramientas/_arq_analisis_estatico.py — Detección de Stack y Auditoría Estática

# =============================================================================

import ast
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

_RAIZ_GABY = Path(__file__).resolve().parent.parent

_DIRECTORIOS_IGNORADOS: Set[str] = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
    ".idea", ".vscode", "backups", "backups_seguridad", "temp_tts_output",
    ".next", ".nuxt", "coverage", "htmlcov", "eggs", ".eggs",
    "obj", "bin", "Migrations", "migrations", "TestResults",
    "vendor", "bower_components", "target", ".gradle", ".mvn",
    "packages", "third_party", "externals",
}
# Carpetas de librerías de terceros (vendoreadas o assets): no son deuda técnica propia
_CARPETAS_TERCEROS: Set[str] = {
    "vendor", "plugins", "third_party", "externals", "bower_components",
    "jquery", "easyui", "bootstrap", "fontawesome", "select2",
    "tinymce", "ckeditor", "datagrid", "summernote", "chartjs",
    "fpdf", "fpdf186", "tcpdf", "mpdf", "phpmailer", "dompdf",
    "datatables", "sweetalert", "moment",
}
# Sufijos de archivos autogenerados o minificados: no son deuda técnica humana
_SUFIJOS_GENERADOS: Tuple[str, ...] = (
    ".d.ts", ".min.js", ".min.css", ".bundle.js", ".bundle.css",
    "-min.js", "-min.css", ".chunk.js", ".vendor.js",
    ".g.cs", ".g.i.cs", ".designer.cs", ".assemblyinfo.cs",
)
_PREFIJOS_ARCHIVOS_TERCEROS: Tuple[str, ...] = (
    "jquery", "bootstrap", "easyui", "sweetalert", "select2",
    "datatables", "chart.", "chart-", "chartjs", "moment.", "moment-",
    "axios", "lodash", "underscore", "popper", "alpine",
    "htmx", "fpdf", "tcpdf", "mpdf", "dompdf", "tailwind",
    "adminlte", "fontawesome", "tinymce", "ckeditor", "summernote",
    "fullcalendar", "apexcharts", "echarts", "d3.", "three.",
)
_EXTENSIONES_CODIGO: Dict[str, str] = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript",
    ".jsx": "React JSX", ".tsx": "React TSX", ".html": "HTML",
    ".css": "CSS", ".sql": "SQL", ".java": "Java", ".cs": "C#",
    ".razor": "Blazor Razor",
    ".php": "PHP", ".phtml": "PHP",
    ".go": "Go", ".rs": "Rust", ".cpp": "C++", ".c": "C",
    ".kt": "Kotlin", ".kts": "Kotlin", ".swift": "Swift",
    ".dart": "Dart", ".rb": "Ruby", ".ex": "Elixir", ".exs": "Elixir",
    ".scala": "Scala", ".lua": "Lua",
}
def _resolver_directorio_proyecto(ruta_str: str) -> Path:
    """Resuelve la ruta de un proyecto de forma inteligente y segura (incluyendo coincidencia difusa ante errores de tipeo)."""
    if not ruta_str or not ruta_str.strip():
        return _RAIZ_GABY
    limpia = ruta_str.strip().strip('"\' ')
    if limpia.lower() in (".", "gaby", "actual", "este proyecto"):
        return _RAIZ_GABY
    try:
        from herramientas.sistema import _resolver_ruta
        candidato = Path(_resolver_ruta(limpia))
        if candidato.exists():
            return candidato if candidato.is_dir() else candidato.parent
    except OSError:
        pass
    p = Path(os.path.expanduser(os.path.expandvars(limpia)))
    if p.exists():
        return p if p.is_dir() else p.parent
    home = Path.home()
    bases = (
        _RAIZ_GABY.parent,
        home,
        home / "Desktop",
        home / "OneDrive" / "Desktop",
        home / "OneDrive" / "Escritorio",
        home / "Documents",
        home / "Documents" / "Trabajo",
        home / "Documents" / "Trabajo" / "UTA",
        home / "Documents" / "Proyectos",
        home / "IdeaProjects",
        home / "Projects",
    )
    for base in bases:
        posible = base / limpia
        if posible.exists() and posible.is_dir():
            return posible

    # Si es un nombre corto de proyecto (sin barras de ruta explícita), buscar coincidencia difusa en carpetas locales
    if "/" not in limpia and "\\" not in limpia and ":" not in limpia:
        from difflib import SequenceMatcher
        q_norm = re.sub(r"[^a-z0-9]", "", limpia.lower())
        if len(q_norm) >= 3:
            mejor_dir: Optional[Path] = None
            mejor_score = 0.0
            for base in bases:
                if not base.exists() or not base.is_dir():
                    continue
                try:
                    for sub in base.iterdir():
                        if not sub.is_dir() or sub.name.startswith("."):
                            continue
                        s_norm = re.sub(r"[^a-z0-9]", "", sub.name.lower())
                        if not s_norm:
                            continue
                        if q_norm == s_norm:
                            return sub
                        ratio = SequenceMatcher(None, q_norm, s_norm).ratio()
                        if (q_norm in s_norm or s_norm in q_norm) and len(s_norm) >= 3:
                            ratio = max(ratio, 0.85)
                        if ratio > mejor_score:
                            mejor_score = ratio
                            mejor_dir = sub
                except OSError:
                    continue
            if mejor_dir is not None and mejor_score >= 0.78:
                return mejor_dir
    return p
def _detectar_stack_proyecto(ruta_dir: Path, conteo_lenguajes: Dict[str, int]) -> List[str]:
    """Detecta tecnologías, frameworks y herramientas presentes en el directorio."""
    stack = [f"{l} ({c} archivos)" for l, c in sorted(conteo_lenguajes.items(), key=lambda x: x[1], reverse=True) if c > 0]
    marcadores = [
        ("pyproject.toml", "PyProject"), ("requirements.txt", "Pip/Requirements"),
        ("package.json", "Node.js/NPM"), ("tsconfig.json", "TypeScript Config"),
        ("turbo.json", "Turborepo Monorepo"), ("Dockerfile", "Docker"),
        ("docker-compose.yml", "Docker Compose"), (".git", "Git"),
        ("AGENTS.md", "Gobernanza IA (AGENTS.md)"), ("pytest.ini", "Pytest"),
        ("composer.json", "Composer (PHP)"), ("index.php", "PHP Web Application"),
        ("pom.xml", "Maven (Java)"), ("build.gradle", "Gradle (Java/Kotlin)"),
        ("build.gradle.kts", "Gradle Kotlin DSL"), ("go.mod", "Go Modules (Golang)"),
        ("Cargo.toml", "Cargo (Rust)"), ("pubspec.yaml", "Pub/Flutter (Dart)"),
        ("Gemfile", "Bundler (Ruby)"), ("mix.exs", "Mix (Elixir)"),
        ("CMakeLists.txt", "CMake (C/C++)"), ("Package.swift", "SwiftPM (Swift)"),
    ]
    for archivo, etiqueta in marcadores:
        if (ruta_dir / archivo).exists():
            stack.append(etiqueta)
    if list(ruta_dir.rglob("schema.prisma")):
        stack.append("Prisma ORM")
    if (ruta_dir / "apps").is_dir() and (ruta_dir / "services").is_dir():
        stack.append("Estructura Monorepo (apps/ + services/)")
    if any(ruta_dir.glob("*.sln")) or any(ruta_dir.glob("*.slnx")):
        stack.append(".NET Solution")
    return stack

def _extraer_dependencias_manifiestos(ruta_dir: Path) -> List[str]:
    """Pilar 1: Abre y lee el interior real de composer.json, package.json, pom.xml, .csproj y requirements.txt."""
    deps: List[str] = []

    # 1. PHP composer.json
    comp_file = ruta_dir / "composer.json"
    if comp_file.is_file():
        try:
            d = json.loads(comp_file.read_text(encoding="utf-8", errors="replace"))
            for sec in ("require", "require-dev"):
                for k, v in (d.get(sec) or {}).items():
                    deps.append(f"composer:{k}({v})")
        except Exception:
            pass

    # 2. Node.js / TS package.json
    pkg_file = ruta_dir / "package.json"
    if pkg_file.is_file():
        try:
            d = json.loads(pkg_file.read_text(encoding="utf-8", errors="replace"))
            for sec in ("dependencies", "devDependencies"):
                for k, v in list((d.get(sec) or {}).items())[:12]:
                    deps.append(f"npm:{k}({v})")
        except Exception:
            pass

    # 3. Java pom.xml
    pom_file = ruta_dir / "pom.xml"
    if pom_file.is_file():
        try:
            raw_pom = pom_file.read_text(encoding="utf-8", errors="replace")
            for art in re.findall(r"<dependency>[\s\S]*?<artifactId>\s*([^<\s]+)\s*</artifactId>[\s\S]*?</dependency>", raw_pom)[:12]:
                deps.append(f"maven:{art}")
        except Exception:
            pass

    # 4. .NET *.csproj
    for csproj in list(ruta_dir.glob("*.csproj")) + list(ruta_dir.glob("*/*.csproj")):
        try:
            raw_cs = csproj.read_text(encoding="utf-8", errors="replace")
            for pkg in re.findall(r'<PackageReference\s+Include="([^"]+)"', raw_cs)[:10]:
                deps.append(f"nuget:{pkg}")
        except Exception:
            pass

    # 5. Python requirements.txt y pyproject.toml
    req_file = ruta_dir / "requirements.txt"
    if req_file.is_file():
        try:
            for line in req_file.read_text(encoding="utf-8", errors="replace").splitlines():
                limpia = line.strip()
                if limpia and not limpia.startswith("#"):
                    pkg_name = re.split(r"[>=<!~\[\s]", limpia)[0]
                    if pkg_name:
                        deps.append(f"pip:{pkg_name}")
        except Exception:
            pass
    pyproj = ruta_dir / "pyproject.toml"
    if pyproj.is_file():
        try:
            raw_pp = pyproj.read_text(encoding="utf-8", errors="replace")
            for p_dep in re.findall(r'^\s*"([a-zA-Z0-9_\-]+)(?:[>=<!~].*)?"\s*,?\s*$', raw_pp, re.MULTILINE)[:10]:
                deps.append(f"pyproject:{p_dep}")
        except Exception:
            pass

    # 6. Go go.mod
    gomod = ruta_dir / "go.mod"
    if gomod.is_file():
        try:
            raw_go = gomod.read_text(encoding="utf-8", errors="replace")
            for mod_path, ver in re.findall(r"^\s*([a-zA-Z0-9_.\-/]+\.[a-zA-Z0-9_.\-/]+)\s+(v[0-9][^\s/]*)", raw_go, re.MULTILINE)[:12]:
                deps.append(f"go:{mod_path}({ver})")
        except Exception:
            pass

    # 7. Rust Cargo.toml
    cargo = ruta_dir / "Cargo.toml"
    if cargo.is_file():
        try:
            raw_cg = cargo.read_text(encoding="utf-8", errors="replace")
            if "[dependencies]" in raw_cg:
                sec_dep = raw_cg.split("[dependencies]", 1)[1].split("\n[", 1)[0]
                for crate in re.findall(r"^\s*([a-zA-Z0-9_\-]+)\s*=", sec_dep, re.MULTILINE)[:12]:
                    deps.append(f"cargo:{crate}")
        except Exception:
            pass

    # 8. Dart / Flutter pubspec.yaml
    pubspec = ruta_dir / "pubspec.yaml"
    if pubspec.is_file():
        try:
            raw_pub = pubspec.read_text(encoding="utf-8", errors="replace")
            for p_k in re.findall(r"^\s{2}([a-zA-Z0-9_]+)\s*:\s*\^?[0-9]", raw_pub, re.MULTILINE)[:12]:
                deps.append(f"pub:{p_k}")
        except Exception:
            pass

    # 9. Ruby Gemfile
    gemfile = ruta_dir / "Gemfile"
    if gemfile.is_file():
        try:
            raw_gem = gemfile.read_text(encoding="utf-8", errors="replace")
            for gm in re.findall(r'^\s*gem\s+[\'"]([^\'"]+)[\'"]', raw_gem, re.MULTILINE)[:12]:
                deps.append(f"gem:{gm}")
        except Exception:
            pass

    # 10. Gradle build.gradle / build.gradle.kts
    for gr_name in ("build.gradle", "build.gradle.kts"):
        gr_file = ruta_dir / gr_name
        if gr_file.is_file():
            try:
                raw_gr = gr_file.read_text(encoding="utf-8", errors="replace")
                for g_dep in re.findall(r'(?:implementation|api|compileOnly|testImplementation)\s*\(?\s*[\'"]([^\'"]+)[\'"]', raw_gr)[:12]:
                    deps.append(f"gradle:{g_dep}")
            except Exception:
                pass

    return deps[:20]


def _extraer_imports_poliglota(ruta_archivo: Path, ext: str, nombres_archivos: Set[str]) -> Set[str]:
    """Pilar 1: Construye el grafo de acoplamiento extrayendo include/require (PHP), import (TS/JS/Java) y referencias locales."""
    relaciones: Set[str] = set()
    try:
        texto = ruta_archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return relaciones

    if ext in (".php", ".phtml"):
        # Capturar include, include_once, require, require_once y referencias en href/action a .php
        for m in re.findall(r'\b(?:include|include_once|require|require_once)\s*\(?\s*[\'"]([^\'"]+\.php)[\'"]', texto, re.IGNORECASE):
            stem = Path(m).stem
            if stem in nombres_archivos:
                relaciones.add(stem)
    elif ext in (".ts", ".tsx", ".js", ".jsx"):
        for m in re.findall(r'(?:from|require\s*\()\s*[\'"](?:\./|\.\./)([^\'"]+)[\'"]', texto):
            stem = Path(m).stem
            if stem in nombres_archivos:
                relaciones.add(stem)
    elif ext in (".java", ".kt", ".kts", ".scala"):
        for m in re.findall(r'^\s*import\s+([a-zA-Z0-9_.]+)\s*;?', texto, re.MULTILINE):
            clase = m.split(".")[-1]
            if clase in nombres_archivos and clase != ruta_archivo.stem:
                relaciones.add(clase)
    elif ext == ".go":
        for m in re.findall(r'"([^"]+)"', texto):
            seg = m.split("/")[-1]
            if seg in nombres_archivos and seg != ruta_archivo.stem:
                relaciones.add(seg)
    elif ext == ".rs":
        for m in re.findall(r'\b(?:use\s+(?:crate|super)::|mod\s+)([a-zA-Z0-9_]+)', texto):
            if m in nombres_archivos and m != ruta_archivo.stem:
                relaciones.add(m)
    elif ext in (".cpp", ".c"):
        for m in re.findall(r'#include\s+"([^"]+)"', texto):
            stem = Path(m).stem
            if stem in nombres_archivos and stem != ruta_archivo.stem:
                relaciones.add(stem)
    return relaciones


def _inferir_ecosistema_universal(ruta_dir: Path, stack_info: Optional[List[str]] = None, stack_hint: str = "auto") -> Dict[str, str]:
    """Infiere el ecosistema únicamente a partir de manifiestos reales en disco y el catálogo JSON externo."""
    from core.hechos_proyecto import _cargar_reglas_manifiestos

    catalogo = _cargar_reglas_manifiestos()
    eco_cfg = catalogo.get("ecosistemas_auditoria", {})
    manifiestos_ext = {
        str(m.get("archivo", "")).lower(): m
        for m in catalogo.get("otros_manifiestos", [])
        if isinstance(m, dict)
    }

    subcarpetas = []
    if ruta_dir and ruta_dir.exists() and ruta_dir.is_dir():
        try:
            subcarpetas = sorted(
                d.name for d in ruta_dir.iterdir()
                if d.is_dir() and not d.name.startswith(".") and d.name not in _DIRECTORIOS_IGNORADOS
            )[:8]
        except OSError:
            pass
    arbol_dinamico = f"{ruta_dir.name if ruta_dir else 'proyecto'}/\n"
    if subcarpetas:
        for sc in subcarpetas:
            arbol_dinamico += f"├── {sc}/\n"
        arbol_dinamico += "└── (fin de estructura detectada)"
    else:
        arbol_dinamico += "└── (estructura no definida en artefactos)"

    clave_eco = ""
    if ruta_dir and ruta_dir.exists() and ruta_dir.is_dir():
        if (ruta_dir / "go.mod").exists():
            clave_eco = "go"
        elif (ruta_dir / "Cargo.toml").exists():
            clave_eco = "rust"
        elif (ruta_dir / "pubspec.yaml").exists():
            clave_eco = "dart"
        elif (ruta_dir / "angular.json").exists() or (ruta_dir / "ionic.config.json").exists():
            clave_eco = "angular"
        elif (ruta_dir / "Gemfile").exists():
            clave_eco = "ruby"
        elif (ruta_dir / "build.gradle.kts").exists():
            clave_eco = "kotlin"
        elif (
            (ruta_dir / "pyproject.toml").exists()
            or (ruta_dir / "requirements.txt").exists()
            or (ruta_dir / "pytest.ini").exists()
            or any(ruta_dir.glob("*.py"))
        ):
            clave_eco = "python"

    sh_clean = (stack_hint or "").strip()
    if clave_eco and clave_eco in eco_cfg:
        cfg = eco_cfg[clave_eco]
        nom = str(cfg.get("nombre_stack", clave_eco))
        return {
            "nombre_stack": nom,
            "comando_test": str(cfg.get("comando_test", "no definido")),
            "artefactos_gitignore": str(cfg.get("artefactos_gitignore", "")),
            "estructura": arbol_dinamico,
            "regla_errores": "3. **Falla Elegante:** Registrar errores con contexto explícito y evitar capturas vacías.\n",
        }

    lenguaje_real = "No definido"
    if stack_info:
        for item in stack_info:
            if "(" in item:
                lenguaje_real = item.split("(")[0].strip()
                break
        if lenguaje_real == "No definido" and stack_info:
            lenguaje_real = str(stack_info[0])
    elif sh_clean and sh_clean.lower() not in ("auto", ""):
        lenguaje_real = sh_clean
    elif manifiestos_ext and ruta_dir and ruta_dir.exists():
        for arch, m in manifiestos_ext.items():
            if (ruta_dir / arch).exists():
                lenguaje_real = str(m.get("etiqueta", lenguaje_real))
                break

    return {
        "nombre_stack": lenguaje_real,
        "comando_test": "no definido",
        "artefactos_gitignore": "build/, dist/, temporales y dependencias",
        "estructura": arbol_dinamico,
        "regla_errores": "3. **Falla Elegante:** Registrar errores con contexto explícito y evitar capturas vacías.\n",
    }

_RE_CATCH_VACIO = re.compile(r"catch\s*(?:\([^)]*\))?\s*\{\s*\}")
_RE_CATCH_DEFAULT = re.compile(r"catch\s*(?:\([^)]*\))?\s*\{[^{}]*?return\s+(?:new\b|null\b|default\b|false\b|\[\])", re.DOTALL)
_RE_REPO_INYECTADO = re.compile(r"\bI\w*Repository\b")
_RE_ROLE_EN_PERFIL = re.compile(r"\.(?:Role|IsActive)\s*=")
_RE_SECRETO_JSON = re.compile(
    r'"(?P<k>[A-Za-z0-9_:.\-]*(?:Secret|SecretKey|Password|Pwd|ApiKey|ClientSecret|Token))"\s*:\s*"(?P<v>[^"]{4,})"',
    re.IGNORECASE,
)
_RE_CONNSTR_PASS = re.compile(r'"[^"]*(?:Password|Pwd)\s*=\s*[^;"\s]{3,}', re.IGNORECASE)
_RE_PLACEHOLDER = re.compile(r"^(?:\s*|<.*>|\$\{.*\}|\{\{.*\}\}|.*(?:your|change|placeholder|example|xxxx|secret-here).*)$", re.IGNORECASE)
def _analizar_codigo_php(ruta_archivo: Path, rel_path: str) -> Dict[str, Any]:
    """Analiza archivos PHP buscando riesgos de SQL injection, credenciales hardcodeadas y patrones arquitectónicos."""
    res: Dict[str, Any] = {
        "acoplamiento_bd": [],
        "seguridad": [],
        "catch_vacios": 0,
        "modelos_procedurales": [],
    }
    try:
        texto = ruta_archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return res

    rel_l = rel_path.lower()

    # 1. Inyección SQL: concatenación de variables en consultas SQL directas sin sentencias preparadas
    re_sqli = re.compile(
        r'(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM)\b[^\n;]*?(\.\s*\$_(?:GET|POST|REQUEST)\[|\.\s*\$[a-zA-Z0-9_]+)',
        re.IGNORECASE
    )
    if re_sqli.search(texto):
        res["seguridad"].append(f"{rel_path} (Riesgo SQLi: concatenación directa de parámetros en consulta SQL sin PDO::prepare)")

    # 2. Credenciales hardcodeadas
    re_mysqli = re.compile(r'\b(?:mysqli_connect|mysql_connect)\s*\(', re.IGNORECASE)
    re_pdo = re.compile(r'new\s+PDO\s*\(', re.IGNORECASE)
    re_pass_var = re.compile(r'\$(?:password|pass|db_pass|db_password)\s*=', re.IGNORECASE)

    if re_mysqli.search(texto):
        res["seguridad"].append(f"{rel_path} (Credenciales de base de datos en mysqli_connect; mover a .env)")
    elif re_pdo.search(texto):
        res["seguridad"].append(f"{rel_path} (Cadena de conexión PDO con contraseña en texto plano; mover a .env)")
    elif ("database" in rel_l or "config" in rel_l) and re_pass_var.search(texto):
        res["seguridad"].append(f"{rel_path} (Contraseña de base de datos hardcodeada en archivo de configuración; mover a .env)")

    # 3. Modelos procedurales sueltos en models/
    if (rel_l.startswith("models/") or "/models/" in rel_l) and not rel_l.endswith("database.php"):
        if not re.search(r'\bclass\s+[A-Za-z0-9_]+', texto):
            res["modelos_procedurales"].append(f"{rel_path} (Script procedural suelto; unificar en clase Modelo orientada a objetos)")

    # 4. Catch vacíos
    res["catch_vacios"] = len(re.findall(r'catch\s*\([^{)]*\)\s*\{\s*\}', texto))

    return res

def _analizar_codigo_java(ruta_archivo: Path, rel_path: str) -> Dict[str, Any]:
    """Analiza archivos Java buscando inyección SQL por concatenación, credenciales fijas y acoplamiento de capas."""
    res: Dict[str, Any] = {
        "acoplamiento_bd": [],
        "seguridad": [],
        "catch_vacios": 0,
    }
    try:
        texto = ruta_archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return res

    rel_l = rel_path.lower()
    # 1. SQL Injection en Statement.executeQuery / executeUpdate o createQuery con concatenación '+'
    re_sqli_java = re.compile(
        r'(?:executeQuery|executeUpdate|execute|createQuery|createNativeQuery)\s*\(\s*"[^"]*(?:SELECT|INSERT|UPDATE|DELETE)\b[^"]*"\s*\+',
        re.IGNORECASE,
    )
    if re_sqli_java.search(texto):
        res["seguridad"].append(f"{rel_path} (Riesgo SQLi: concatenación de cadenas en consulta SQL Java; usar PreparedStatement con parámetros '?')")

    # 2. Credenciales hardcodeadas en DriverManager.getConnection
    if re.search(r'DriverManager\.getConnection\s*\(\s*"jdbc:[^"]+"\s*,\s*"[^"]+"\s*,\s*"[^"]+"', texto):
        res["seguridad"].append(f"{rel_path} (Credenciales JDBC en texto plano en DriverManager.getConnection; externalizar a variables de entorno / properties)")

    # 3. Acoplamiento Controlador -> JDBC / Repository directo sin capa Service
    if ("controller" in rel_l or "@RestController" in texto or "@Controller" in texto):
        if re.search(r'\b(?:DriverManager|Connection|PreparedStatement)\b', texto):
            res["acoplamiento_bd"].append(f"{rel_path} (Controlador ejecuta llamadas JDBC directas sin capa Service/Repository)")
        elif re.search(r'\b\w*Repository\b', texto) and not re.search(r'\b\w*Service\b', texto):
            res["acoplamiento_bd"].append(f"{rel_path} (Controlador inyecta Repository directamente saltándose la capa Service)")

    # 4. Catch vacíos
    res["catch_vacios"] = len(re.findall(r'catch\s*\([^)]+\)\s*\{\s*(?://[^\n]*\s*)*\}', texto))
    return res


def _analizar_codigo_kotlin(ruta_archivo: Path, rel_path: str) -> Dict[str, Any]:
    """Analiza archivos Kotlin (.kt, .kts) detectando SQLi en strings interpolados,
    uso peligroso de '!!', fugas de corrutinas (GlobalScope), bloqueos con Thread.sleep y acoplamiento."""
    res: Dict[str, Any] = {
        "acoplamiento_bd": [],
        "seguridad": [],
        "alertas_antipatron": [],
        "catch_vacios": 0,
    }
    try:
        texto = ruta_archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return res

    rel_l = rel_path.lower()

    # 1. SQL Injection en strings interpolados o concatenados en consultas
    re_sqli_kt = re.compile(
        r'(?:(?:rawQuery|execSQL|createQuery|createNativeQuery|database\.exec|transaction)\s*\(\s*)?"[^"]*\b(?:SELECT|INSERT|UPDATE|DELETE)\b[^"]*(?:\$[a-zA-Z0-9_]|\$\{|\+)',
        re.IGNORECASE,
    )
    if re_sqli_kt.search(texto):
        res["seguridad"].append(f"{rel_path} (Riesgo SQLi: interpolación o concatenación directa en consulta SQL; usar parámetros enlazados en Room/Exposed)")

    # 2. Credenciales hardcodeadas
    if re.search(r'(?:password|secret|apiKey|api_key|token)\s*=\s*["\'][a-zA-Z0-9_\-]{8,}["\']', texto, re.IGNORECASE):
        if not any(k in rel_l for k in ("test", "example", "mock")):
            res["seguridad"].append(f"{rel_path} (Credencial o clave en texto plano; externalizar a BuildConfig/variables de entorno)")

    # 3. Antipatrón de Null-Safety: uso excesivo o forzado de '!!'
    force_unwraps = len(re.findall(r'[a-zA-Z0-9_)>\]]\s*!!', texto))
    if force_unwraps >= 3:
        res["alertas_antipatron"].append(f"{rel_path} (Peligro Null-Safety: {force_unwraps} usos de '!!' detectados; reemplazar por '?.' o operador Elvis '?:' para evitar KotlinNullPointerException)")

    # 4. Fugas de Corrutinas: GlobalScope.launch / GlobalScope.async
    if re.search(r'\bGlobalScope\.(?:launch|async)\b', texto):
        res["alertas_antipatron"].append(f"{rel_path} (Fuga de Corrutinas: uso de GlobalScope desaconsejado; usar CoroutineScope estructurado, viewModelScope o lifecycleScope)")

    # 5. Bloqueo de hilos en Corrutinas: Thread.sleep en funciones suspend o corrutinas
    if re.search(r'\bsuspend\s+fun\b', texto) and re.search(r'\bThread\.sleep\s*\(', texto):
        res["alertas_antipatron"].append(f"{rel_path} (Bloqueo de Hilo: Thread.sleep() en función suspend; usar delay() o withContext(Dispatchers.IO))")

    # 6. Acoplamiento Controlador/ViewModel -> DB o Room sin Service/Repository
    if ("viewmodel" in rel_l or "controller" in rel_l or "@RestController" in texto or "routing" in rel_l):
        if re.search(r'\b(?:AppDatabase|RoomDatabase|DriverManager)\b', texto):
            res["acoplamiento_bd"].append(f"{rel_path} (ViewModel/Controlador accede a base de datos Room/JDBC directo sin Repository o UseCase)")

    # 7. Catch vacíos
    res["catch_vacios"] = len(re.findall(r'catch\s*\([^{)]+\)\s*\{\s*(?://[^\n]*\s*)*\}', texto))
    res["calidad"] = list(res["alertas_antipatron"])
    return res


def _analizar_codigo_flutter_dart(ruta_archivo: Path, rel_path: str) -> Dict[str, Any]:
    """Analiza archivos Flutter/Dart (.dart): fugas de memoria en controladores sin dispose(),
    setState() inseguro tras gaps asíncronos sin if (!mounted), trabajo pesado en build(), y catch vacíos."""
    res: Dict[str, Any] = {
        "acoplamiento_bd": [],
        "seguridad": [],
        "alertas_antipatron": [],
        "calidad": [],
        "catch_vacios": 0,
    }
    try:
        texto = ruta_archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return res

    rel_l = rel_path.lower()

    # 1. Fuga de controladores: instanciación de controladores sin dispose()
    controladores_creados = re.findall(
        r'\b(?:final|late|var|\w+)\s+(\w+)\s*=\s*(?:TextEditingController|AnimationController|ScrollController|TabController|StreamController)\b',
        texto,
    )
    if controladores_creados and "dispose(" not in texto:
        res["alertas_antipatron"].append(
            f"{rel_path} (Fuga de Memoria Flutter: se instancian controladores ({', '.join(controladores_creados[:3])}) pero la clase no implementa dispose() para liberarlos)"
        )

    # 2. Invocación de setState() tras llamada asíncrona sin verificar mounted
    if re.search(r'\basync\b[\s\S]*?\bawait\b[\s\S]*?\bsetState\s*\(', texto):
        if not re.search(r'\bif\s*\(\s*!?\s*mounted\b', texto):
            res["alertas_antipatron"].append(
                f"{rel_path} (Riesgo StateError Flutter: se invoca setState() tras un gap asíncrono (await) sin verificar 'if (!mounted) return;' o 'if (mounted)')"
            )

    # 3. Antipatrón de rendimiento: Instanciar controladores o peticiones HTTP dentro de Widget build()
    bloque_build = re.search(r'Widget\s+build\s*\(\s*BuildContext\s+\w+\s*\)\s*\{([\s\S]*?)\n\s*\}', texto)
    if bloque_build:
        cuerpo_b = bloque_build.group(1)
        if re.search(r'\b(?:TextEditingController|AnimationController|ScrollController)\s*\(', cuerpo_b):
            res["alertas_antipatron"].append(
                f"{rel_path} (Rendimiento Crítico: se instancia un controlador dentro del método build(); se recreará en cada repintado. Mover a initState())"
            )
        if re.search(r'\b(?:http\.get|http\.post|dio\.get|dio\.post)\b', cuerpo_b):
            res["acoplamiento_bd"].append(
                f"{rel_path} (Acoplamiento en Widget: llamada HTTP directa dentro del método build(); mover a repositorio o Provider/BLoC)"
            )

    # 4. URLs HTTP en texto plano y credenciales
    if re.search(r'["\']http://[a-zA-Z0-9_.\-]+', texto) and "localhost" not in texto and "127.0.0.1" not in texto and "10.0.2.2" not in texto:
        res["seguridad"].append(f"{rel_path} (Tráfico HTTP no seguro en texto plano; usar HTTPS con pinning o certificados)")
    if re.search(r'(?:apiKey|api_key|secretKey|password|token)\s*=\s*["\'][a-zA-Z0-9_\-]{8,}["\']', texto, re.IGNORECASE):
        if not any(k in rel_l for k in ("test", "example", "mock")):
            res["seguridad"].append(f"{rel_path} (Credencial o API Key en código Dart; externalizar a variables de entorno con flutter_dotenv o --dart-define)")

    # 5. Catch vacíos en Dart
    res["catch_vacios"] = len(re.findall(r'catch\s*\([^{)]+\)\s*\{\s*(?://[^\n]*\s*)*\}', texto))
    res["calidad"] = list(res["alertas_antipatron"])
    return res


def _analizar_codigo_angular_ionic(ruta_archivo: Path, rel_path: str) -> Dict[str, Any]:
    """Analiza archivos Angular/Ionic (.ts): fugas de memoria en RxJS (.subscribe sin desuscribir),
    manipulación directa del DOM, llamadas directas a HttpClient desde componentes, y almacenamiento inseguro de tokens."""
    res: Dict[str, Any] = {
        "acoplamiento_bd": [],
        "seguridad": [],
        "alertas_antipatron": [],
        "calidad": [],
        "catch_vacios": 0,
    }
    try:
        texto = ruta_archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return res

    rel_l = rel_path.lower()
    es_componente = "@Component" in texto or ".component.ts" in rel_l or ".page.ts" in rel_l

    # 1. Fuga de memoria en suscripciones RxJS en componentes
    if es_componente and ".subscribe(" in texto:
        tiene_desuscripcion = any(k in texto for k in (
            "takeUntilDestroyed", "takeUntil", "unsubscribe()", "first()", "take(1)", "toSignal"
        ))
        if not tiene_desuscripcion:
            res["alertas_antipatron"].append(
                f"{rel_path} (Fuga de Memoria RxJS: .subscribe() invocado en componente sin desuscripción (usar takeUntilDestroyed(), takeUntil() o pipe async))"
            )

    # 2. Manipulación directa del DOM (vulnerabilidad XSS / acoplamiento a navegador)
    if re.search(r'\bdocument\.(?:getElementById|querySelector|getElementsByClassName)\b', texto):
        res["alertas_antipatron"].append(
            f"{rel_path} (Manipulación Directa del DOM: uso de 'document.*' desaconsejado en Angular/Ionic; usar Template Reference Variables o Renderer2)"
        )
    if "ElementRef" in texto and ".nativeElement." in texto and "Renderer2" not in texto:
        res["alertas_antipatron"].append(
            f"{rel_path} (Acceso inseguro a ElementRef.nativeElement; envolver mutaciones con Renderer2 para compatibilidad SSR y seguridad)"
        )

    # 3. Componente consumiendo HttpClient directamente (salto de la capa Service)
    if es_componente and re.search(r'\bthis\.(?:http|httpClient)\.(?:get|post|put|delete|patch)\b', texto):
        res["acoplamiento_bd"].append(
            f"{rel_path} (Acoplamiento Componente-HTTP: el componente invoca HttpClient directamente; delegar en un servicio @Injectable de dominio)"
        )

    # 4. Almacenamiento directo de tokens en localStorage / sessionStorage
    if re.search(r'(?:localStorage|sessionStorage)\.setItem\s*\(\s*["\'](?:token|auth_token|jwt|access_token)["\']', texto, re.I):
        res["seguridad"].append(
            f"{rel_path} (Token JWT almacenado en Web Storage sin cifrado; riesgo de robo por XSS. Usar HttpOnly cookies o Ionic/Capacitor Secure Storage)"
        )

    # 5. Catch silencioso en RxJS catchError
    if re.search(r'catchError\s*\(\s*\(\s*err[^\)]*\)\s*=>\s*(?:of\(null\)|of\(undefined\)|EMPTY)\s*\)', texto):
        res["alertas_antipatron"].append(
            f"{rel_path} (Error Silencioso en RxJS: catchError traga la excepción retornando null/EMPTY sin registrar contexto ni notificar a la UI)"
        )

    res["catch_vacios"] = len(re.findall(r'catch\s*\([^{)]+\)\s*\{\s*(?://[^\n]*\s*)*\}', texto))
    res["calidad"] = list(res["alertas_antipatron"])
    return res

def _analizar_codigo_csharp(ruta_archivo: Path, rel_path: str) -> Dict[str, Any]:
    """Analiza C#/Blazor: catch silenciosos, acoplamiento en controladores, bypass TLS, cuellos de botella de concurrencia,
    condiciones de carrera en caché (Cache Stampede) y sobre-inyección de dependencias en constructores."""
    res: Dict[str, Any] = {"acoplamiento_db": [], "seguridad": [], "catch_total": 0, "catch_vacios": 0, "catch_default": 0}
    try:
        texto = ruta_archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return res
    res["catch_total"] = len(re.findall(r"\bcatch\b", texto))
    res["catch_vacios"] = len(_RE_CATCH_VACIO.findall(texto))
    res["catch_default"] = len(_RE_CATCH_DEFAULT.findall(texto))
    if rel_path.endswith(".cs"):
        lineas = texto.splitlines()
        if "controller" in rel_path.lower() and _RE_REPO_INYECTADO.search(texto):
            res["acoplamiento_db"].append(f"{rel_path} (Controlador inyecta un repositorio directamente, saltándose la capa Application)")
        if "UpdateProfile" in texto and _RE_ROLE_EN_PERFIL.search(texto):
            res["seguridad"].append(f"{rel_path} (Posible escalada de privilegios: asigna Role/IsActive dentro de la actualización de perfil)")

        # 1. Bypass de validación TLS / SSL en producción (ServerCertificateCustomValidationCallback => true)
        for num_l, linea in enumerate(lineas, 1):
            if "ServerCertificateCustomValidationCallback" in linea or "DangerousAcceptAnyServerCertificateValidator" in linea:
                ventana = "\n".join(lineas[max(0, num_l - 4): min(len(lineas), num_l + 4)])
                if re.search(r"=>\s*true\b", ventana) or "DangerousAcceptAnyServerCertificateValidator" in ventana:
                    if "IsDevelopment" not in ventana and "EnvironmentType" not in ventana:
                        res["seguridad"].append(
                            f"{rel_path}:{num_l} (Riesgo TLS en producción: ServerCertificateCustomValidationCallback acepta cualquier certificado SSL con '=> true' de forma global sin validar ambiente de pruebas vs producción)"
                        )
                        break

        # 2. Cuello de botella global de concurrencia con SemaphoreSlim(1, 1) estático
        for num_l, linea in enumerate(lineas, 1):
            if "SemaphoreSlim" in linea and re.search(r"\bstatic\b.*SemaphoreSlim\s*\(\s*1\s*,\s*1\s*\)", linea):
                res["acoplamiento_db"].append(
                    f"{rel_path}:{num_l} (Cuello de botella global en concurrencia: SemaphoreSlim(1, 1) estático serializa operaciones. ADVERTENCIA DE INTEGRIDAD: si protege secuencias críticas o contadores compartidos, no eliminarlo sin bloqueo pesimista en BD (`SELECT ... FOR UPDATE` + restricción `UNIQUE`), liberando el bloqueo antes de llamadas externas lentas. En entornos multi-instancia los semáforos en memoria no garantizan exclusión mutua)"
                )
                break

        # 3. Condición de carrera (Cache Stampede) en servicios de caché asíncronos (GetOrSetAsync sin lock asíncrono)
        for num_l, linea in enumerate(lineas, 1):
            if re.search(r"\bTask<.*>\s+GetOrSetAsync\b", linea):
                tiene_lock_async = any(k in texto for k in ("SemaphoreSlim", "WaitAsync", "Lazy<Task", "ConcurrentDictionary"))
                if not tiene_lock_async:
                    res["acoplamiento_db"].append(
                        f"{rel_path}:{num_l} (Condición de carrera / Cache Stampede: GetOrSetAsync no utiliza lock asíncrono por clave, permitiendo que múltiples circuitos disparen consultas simultáneas a la BD cuando expira el caché)"
                    )
                break

        # 5. Certificados digitales (.p12, .pfx) sin gestión segura de clave privada
        for num_l, linea in enumerate(lineas, 1):
            if any(ext in linea.lower() for ext in (".p12", ".pfx", "x509certificate2")) and any(k in linea.lower() for k in ("password", "clave", "certpath")):
                if not any(k in linea for k in ("IConfiguration", "GetSection", "UserSecrets", "KeyVault", "GetEnvironmentVariable")):
                    if re.search(r'"[^"]+"', linea):
                        res["seguridad"].append(
                            f"{rel_path}:{num_l} (Riesgo en Firma Electrónica: Clave o ruta de certificado .p12/.pfx en texto plano sin delegar en User Secrets, Azure Key Vault o almacenamiento cifrado AES-GCM)"
                        )
                        break

        # 4. Sobre-inyección de dependencias en constructor (God Service >=7 dependencias)
        for m_cls in re.finditer(r"\bpublic\s+(?:sealed\s+|partial\s+)?class\s+(?P<cls>\w+)", texto):
            nombre_cls = m_cls.group("cls")
            m_ctor = re.search(rf"\bpublic\s+{re.escape(nombre_cls)}\s*\((?P<params>[^)]*)\)", texto)
            if m_ctor:
                params_raw = [p.strip() for p in m_ctor.group("params").split(",") if p.strip()]
                if len(params_raw) >= 7:
                    linea_ctor = texto[:m_ctor.start()].count("\n") + 1
                    res["acoplamiento_db"].append(
                        f"{rel_path}:{linea_ctor} (God Service / Sobre-inyección en '{nombre_cls}': {len(params_raw)} dependencias en el constructor; dividir responsabilidades aplicando SRP)"
                    )
    return res
def _auditar_seguridad_e_higiene_repo(ruta_dir: Path) -> Dict[str, List[str]]:
    """Escanea secretos en config, credenciales en .git/config y artefactos trackeados en Git. Nunca imprime valores."""
    seguridad: List[str] = []
    higiene: List[str] = []
    for root, dirs, files in os.walk(ruta_dir):
        dirs[:] = [d for d in dirs if d not in _DIRECTORIOS_IGNORADOS and not d.startswith(".")]
        for f in files:
            fl = f.lower()
            if not (fl.startswith("appsettings") and fl.endswith(".json")):
                continue
            ruta = Path(root) / f
            rel = str(ruta.relative_to(ruta_dir)).replace("\\", "/")
            try:
                lineas = ruta.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for n, linea in enumerate(lineas, 1):
                m = _RE_SECRETO_JSON.search(linea)
                if m and not _RE_PLACEHOLDER.match(m.group("v")):
                    seguridad.append(f"{rel}:{n} (Secreto en texto plano en '{m.group('k')}'; moverlo a variables de entorno/User Secrets y rotarlo)")
                elif _RE_CONNSTR_PASS.search(linea):
                    seguridad.append(f"{rel}:{n} (Cadena de conexión con contraseña en texto plano)")
    git_config = ruta_dir / ".git" / "config"
    if git_config.is_file():
        try:
            if re.search(r"https?://[^/\s@]+@", git_config.read_text(encoding="utf-8", errors="replace")):
                seguridad.append(".git/config (URL de remoto con credencial/token embebido; revocar el token y usar credential helper)")
        except OSError:
            pass
    if (ruta_dir / ".git").exists():
        kw = {"cwd": str(ruta_dir), "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 20}
        try:
            tracked = subprocess.run(["git", "ls-files"], **kw).stdout.splitlines()
            artefactos = [t for t in tracked if re.search(r"(^|/)(obj|bin|node_modules)/", t)]
            if artefactos:
                higiene.append(f"{len(artefactos)} de {len(tracked)} archivos rastreados por Git son artefactos de compilación/dependencias (obj/, bin/, node_modules/); usar `git rm -r --cached` (.gitignore no destrackea)")
            sucio = [
                l for l in subprocess.run(["git", "status", "--porcelain"], **kw).stdout.splitlines()
                if l.strip() and not any(doc_gen in l for doc_gen in ("PLAN_REFACTORIZACION", "Blueprint_"))
            ]
            if sucio:
                higiene.append(f"Working tree con {len(sucio)} cambios sin commitear (no está limpio)")
        except (OSError, subprocess.SubprocessError):
            pass
    return {"seguridad": seguridad, "higiene_git": higiene}
def _analizar_codigo_ts_js(ruta_archivo: Path, rel_path: str) -> Dict[str, Any]:
    """Analiza archivos TypeScript/JavaScript buscando acoplamiento y riesgos de diseño."""
    res: Dict[str, Any] = {"acoplamiento_db": [], "seguridad_cliente": [], "catch_vacios": 0}
    try:
        texto = ruta_archivo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return res
    nombre_l = rel_path.lower()
    es_controlador = "controller" in nombre_l or "route" in nombre_l
    if es_controlador and re.search(r"\bprisma\.[a-zA-Z0-9_]+\.(?:find|create|update|delete|upsert)", texto):
        res["acoplamiento_db"].append(f"{rel_path} (Controlador acoplado directo a Prisma sin Service Layer)")
    if re.search(r"req\.body\.(?:total|precio|price|descuento|monto_final)\b", texto):
        res["seguridad_cliente"].append(f"{rel_path} (Confía en cálculo financiero enviado por el cliente en req.body)")
    if re.search(r"['\"]x-user-role['\"]", texto, re.IGNORECASE):
        res["seguridad_cliente"].append(f"{rel_path} (Uso de cabecera manipulable X-User-Role sin verificación de firma)")
    res["catch_vacios"] = len(re.findall(r"catch\s*(?:\([^)]*\))?\s*\{\s*\}", texto))
    return res
def _analizar_ast_python(ruta_archivo: Path, rel_path: str, modulos_locales: Set[str]) -> Dict[str, Any]:
    """Analiza un archivo Python con `ast` para extraer métricas estructurales."""
    res: Dict[str, Any] = {
        "clases_grandes": [], "funciones_largas": [], "funciones_muchos_args": [],
        "except_silenciosos": 0, "imports_internos": set(), "error_sintaxis": None,
    }
    try:
        arbol = ast.parse(ruta_archivo.read_text(encoding="utf-8", errors="replace"), filename=rel_path)
    except SyntaxError as e:
        res["error_sintaxis"] = f"{rel_path} (Línea {e.lineno}: {e.msg})"
        return res
    except OSError:
        return res
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ClassDef):
            metodos = [n for n in nodo.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            lineas_c = (getattr(nodo, "end_lineno", nodo.lineno) or nodo.lineno) - nodo.lineno + 1
            if len(metodos) > 12 or lineas_c > 250:
                res["clases_grandes"].append(f"{rel_path}::{nodo.name} ({len(metodos)} métodos, {lineas_c} líneas)")
        elif isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lineas_fn = (getattr(nodo, "end_lineno", nodo.lineno) or nodo.lineno) - nodo.lineno + 1
            if lineas_fn > 65:
                res["funciones_largas"].append(f"{rel_path}::{nodo.name}() ({lineas_fn} líneas)")
            n_args = len(nodo.args.args) + len(nodo.args.kwonlyargs)
            if nodo.args.args and nodo.args.args[0].arg in ("self", "cls"):
                n_args -= 1
            if n_args > 6:
                res["funciones_muchos_args"].append(f"{rel_path}::{nodo.name}() ({n_args} parámetros)")
        elif isinstance(nodo, ast.ExceptHandler):
            if nodo.type is None or (len(nodo.body) == 1 and isinstance(nodo.body[0], ast.Pass)):
                res["except_silenciosos"] += 1
        elif isinstance(nodo, ast.Import):
            for alias in nodo.names:
                if alias.name.split(".")[0] in modulos_locales:
                    res["imports_internos"].add(alias.name)
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            if nodo.module.split(".")[0] in modulos_locales:
                res["imports_internos"].add(nodo.module)
    return res
def _detectar_ciclos_imports(grafo: Dict[str, Set[str]]) -> List[str]:
    """Detecta dependencias circulares directas (A <-> B) en el grafo de módulos."""
    ciclos, vistos = [], set()
    for mod_a, destinos in grafo.items():
        for mod_b in destinos:
            if mod_a != mod_b and mod_b in grafo and mod_a in grafo[mod_b]:
                par = tuple(sorted((mod_a, mod_b)))
                if par not in vistos:
                    vistos.add(par)
                    ciclos.append(f"{par[0]} <-> {par[1]}")
    return ciclos
def _recolectar_archivos_proyecto(ruta_dir: Path) -> Tuple[List[Tuple[Path, str, int, str]], Dict[str, int], Set[str]]:
    """Recorre el directorio del proyecto recolectando archivos de código y módulos de primer nivel."""
    modulos_locales: Set[str] = set()
    for item in ruta_dir.iterdir():
        if item.name not in _DIRECTORIOS_IGNORADOS and not item.name.startswith("."):
            if item.is_dir():
                modulos_locales.add(item.name)
            elif item.is_file() and item.suffix == ".py":
                modulos_locales.add(item.stem)
    archivos_codigo: List[Tuple[Path, str, int, str]] = []
    conteo_lenguajes: Dict[str, int] = {}
    for root, dirs, files in os.walk(ruta_dir):
        dirs[:] = [
            d for d in dirs
            if d not in _DIRECTORIOS_IGNORADOS
            and not d.startswith(".")
            and not d.endswith("-client")
            and d.lower() not in ("generated", "coverage")
            and not (Path(root).name.lower() == "wwwroot" and d.lower() == "lib")
        ]
        # Omitir subdirectorios de plugins, vendors y assets de terceros
        partes_rel = [p.lower() for p in Path(root).relative_to(ruta_dir).parts]
        if any(p in _CARPETAS_TERCEROS or p.startswith(("fpdf", "jquery", "easyui", "bootstrap", "fontawesome")) for p in partes_rel):
            continue
        if len(partes_rel) >= 2 and partes_rel[0] in ("assets", "public", "static", "wwwroot") and partes_rel[1] in _CARPETAS_TERCEROS:
            continue
        for file in files:
            fl = file.lower()
            if fl.endswith(_SUFIJOS_GENERADOS) or fl.startswith(_PREFIJOS_ARCHIVOS_TERCEROS):
                continue
            ext = Path(file).suffix.lower()
            if ext in _EXTENSIONES_CODIGO:
                full_path = Path(root) / file
                try:
                    rel_path = str(full_path.relative_to(ruta_dir)).replace("\\", "/")
                    with open(full_path, "r", encoding="utf-8", errors="replace") as f:
                        lineas_arch = f.readlines()
                    num_lineas = len(lineas_arch)
                    # Ignorar archivos autogenerados por herramientas de esquema (XSD, Protobuf, OpenAPI, EF, etc.)
                    if lineas_arch:
                        cabecera_25 = "".join(lineas_arch[:25]).lower()
                        if any(
                            marcador in cabecera_25
                            for marcador in (
                                "<auto-generated",
                                "<autogenerated",
                                "generatedcodeattribute",
                                "[generatedcode(",
                                "xmlschemaclassgenerator",
                                "@generated(",
                            )
                        ) or ("do not edit" in cabecera_25 and ("generated by" in cabecera_25 or "auto-generated" in cabecera_25)):
                            continue
                    # Ignorar librerías de terceros sueltas en .js/.css por cabecera /*! de licencia o líneas minificadas >1500 chars
                    if ext in (".js", ".css") and lineas_arch:
                        primera_util = next((l.strip() for l in lineas_arch[:5] if l.strip()), "")
                        es_bundle_licencia = primera_util.startswith("/*!") and any(
                            k in "".join(lineas_arch[:15]).lower()
                            for k in ("license", "copyright", "mit", "apache", "bsd", "jquery", "bootstrap", "umd", "bundle")
                        )
                        tiene_linea_minificada = any(len(l) > 1500 for l in lineas_arch[:30])
                        if es_bundle_licencia or tiene_linea_minificada:
                            continue
                    leng = _EXTENSIONES_CODIGO[ext]
                    conteo_lenguajes[leng] = conteo_lenguajes.get(leng, 0) + 1
                    archivos_codigo.append((full_path, rel_path, num_lineas, ext))
                except OSError:
                    continue
    return archivos_codigo, conteo_lenguajes, modulos_locales
def _calcular_puntaje_auditoria(m: Dict[str, Any]) -> int:
    """Calcula el puntaje unificado (10..100) a partir de métricas AST y reglas de auditoría."""
    puntaje = 100
    puntaje -= min(36, len(m["criticos"]) * 12) + min(20, len(m["alertas"]) * 4)
    puntaje -= min(20, len(m["ciclos"]) * 10) + min(10, len(m["clases"]) * 5)
    puntaje -= min(10, len(m["funciones"]) * 2) + min(10, (m["excepts"] // 4) * 2)
    puntaje -= min(16, len(m.get("acoplamiento_bd", [])) * 4)
    puntaje -= min(20, len(m.get("vulnerabilidades_ts", [])) * 10)
    puntaje -= min(20, len(m["sintaxis"]) * 10)
    puntaje -= min(30, len(m.get("seguridad", [])) * 10) + min(10, len(m.get("higiene_git", [])) * 5)
    resumen_r = m.get("resumen_reglas") or {}
    puntaje -= min(20, int(resumen_r.get("rls", 0)) * 10)
    if m["excepts"] == 0 and int(resumen_r.get("error_ignorado", 0)) > 0:
        puntaje -= min(10, ((int(resumen_r["error_ignorado"]) + 1) // 2) * 2)
    puntaje -= min(5, int(resumen_r.get("ausencia_tests", 0)) * 5)
    return max(10, puntaje)


def _formatear_reporte_auditoria(
    ruta_dir: Path, stack_info: List[str], total_archivos: int, total_lineas: int,
    umbral_alerta: int, umbral_critico: int, m: Dict[str, Any]
) -> str:
    """Construye el texto estructurado del reporte de auditoría y calcula el puntaje."""
    puntaje = _calcular_puntaje_auditoria(m)
    estado = (
        "EXCELENTE (Arquitectura limpia y modular)" if puntaje >= 85 else
        "BUENO (Mantenible, con oportunidades puntuales de refactor)" if puntaje >= 70 else
        "MODERADO (Existen monolitos o acoplamientos que conviene dividir)" if puntaje >= 50 else
        "CRÍTICO (Alta deuda técnica, requiere refactorización estructural)"
    )
    rep = [
        f"[AUDITORÍA ARQUITECTÓNICA: {ruta_dir.name}]",
        f"- Ruta: {ruta_dir}",
        f"- Stack detectado: {', '.join(stack_info)}",
        f"- Dependencias en manifiesto ({len(m.get('dependencias_manifiesto', []))}): {', '.join(m.get('dependencias_manifiesto', [])[:10]) or 'Ninguna externa declarada (Nativo)'}",
        f"- Hotspots en Grafo de Dependencias: {', '.join(m.get('hotspots_acoplamiento', [])) or 'Bajo acoplamiento entre módulos'}",
        f"- Escala: {total_archivos} archivos de código fuente (sin artefactos generados) | {total_lineas:,} líneas totales",
        f"- Puntaje de Salud Arquitectónica: {puntaje}/100 - {estado}",
        "- Orden de severidad: 1) Secretos/Seguridad  2) Integridad de negocio  3) Higiene Git  4) Tests  5) Mantenibilidad/UI",
    ]
    if m.get("seguridad"):
        rep.append("\n[SEGURIDAD - SEVERIDAD 1] SECRETOS Y RIESGOS DE AUTORIZACIÓN:")
        rep.extend(f"  - {s}" for s in m["seguridad"][:8])
    if m.get("higiene_git"):
        rep.append("\n[HIGIENE GIT - SEVERIDAD 3]:")
        rep.extend(f"  - {h}" for h in m["higiene_git"])
    if m["criticos"]:
        rep.append(f"\n[CRÍTICO] ARCHIVOS MONOLÍTICOS CRÍTICOS (>{umbral_critico} líneas):")
        rep.extend(f"  - {a}" for a in m["criticos"][:5])
    if m["alertas"]:
        rep.append(f"\n[ALERTA] ARCHIVOS EN ALERTA DE TAMAÑO (>{umbral_alerta} líneas):")
        rep.extend(f"  - {a}" for a in m["alertas"][:6])
    if m.get("acoplamiento_bd"):
        rep.append("\n[ACOPLAMIENTO CAPAS] LÓGICA DE NEGOCIO / BD EN CONTROLADORES:")
        rep.extend(f"  - {ab}" for ab in m["acoplamiento_bd"][:6])
    if m.get("vulnerabilidades_ts"):
        rep.append("\n[SEGURIDAD ARQUITECTÓNICA] RIESGOS DE CONFIANZA EN CLIENTE / HEADERS:")
        rep.extend(f"  - {vt}" for vt in m["vulnerabilidades_ts"][:6])
    if m["ciclos"]:
        rep.append("\n[ACOPLAMIENTO] DEPENDENCIAS CIRCULARES DETECTADAS:")
        rep.extend(f"  - {c}" for c in m["ciclos"][:5])
    if m["clases"] or m["funciones"] or m["args"]:
        rep.append("\n[AST] COMPLEJIDAD ESTRUCTURAL:")
        rep.extend(f"  - Clase sobrecargada: {c}" for c in m["clases"][:4])
        rep.extend(f"  - Función extensa: {fn}" for fn in m["funciones"][:5])
        rep.extend(f"  - Exceso de parámetros: {fa}" for fa in m["args"][:4])
    if m["excepts"] > 0:
        rep.append(f"\n[ADVERTENCIA] MANEJO DE ERRORES: Se detectaron {m['excepts']} bloques `except:`/`catch` genéricos o silenciosos.")
    cd = m.get("catch_desglose")
    if cd and cd["total"]:
        rep.append(f"  - Desglose C# (reproducible con regex sobre fuente versionada): {cd['total']} catch en total | {cd['vacios']} vacíos | {cd['default']} que devuelven un valor por defecto sin registrar")
    if m["sintaxis"]:
        rep.append("\n[ERROR] ERRORES DE SINTAXIS:")
        rep.extend(f"  - {err}" for err in m["sintaxis"][:3])
    hallazgos_reglas = m.get("hallazgos_reglas") or []
    if hallazgos_reglas:
        rep.append("\n[AUDITORÍA POR REGLAS DE DATOS (RLS / ERRORES / TESTS)]:")
        for hr in hallazgos_reglas[:10]:
            rep.append(
                f"  - [{hr['id']}][{hr['severidad']}] `{hr['ubicacion']}`: {hr['mensaje']} "
                f"[RECOMENDACIÓN: {hr['recomendacion']}]"
            )
    recs = []
    resumen_r = m.get("resumen_reglas") or {}
    if resumen_r.get("rls"):
        recs.append("Habilitar Row Level Security (`ENABLE ROW LEVEL SECURITY` + `CREATE POLICY`) en tablas con columnas de aislamiento.")
    if resumen_r.get("error_ignorado"):
        recs.append("Manejar y registrar explícitamente errores capturados en lugar de silenciarlos.")
    if resumen_r.get("ausencia_tests"):
        recs.append("Incorporar suite básica de pruebas automatizadas antes de introducir refactors mayores.")
    if m.get("seguridad"):
        recs.append("PRIMERO (Fase 1): sacar secretos del repositorio (variables de entorno/User Secrets), rotarlos y cerrar los riesgos de autorización antes de cualquier otra tarea.")
    if m.get("higiene_git"):
        recs.append("Higiene de Git: `git rm -r --cached` de obj/bin/node_modules y confirmar `git status` limpio.")
    if m["criticos"]:
        recs.append("Dividir los archivos monolíticos aplicando Responsabilidad Única (SRP) en submódulos o subcomponentes cohesivos.")
    if m.get("acoplamiento_bd"):
        recs.append("Extraer una Capa de Servicios (Service Layer) pura para desacoplar los controladores HTTP de las consultas directas a Prisma/BD.")
    if m.get("vulnerabilidades_ts"):
        recs.append("Introducir un API Gateway / BFF que valide JWT centralizadamente y recalcular precios/totales siempre desde la base de datos en el backend.")
    if m["ciclos"]:
        recs.append("Romper las dependencias circulares extrayendo contratos compartidos o invirtiendo dependencias (DIP).")
    if m["funciones"]:
        recs.append("Refactorizar las funciones de más de 65 líneas en funciones auxiliares privadas con nombres descriptivos.")
    if m["excepts"] > 5:
        recs.append("Reemplazar los bloques de captura de errores silenciosos por registro explícito con contexto.")
    if not recs:
        recs.append("La estructura actual cumple con alta cohesión y bajo acoplamiento. Mantener cobertura de tests.")
    rep.append("\n[RECOMENDACIONES DE ARQUITECTURA]:")
    rep.extend(f"  {i}. {r}" for i, r in enumerate(recs, 1))
    return "\n".join(rep)
def _analizar_metricas_completas_proyecto(ruta_dir: Path, umbral_lineas: int = 300) -> Dict[str, Any]:
    """Analiza exhaustivamente el proyecto recolectando archivos, smells, seguridad e higiene."""
    umbral_alerta = max(100, int(umbral_lineas))
    umbral_critico = max(800, umbral_alerta * 2)
    archivos_codigo, conteo_leng, modulos_locales = _recolectar_archivos_proyecto(ruta_dir)
    if not archivos_codigo:
        return {"vacio": True, "archivos_codigo": []}
    m: Dict[str, Any] = {
        "criticos": [], "alertas": [], "clases": [], "funciones": [],
        "args": [], "sintaxis": [], "excepts": 0, "ciclos": [],
        "acoplamiento_bd": [], "vulnerabilidades_ts": [],
        "seguridad": [], "higiene_git": [],
        "dependencias_manifiesto": _extraer_dependencias_manifiestos(ruta_dir),
        "hotspots_acoplamiento": [],
        "catch_desglose": {"total": 0, "vacios": 0, "default": 0},
    }
    grafo_imports: Dict[str, Set[str]] = {}
    nombres_conocidos: Set[str] = {Path(rel).stem for _, rel, _, _ in archivos_codigo}
    for full_path, rel_path, num_lineas, ext in sorted(archivos_codigo, key=lambda x: x[2], reverse=True):
        es_test = (
            rel_path.startswith("tests/")
            or "/tests/" in f"/{rel_path.lower()}"
            or ".tests/" in rel_path.lower()
            or Path(rel_path).name.startswith("test_")
            or ".test." in rel_path
            or ".spec." in rel_path
        )
        if num_lineas >= umbral_critico and not es_test:
            m["criticos"].append(f"{rel_path} ({num_lineas} líneas - Deuda técnica alta)")
        elif num_lineas >= umbral_alerta and not es_test:
            m["alertas"].append(f"{rel_path} ({num_lineas} líneas)")
        if ext == ".py":
            info = _analizar_ast_python(full_path, rel_path, modulos_locales)
            if info["error_sintaxis"]:
                m["sintaxis"].append(info["error_sintaxis"])
            if not es_test:
                m["clases"].extend(info["clases_grandes"])
                m["funciones"].extend(info["funciones_largas"])
                m["args"].extend(info["funciones_muchos_args"])
                m["excepts"] += info["except_silenciosos"]
                mod_n = rel_path[:-3].replace("/", ".")
                grafo_imports[mod_n[:-9] if mod_n.endswith(".__init__") else mod_n] = info["imports_internos"]
        elif ext in (".ts", ".tsx", ".js", ".jsx") and not es_test:
            info_ts = _analizar_codigo_ts_js(full_path, rel_path)
            m["acoplamiento_bd"].extend(info_ts["acoplamiento_db"])
            m["vulnerabilidades_ts"].extend(info_ts["seguridad_cliente"])
            m["excepts"] += info_ts["catch_vacios"]
            if (ruta_dir / "angular.json").exists() or (ruta_dir / "ionic.config.json").exists() or any(k in rel_path.lower() for k in ("component", "service", "guard", "page")):
                info_ng = _analizar_codigo_angular_ionic(full_path, rel_path)
                m["acoplamiento_bd"].extend(info_ng["acoplamiento_bd"])
                m["seguridad"].extend(info_ng["seguridad"])
                m["alertas"].extend(info_ng["alertas_antipatron"])
                m["excepts"] += info_ng["catch_vacios"]
        elif ext in (".cs", ".razor") and not es_test:
            info_cs = _analizar_codigo_csharp(full_path, rel_path)
            m["acoplamiento_bd"].extend(info_cs["acoplamiento_db"])
            m["seguridad"].extend(info_cs["seguridad"])
            m["excepts"] += info_cs["catch_vacios"] + info_cs["catch_default"]
            m["catch_desglose"]["total"] += info_cs["catch_total"]
            m["catch_desglose"]["vacios"] += info_cs["catch_vacios"]
            m["catch_desglose"]["default"] += info_cs["catch_default"]
        elif ext in (".php", ".phtml") and not es_test:
            info_php = _analizar_codigo_php(full_path, rel_path)
            m["acoplamiento_bd"].extend(info_php["modelos_procedurales"])
            m["seguridad"].extend(info_php["seguridad"])
            m["excepts"] += info_php["catch_vacios"]
        elif ext == ".java" and not es_test:
            info_java = _analizar_codigo_java(full_path, rel_path)
            m["acoplamiento_bd"].extend(info_java["acoplamiento_bd"])
            m["seguridad"].extend(info_java["seguridad"])
            m["excepts"] += info_java["catch_vacios"]
        elif ext in (".kt", ".kts") and not es_test:
            info_kt = _analizar_codigo_kotlin(full_path, rel_path)
            m["acoplamiento_bd"].extend(info_kt["acoplamiento_bd"])
            m["seguridad"].extend(info_kt["seguridad"])
            m["alertas"].extend(info_kt["alertas_antipatron"])
            m["excepts"] += info_kt["catch_vacios"]
        elif ext == ".dart" and not es_test:
            info_dart = _analizar_codigo_flutter_dart(full_path, rel_path)
            m["acoplamiento_bd"].extend(info_dart["acoplamiento_bd"])
            m["seguridad"].extend(info_dart["seguridad"])
            m["alertas"].extend(info_dart["alertas_antipatron"])
            m["excepts"] += info_dart["catch_vacios"]
        if ext != ".py" and not es_test:
            rels = _extraer_imports_poliglota(full_path, ext, nombres_conocidos)
            if rels:
                grafo_imports[Path(rel_path).stem] = rels
    repo = _auditar_seguridad_e_higiene_repo(ruta_dir)
    m["seguridad"].extend(repo["seguridad"])
    m["higiene_git"].extend(repo["higiene_git"])
    m["ciclos"] = _detectar_ciclos_imports(grafo_imports)
    # Calcular Hotspots de acoplamiento en el grafo (archivos que más dependencias invocan o reciben)
    grados: Dict[str, int] = {}
    for origen, destinos in grafo_imports.items():
        grados[origen] = grados.get(origen, 0) + len(destinos)
        for d in destinos:
            grados[d] = grados.get(d, 0) + 1
    m["hotspots_acoplamiento"] = [
        f"{nodo} ({grado} conexiones en grafo)"
        for nodo, grado in sorted(grados.items(), key=lambda x: x[1], reverse=True)[:5]
        if grado >= 2
    ]
    stack_info = _detectar_stack_proyecto(ruta_dir, conteo_leng)
    total_archivos = len(archivos_codigo)
    total_lineas = sum(x[2] for x in archivos_codigo)
    from core.auditoria_reglas_codigo import evaluar_reglas_auditoria_codigo

    eval_reglas = evaluar_reglas_auditoria_codigo(ruta_dir, archivos_codigo=archivos_codigo)
    m["hallazgos_reglas"] = eval_reglas["hallazgos"]
    m["resumen_reglas"] = eval_reglas["resumen_categorias"]
    puntaje = _calcular_puntaje_auditoria(m)
    return {
        "vacio": False,
        "m": m,
        "stack_info": stack_info,
        "total_archivos": total_archivos,
        "total_lineas": total_lineas,
        "umbral_alerta": umbral_alerta,
        "umbral_critico": umbral_critico,
        "puntaje": puntaje,
        "archivos_codigo": archivos_codigo,
    }
def auditar_arquitectura_proyecto(ruta_proyecto: str = ".", umbral_lineas: int = 300) -> str:
    """
    Nivel de riesgo: Nivel 0 (Solo lectura).
    Audita la arquitectura de un proyecto usando análisis estático y AST.
    """
    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not ruta_dir.exists() or not ruta_dir.is_dir():
        return f"[ERROR] No encontré el directorio del proyecto en: {ruta_dir}"
    datos = _analizar_metricas_completas_proyecto(ruta_dir, umbral_lineas)
    if datos.get("vacio"):
        return f"[INFO] El directorio '{ruta_dir.name}' no contiene archivos de código fuente reconocibles."
    return _formatear_reporte_auditoria(
        ruta_dir, datos["stack_info"], datos["total_archivos"], datos["total_lineas"],
        datos["umbral_alerta"], datos["umbral_critico"], datos["m"]
    )

def _inspeccionar_repo_git(ruta_repo: Path) -> str:
    """Obtiene el resumen de estado Git de un repositorio individual."""
    try:
        kw = {"cwd": str(ruta_repo), "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 5}
        rama = subprocess.run(["git", "branch", "--show-current"], **kw).stdout.strip() or "HEAD desacoplado"
        lineas_st = [l for l in subprocess.run(["git", "status", "--porcelain"], **kw).stdout.splitlines() if l.strip()]
        modif = sum(1 for l in lineas_st if not l.startswith("??"))
        nuevos = sum(1 for l in lineas_st if l.startswith("??"))
        u_commit = subprocess.run(["git", "log", "-1", "--format=%h - %s (%cr)"], **kw).stdout.strip() or "Sin commits aún"
        ahead_p = subprocess.run(["git", "rev-list", "--count", "@{u}..HEAD"], **kw)
        pend = int(ahead_p.stdout.strip()) if ahead_p.returncode == 0 and ahead_p.stdout.strip().isdigit() else 0
        estado = "[OK] Limpio (al día)" if not lineas_st else f"[CAMBIOS] {modif} modificados, {nuevos} nuevos sin trackear"
        push_info = f" | [PUSH] {pend} commits pendientes de push" if pend > 0 else ""
        return f"[REPO] {ruta_repo.name} [rama: {rama}] -> {estado}{push_info}\n   Último commit: {u_commit}"
    except (OSError, subprocess.SubprocessError) as e:
        return f"[REPO] {ruta_repo.name} -> Error al consultar Git: {e}"
def estado_git_proyectos(ruta_proyecto: str = ".") -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Revisa el estado de Git de uno o varios proyectos."""
    ruta_dir = _resolver_directorio_proyecto(ruta_proyecto)
    if not ruta_dir.exists() or not ruta_dir.is_dir():
        return f"[ERROR] No existe el directorio: {ruta_dir}"
    repos = [ruta_dir] if (ruta_dir / ".git").exists() else [
        sub for sub in sorted(ruta_dir.iterdir())
        if sub.is_dir() and not sub.name.startswith(".") and (sub / ".git").exists()
    ]
    if not repos:
        return f"[INFO] No se encontró un repositorio Git inicializado en '{ruta_dir}'."
    reportes = [f"[ESTADO DE REPOSITORIOS GIT ({len(repos)} detectados)]:"]
    reportes.extend(_inspeccionar_repo_git(r) for r in repos[:10])
    return "\n\n".join(reportes)

def _es_carpeta_desktop_raiz(carpeta: Optional[Path]) -> bool:
    """Evita tratar la carpeta raíz Desktop del usuario como proyecto o fixture aislado."""
    if not carpeta:
        return False
    try:
        return carpeta.resolve() == (Path.home() / "Desktop").resolve()
    except Exception:
        return False
