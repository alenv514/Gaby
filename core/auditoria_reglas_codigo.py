"""
core/auditoria_reglas_codigo.py — Evaluador declarativo de reglas de auditoría sobre código existente.

Carga reglas declarativas desde `habilidades/reglas_auditoria_codigo.json` (o un directorio custom
para pruebas) y audita código existente en repositorios sobre tres frentes universales sin literales
de dominio:
1. Ausencia de RLS (`sql_sin_rls`) en tablas SQL con columnas de aislamiento/pertenencia.
2. Errores ignorados silenciosamente (`regex_multilinea`) en múltiples lenguajes.
3. Ausencia de tests (`ausencia_tests`) cuando existen archivos fuente sin pruebas equivalentes.
"""
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

_HABILIDADES_DIR_DEFAULT = Path(__file__).resolve().parent.parent / "habilidades"
_DIRS_EXCLUIDOS_SCAN: Set[str] = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
    "obj", "bin", "target", ".gradle", ".next", ".nuxt", "coverage",
    "vendor", "third_party", "externals", "backups", "backups_seguridad",
}


def cargar_reglas_auditoria_codigo(habilidades_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Carga bajo demanda las reglas declarativas de auditoría de código (`reglas_codigo`) desde JSON."""
    directorio = Path(habilidades_dir) if habilidades_dir is not None else _HABILIDADES_DIR_DEFAULT
    if not directorio.exists() or not directorio.is_dir():
        return []

    reglas: List[Dict[str, Any]] = []
    for arch in sorted(directorio.glob("*.json"), key=lambda p: p.name.lower()):
        if arch.name.startswith("."):
            continue
        try:
            datos = json.loads(arch.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(datos, dict) or not isinstance(datos.get("reglas_codigo"), list):
            continue
        cat_default = str(datos.get("categoria") or arch.stem).strip()
        for r in datos["reglas_codigo"]:
            if not isinstance(r, dict) or not r.get("id") or not r.get("tipo"):
                continue
            item = dict(r)
            item.setdefault("categoria", cat_default)
            item.setdefault("severidad", "MEDIA")
            item["archivo_origen"] = arch.name
            reglas.append(item)
    return reglas


def _es_archivo_test(rel_path: str, indicadores_ruta: List[str], rx_archivos: List[re.Pattern]) -> bool:
    """Determina de forma declarativa si una ruta pertenece a una suite de pruebas."""
    rel_norm = "/" + rel_path.replace("\\", "/").lstrip("/")
    rel_low = rel_norm.lower()
    if any(ind.lower() in rel_low for ind in indicadores_ruta):
        return True
    nombre = Path(rel_path).name
    return any(rx.match(nombre) for rx in rx_archivos)


def _recolectar_archivos_scan(ruta_dir: Path) -> List[Tuple[Path, str, str]]:
    """Recolecta archivos fuente y SQL del repositorio excluyendo dependencias y artefactos compilados."""
    salida: List[Tuple[Path, str, str]] = []
    for root, dirs, files in os.walk(ruta_dir):
        dirs[:] = [d for d in dirs if d not in _DIRS_EXCLUIDOS_SCAN and not d.startswith(".")]
        for fname in sorted(files):
            full_p = Path(root) / fname
            ext = full_p.suffix.lower()
            try:
                rel_p = str(full_p.relative_to(ruta_dir)).replace("\\", "/")
            except ValueError:
                rel_p = fname
            salida.append((full_p, rel_p, ext))
    return salida


def _extraer_tablas_aislamiento_sql(
    texto_sql: str,
    rel_path: str,
    cols_aislamiento: Set[str],
) -> List[Dict[str, Any]]:
    """Extrae tablas `CREATE TABLE` que declaran columnas de aislamiento sin dialecto SQLite local."""
    if re.search(r"\bAUTOINCREMENT\b|\bPRAGMA\s+foreign_keys\b", texto_sql, re.IGNORECASE):
        return []
    tablas: List[Dict[str, Any]] = []
    rx_ct = re.compile(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:[\w\"`]+\.)?([\"`\w]+)\s*\(",
        re.IGNORECASE,
    )
    for m in rx_ct.finditer(texto_sql):
        t_nom = m.group(1).strip('"`').lower()
        idx_ini = m.end()
        nivel = 1
        idx = idx_ini
        n = len(texto_sql)
        while idx < n and nivel > 0:
            ch = texto_sql[idx]
            if ch == "(":
                nivel += 1
            elif ch == ")":
                nivel -= 1
            idx += 1
        cuerpo = texto_sql[idx_ini:max(idx_ini, idx - 1)]
        cols_detectadas: List[str] = []
        for col_cand in cols_aislamiento:
            if re.search(rf"(?im)^\s*\"?{re.escape(col_cand)}\"?\s+[A-Za-z]", cuerpo):
                cols_detectadas.append(col_cand)
        if cols_detectadas:
            linea = texto_sql[:m.start()].count("\n") + 1
            tablas.append({
                "tabla": t_nom,
                "columnas": sorted(cols_detectadas),
                "archivo": rel_path,
                "linea": linea,
            })
    return tablas


def _evaluar_sql_sin_rls(
    regla: Dict[str, Any],
    archivos_repo: List[Tuple[Path, str, str]],
) -> List[Dict[str, Any]]:
    """Evalúa tablas SQL con columnas de pertenencia/aislamiento que carecen de RLS."""
    cols_aislamiento = {str(c).strip().lower() for c in (regla.get("columnas_aislamiento") or []) if str(c).strip()}
    if not cols_aislamiento:
        return []

    sql_files = [(p, rel) for p, rel, ext in archivos_repo if ext == ".sql"]
    if not sql_files:
        return []

    corpus_sql_partes: List[str] = []
    tablas_candidatas: List[Dict[str, Any]] = []
    for full_p, rel_p in sql_files:
        try:
            txt = full_p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        corpus_sql_partes.append(txt)
        tablas_candidatas.extend(_extraer_tablas_aislamiento_sql(txt, rel_p, cols_aislamiento))

    if not tablas_candidatas:
        return []

    corpus_sql = "\n".join(corpus_sql_partes)
    hallazgos: List[Dict[str, Any]] = []
    vistas: Set[str] = set()
    for tab in tablas_candidatas:
        t_nom = tab["tabla"]
        if t_nom in vistas:
            continue
        rx_enable = re.compile(
            rf"ALTER\s+TABLE\s+(?:ONLY\s+)?(?:[\w\"`]+\.)?\"?{re.escape(t_nom)}\"?\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY\b",
            re.IGNORECASE,
        )
        rx_policy = re.compile(
            rf"CREATE\s+POLICY\s+[^;]+\s+ON\s+(?:[\w\"`]+\.)?\"?{re.escape(t_nom)}\"?\b",
            re.IGNORECASE,
        )
        tiene_enable = bool(rx_enable.search(corpus_sql))
        tiene_policy = bool(rx_policy.search(corpus_sql))
        if tiene_enable and tiene_policy:
            continue
        vistas.add(t_nom)
        faltante = "ENABLE ROW LEVEL SECURITY ni CREATE POLICY" if (not tiene_enable and not tiene_policy) else (
            "CREATE POLICY" if tiene_enable else "ENABLE ROW LEVEL SECURITY"
        )
        hallazgos.append({
            "id": str(regla["id"]),
            "categoria": "rls",
            "severidad": str(regla.get("severidad") or "ALTA"),
            "archivo": tab["archivo"],
            "linea": tab["linea"],
            "ubicacion": f"{tab['archivo']}:{tab['linea']}",
            "mensaje": f"Tabla `{t_nom}` declara columna(s) de aislamiento ({', '.join(tab['columnas'])}) sin {faltante}.",
            "recomendacion": str(regla.get("recomendacion") or ""),
        })
    return hallazgos


def _evaluar_regex_multilinea(
    regla: Dict[str, Any],
    archivos_codigo: List[Tuple[Path, str, int, str]],
    indicadores_ruta_test: List[str],
    rx_archivos_test: List[re.Pattern],
) -> List[Dict[str, Any]]:
    """Evalúa reglas regex declarativas (errores ignorados) sobre archivos de producción."""
    patron_raw = str(regla.get("patron") or "").strip()
    exts = {str(e).lower() for e in (regla.get("extensiones") or []) if str(e).strip()}
    if not patron_raw or not exts:
        return []
    try:
        rx = re.compile(patron_raw, re.MULTILINE)
    except re.error:
        return []

    hallazgos: List[Dict[str, Any]] = []
    for full_p, rel_p, _nl, ext in archivos_codigo:
        if ext.lower() not in exts:
            continue
        if _es_archivo_test(rel_p, indicadores_ruta_test, rx_archivos_test):
            continue
        try:
            txt = full_p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in rx.finditer(txt):
            linea = txt[:m.start()].count("\n") + 1
            fragmento = " ".join(m.group(0).strip().splitlines())
            if len(fragmento) > 70:
                fragmento = fragmento[:67] + "..."
            hallazgos.append({
                "id": str(regla["id"]),
                "categoria": str(regla.get("categoria") or "error_ignorado"),
                "severidad": str(regla.get("severidad") or "ALTA"),
                "archivo": rel_p,
                "linea": linea,
                "ubicacion": f"{rel_p}:{linea}",
                "mensaje": f"{regla.get('titulo', 'Error ignorado')} (`{fragmento}`).",
                "recomendacion": str(regla.get("recomendacion") or ""),
            })
    return hallazgos


def _evaluar_ausencia_tests(
    regla: Dict[str, Any],
    archivos_repo: List[Tuple[Path, str, str]],
) -> List[Dict[str, Any]]:
    """Evalúa si existen módulos de código de producción sin ningún archivo de tests en el proyecto."""
    exts_prod = {str(e).lower() for e in (regla.get("extensiones_produccion") or [])}
    exts_test = {str(e).lower() for e in (regla.get("extensiones_test") or [])} or exts_prod
    min_prod = int(regla.get("min_archivos_produccion") or 1)
    ind_rutas = [str(x) for x in (regla.get("indicadores_ruta_test") or ["/tests/", "/test/", "/__tests__/"])]
    rx_tests = [re.compile(p) for p in (regla.get("patrones_archivo_test") or [])]

    prod_count = 0
    test_count = 0
    for _fp, rel_p, ext in archivos_repo:
        if ext.lower() not in exts_prod and ext.lower() not in exts_test:
            continue
        if _es_archivo_test(rel_p, ind_rutas, rx_tests):
            if ext.lower() in exts_test:
                test_count += 1
        elif ext.lower() in exts_prod:
            prod_count += 1

    if prod_count >= min_prod and test_count == 0:
        return [{
            "id": str(regla["id"]),
            "categoria": "ausencia_tests",
            "severidad": str(regla.get("severidad") or "MEDIA"),
            "archivo": ".",
            "linea": None,
            "ubicacion": "repositorio",
            "mensaje": f"Se detectaron {prod_count} archivo(s) de producción sin ningún archivo o carpeta de tests.",
            "recomendacion": str(regla.get("recomendacion") or ""),
        }]
    return []


def evaluar_reglas_auditoria_codigo(
    ruta_dir: Path,
    archivos_codigo: Optional[List[Tuple[Path, str, int, str]]] = None,
    habilidades_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Carga reglas declarativas desde JSON y audita el repositorio existente en búsqueda de:
    - Brechas RLS en SQL (`rls`)
    - Errores ignorados silenciosamente (`error_ignorado`)
    - Ausencia de suite de tests (`ausencia_tests`)
    """
    reglas = cargar_reglas_auditoria_codigo(habilidades_dir=habilidades_dir)
    if not reglas or not ruta_dir or not ruta_dir.is_dir():
        return {
            "hallazgos": [],
            "resumen_categorias": {"rls": 0, "error_ignorado": 0, "ausencia_tests": 0},
            "reglas_cargadas": len(reglas),
            "lineas_md": [],
        }

    archivos_repo = _recolectar_archivos_scan(ruta_dir)
    if archivos_codigo is None:
        archivos_codigo_norm = [(p, rel, 0, ext) for p, rel, ext in archivos_repo]
    else:
        archivos_codigo_norm = archivos_codigo

    regla_tst = next((r for r in reglas if r.get("tipo") == "ausencia_tests"), {})
    ind_ruta_t = [str(x) for x in (regla_tst.get("indicadores_ruta_test") or ["/tests/", "/test/", "/__tests__/"])]
    rx_arch_t = [re.compile(p) for p in (regla_tst.get("patrones_archivo_test") or [])]

    hallazgos: List[Dict[str, Any]] = []
    for regla in reglas:
        tipo = str(regla.get("tipo") or "").strip().lower()
        if tipo == "sql_sin_rls":
            hallazgos.extend(_evaluar_sql_sin_rls(regla, archivos_repo))
        elif tipo == "regex_multilinea":
            hallazgos.extend(_evaluar_regex_multilinea(regla, archivos_codigo_norm, ind_ruta_t, rx_arch_t))
        elif tipo == "ausencia_tests":
            hallazgos.extend(_evaluar_ausencia_tests(regla, archivos_repo))

    resumen = {"rls": 0, "error_ignorado": 0, "ausencia_tests": 0}
    for h in hallazgos:
        cat = h.get("categoria", "")
        if cat in resumen:
            resumen[cat] += 1
        else:
            resumen[cat] = resumen.get(cat, 0) + 1

    lineas_md = [
        f"  - [{h['id']}][{h['severidad']}] `{h['ubicacion']}`: {h['mensaje']} [RECOMENDACIÓN: {h['recomendacion']}]"
        for h in hallazgos
    ]

    return {
        "hallazgos": hallazgos,
        "resumen_categorias": resumen,
        "reglas_cargadas": len(reglas),
        "lineas_md": lineas_md,
    }
