"""
core/migraciones_sql.py — Descubrimiento ordenado y reducción determinista de migraciones SQL.

Resuelve el estado final de un esquema DDL a través de múltiples archivos `.sql` en raíz o
subcarpetas de migraciones (`migrations/`, `db/migration/`, `sql/`, etc.), aplicando en orden
secuencial sentencias `CREATE TABLE`, `ALTER TABLE` (`ADD/DROP/RENAME/ALTER COLUMN`,
`ADD/DROP CONSTRAINT`, `PRIMARY KEY`), `DROP TABLE` y `CREATE INDEX`, además de detectar
operaciones de migración riesgosas en caliente.
"""
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

_RUTA_MANIFIESTOS = Path(__file__).resolve().parent / "manifiestos_stack.json"


def _cargar_dirs_excluidos() -> Set[str]:
    base = {
        ".git", "node_modules", ".venv", "venv", "venv_gaby", "dist",
        "build", "target", "obj", "bin", "__pycache__", ".pytest_cache",
    }
    try:
        datos = json.loads(_RUTA_MANIFIESTOS.read_text(encoding="utf-8"))
        base.update(datos.get("dirs_excluidos") or [])
    except Exception:
        pass
    return base


_DIRS_EXCLUIDOS_SQL = _cargar_dirs_excluidos()
_NOMBRES_ROLLBACK_IGNORADOS = re.compile(
    r"(?:^|[._\-])(?:down|rollback|revert|undo)(?:[._\-]|$)",
    flags=re.IGNORECASE,
)


def _limpiar_comentarios_preservando_lineas(sql_text: str) -> str:
    """Elimina comentarios `--` y `/* ... */` fuera de literales entre comillas conservando saltos de línea."""
    s = sql_text or ""
    n = len(s)
    out: List[str] = []
    comilla: Optional[str] = None
    i = 0
    while i < n:
        ch = s[i]
        if comilla is not None:
            out.append(ch)
            if ch == comilla:
                if i + 1 < n and s[i + 1] == comilla:
                    out.append(s[i + 1])
                    i += 2
                    continue
                comilla = None
            i += 1
            continue

        if ch in ("'", '"'):
            comilla = ch
            out.append(ch)
            i += 1
        elif ch == "-" and i + 1 < n and s[i + 1] == "-":
            out.append("  ")
            i += 2
            while i < n and s[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == "/" and i + 1 < n and s[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n and not (s[i] == "*" and i + 1 < n and s[i + 1] == "/"):
                out.append("\n" if s[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("  ")
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _enmascarar_punto_y_coma_en_literales(sql_text: str) -> str:
    """Sustituye `;` dentro de literales `'...'` o `\"...\"` por `\x1f` para no truncar sentencias."""
    s = sql_text or ""
    n = len(s)
    out: List[str] = []
    comilla: Optional[str] = None
    i = 0
    while i < n:
        ch = s[i]
        if comilla is not None:
            if ch == comilla:
                out.append(ch)
                if i + 1 < n and s[i + 1] == comilla:
                    out.append(s[i + 1])
                    i += 2
                    continue
                comilla = None
                i += 1
                continue
            out.append("\x1f" if ch == ";" else ch)
            i += 1
            continue

        if ch in ("'", '"'):
            comilla = ch
        out.append(ch)
        i += 1
    return "".join(out)


def _calcular_linea_sql(texto: str, offset: int, linea_base: int = 1) -> int:
    if offset <= 0:
        return max(1, int(linea_base))
    return max(1, int(linea_base) + texto[:offset].count("\n"))


def _dividir_clausulas_nivel_superior(texto: str) -> List[str]:
    """Divide cláusulas separadas por coma ignorando comas dentro de paréntesis o comillas."""
    partes: List[str] = []
    actual: List[str] = []
    profundidad = 0
    comilla: Optional[str] = None
    for ch in texto:
        if comilla:
            actual.append(ch)
            if ch == comilla:
                comilla = None
            continue
        if ch in ("'", '"'):
            comilla = ch
            actual.append(ch)
        elif ch == "(":
            profundidad += 1
            actual.append(ch)
        elif ch == ")":
            profundidad = max(0, profundidad - 1)
            actual.append(ch)
        elif ch == "," and profundidad == 0:
            frag = "".join(actual).strip()
            if frag:
                partes.append(frag)
            actual = []
        else:
            actual.append(ch)
    ultimo = "".join(actual).strip()
    if ultimo:
        partes.append(ultimo)
    return partes


def _normalizar_tipo_columna(tipo_raw: str) -> str:
    base = re.sub(r"\(.*?\)", "", str(tipo_raw or "").strip()).lower().strip(",")
    tok = base.split()[0] if base.split() else ""
    if tok in ("timestamp", "timestamptz"):
        return "timestamptz"
    if tok in ("character", "varchar", "text"):
        return "string"
    if tok in ("int", "integer", "smallint", "serial"):
        return "int"
    if tok == "bigserial":
        return "bigint"
    return tok


def _extraer_tupla_version(segmento: str) -> Optional[Tuple[int, ...]]:
    """Extrae prefijo numérico de versión/timestamp (ej. `002_...`, `V1.10__...`, `20261125_...`)."""
    limpio = segmento.strip()
    m_flyway = re.match(r"^[vV](\d+(?:[._]\d+)*)(?:__|_|-|\b)", limpio)
    if m_flyway:
        return tuple(int(x) for x in re.split(r"[._]", m_flyway.group(1)) if x.isdigit())
    m_num = re.match(r"^(\d+)(?:[_.\-]|$)", limpio)
    if m_num:
        return (int(m_num.group(1)),)
    return None


def _clave_orden_migracion(archivo: Path, carpeta_raiz: Path) -> Tuple[int, Tuple[int, ...], str]:
    """
    Ordena determinísticamente archivos SQL:
    1. Esquemas base en raíz (`init.sql`, `schema.sql`) sin prefijo superior van primero si son base `0`,
       seguidos por migraciones versionadas en orden numérico exacto (`1, 2, 10`, no `1, 10, 2`).
    2. Si el archivo se llama `migration.sql` o `up.sql`, toma la versión de su carpeta padre.
    """
    try:
        rel = str(archivo.resolve().relative_to(carpeta_raiz.resolve())).replace("\\", "/")
    except Exception:
        rel = archivo.name

    stem_low = archivo.stem.lower()
    ver = _extraer_tupla_version(archivo.stem)
    if ver is None and stem_low in ("migration", "up") and archivo.parent != carpeta_raiz:
        ver = _extraer_tupla_version(archivo.parent.name)

    if ver is not None:
        return (1, ver, rel.lower())
    if stem_low in ("init", "schema", "base", "00_init"):
        return (0, (0,), rel.lower())
    return (2, (0,), rel.lower())


def descubrir_archivos_migraciones_sql(carpeta: Optional[Path], max_archivos: int = 80) -> List[Path]:
    """
    Descubre recursivamente archivos `.sql` del proyecto ignorando directorios excluidos y
    scripts de reversión (`down.sql`, `rollback`), devolviéndolos en orden secuencial de ejecución.
    """
    if not carpeta or not isinstance(carpeta, Path) or not carpeta.is_dir():
        return []
    try:
        if carpeta.resolve() == (Path.home() / "Desktop").resolve():
            return []
    except Exception:
        pass

    candidatos: List[Path] = []
    try:
        for p in carpeta.rglob("*.sql"):
            if not p.is_file():
                continue
            try:
                rel_parts = p.relative_to(carpeta).parts
            except Exception:
                rel_parts = p.parts
            if any(part in _DIRS_EXCLUIDOS_SQL for part in rel_parts):
                continue
            if _NOMBRES_ROLLBACK_IGNORADOS.search(p.stem):
                continue
            candidatos.append(p)
    except OSError:
        return []

    ordenados = sorted(candidatos, key=lambda x: _clave_orden_migracion(x, carpeta))
    return ordenados[:max_archivos]


def reducir_migraciones_ddl(
    bloques_sql: List[Tuple[str, str, int]],
) -> Dict[str, Any]:
    """
    Aplica en orden una secuencia de bloques `(archivo_origen, sql_text, linea_base)` y devuelve
    el esquema consolidado final:
      {
        "tablas": List[Dict[str, Any]],
        "roles": List[Tuple[str, str, int]],
        "indices_por_tabla": Dict[str, Set[str]],
        "indices_globales": Set[str],
      }
    """
    from core.hechos_proyecto import extraer_tablas_desde_texto_sql

    tablas_map: Dict[str, Dict[str, Any]] = {}
    roles_vistos: Set[str] = set()
    roles_con_origen: List[Tuple[str, str, int]] = []
    constraints_fk: Dict[Tuple[str, str], str] = {}
    indices_por_tabla: Dict[str, Set[str]] = {}
    indices_globales: Set[str] = set()

    for archivo_origen, raw_sql, linea_base in bloques_sql:
        if not raw_sql or not raw_sql.strip():
            continue
        limpio_sql = _limpiar_comentarios_preservando_lineas(raw_sql)
        limpio_masked = _enmascarar_punto_y_coma_en_literales(limpio_sql)
        texto_sc = limpio_masked + "\n;"

        # 1. Detectar metadatos crudos en CREATE TABLE antes de normalizar (PK explícita y SERIAL)
        meta_create: Dict[str, Dict[str, bool]] = {}
        for m_cr in re.finditer(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:[`\"'\[]?\w+[`\"'\]]?\s*\.\s*)?[`\"'\[]?(\w+)[`\"'\]]?\s*\((.*?)\)\s*;",
            texto_sc,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            t_cr_low = m_cr.group(1).strip().lower()
            cuerpo_cr = m_cr.group(2).replace("\x1f", ";")
            cuerpo_cr_low = cuerpo_cr.lower()
            meta_create[t_cr_low] = {
                "tiene_pk_explicita": "primary key" in cuerpo_cr_low,
                "usa_serial": bool(re.search(r"\b(?:small|big)?serial\b", cuerpo_cr_low)),
            }
            # Capturar nombres de CONSTRAINT fk explícitos dentro de CREATE TABLE
            for m_cfk in re.finditer(
                r"CONSTRAINT\s+[`\"'\[]?(\w+)[`\"'\]]?\s+FOREIGN\s+KEY\s*\(\s*[`\"'\[]?(\w+)[`\"'\]]?\s*\)",
                cuerpo_cr,
                flags=re.IGNORECASE,
            ):
                constraints_fk[(t_cr_low, m_cfk.group(1).lower())] = m_cfk.group(2).lower()

        # Solo pasar las sentencias CREATE TABLE y CHECK iniciales a extraer_tablas_desde_texto_sql
        # para que las operaciones ALTER/DROP se apliquen en orden exacto abajo.
        sql_sin_alter = re.sub(
            r"\bALTER\s+TABLE\b[\s\S]*?;",
            lambda m: "".join("\n" if c == "\n" else " " for c in m.group(0)),
            limpio_masked,
            flags=re.IGNORECASE,
        ).replace("\x1f", ";")
        tabs_base, roles_sql = extraer_tablas_desde_texto_sql(
            sql_sin_alter,
            archivo_origen=archivo_origen,
            linea_base=linea_base,
        )
        for r in roles_sql:
            if r not in roles_vistos:
                roles_vistos.add(r)
                m_rol = re.search(rf"'{re.escape(r)}'", limpio_sql)
                lin_r = _calcular_linea_sql(limpio_sql, m_rol.start(), linea_base) if m_rol else linea_base
                roles_con_origen.append((r, archivo_origen, lin_r))

        for t in tabs_base:
            t_key = t["nombre"].lower()
            meta_t = meta_create.get(t_key, {})
            t.setdefault("tiene_pk_explicita", meta_t.get("tiene_pk_explicita", False))
            t.setdefault("usa_serial", meta_t.get("usa_serial", False))
            if t_key not in tablas_map:
                tablas_map[t_key] = t
            else:
                exist = tablas_map[t_key]
                exist["tiene_pk_explicita"] = bool(exist.get("tiene_pk_explicita") or t.get("tiene_pk_explicita"))
                exist["usa_serial"] = bool(exist.get("usa_serial") or t.get("usa_serial"))
                cols_ex = {c["nombre"].lower() for c in exist.get("columnas") or []}
                for col in t.get("columnas") or []:
                    if col["nombre"].lower() not in cols_ex:
                        exist["columnas"].append(col)
                        cols_ex.add(col["nombre"].lower())
                exist.setdefault("fks", {}).update(t.get("fks") or {})
                exist.setdefault("fk_col_destinos", {}).update(t.get("fk_col_destinos") or {})
                exist.setdefault("fk_on_delete", {}).update(t.get("fk_on_delete") or {})
                for chk in t.get("checks") or []:
                    if chk not in exist.setdefault("checks", []):
                        exist["checks"].append(chk)

        # 2. Procesar DROP TABLE y ALTER TABLE en orden secuencial real dentro del archivo
        patron_ops = re.compile(
            r"\b(?P<op>DROP\s+TABLE|ALTER\s+TABLE)\b(?P<body>[\s\S]*?);",
            flags=re.IGNORECASE,
        )
        for m_op in patron_ops.finditer(texto_sc):
            op_tipo = re.sub(r"\s+", " ", m_op.group("op").upper())
            body = m_op.group("body").replace("\x1f", ";").strip()
            linea_op = _calcular_linea_sql(texto_sc, m_op.start(), linea_base)

            if op_tipo == "DROP TABLE":
                m_dt = re.match(
                    r"^(?:IF\s+EXISTS\s+)?(?:[`\"'\[]?\w+[`\"'\]]?\s*\.\s*)?[`\"'\[]?(\w+)[`\"'\]]?",
                    body,
                    flags=re.IGNORECASE,
                )
                if m_dt:
                    t_drop = m_dt.group(1).lower()
                    tablas_map.pop(t_drop, None)
                    indices_por_tabla.pop(t_drop, None)
                continue

            # ALTER TABLE [IF EXISTS] [ONLY] [schema.]tabla <acciones>
            m_at = re.match(
                r"^(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:[`\"'\[]?\w+[`\"'\]]?\s*\.\s*)?[`\"'\[]?(\w+)[`\"'\]]?\s+([\s\S]+)$",
                body,
                flags=re.IGNORECASE,
            )
            if not m_at:
                continue
            t_raw = m_at.group(1).strip()
            t_key = t_raw.lower()
            acciones_raw = m_at.group(2).strip()

            if t_key not in tablas_map:
                tablas_map[t_key] = {
                    "nombre": t_raw,
                    "columnas": [],
                    "fks": {},
                    "fk_col_destinos": {},
                    "fk_on_delete": {},
                    "checks": [],
                    "tiene_pk_explicita": False,
                    "usa_serial": False,
                    "origen": {"archivo": archivo_origen, "linea": linea_op},
                }
            tabla_obj = tablas_map[t_key]

            for clausula in _dividir_clausulas_nivel_superior(acciones_raw):
                cl = clausula.strip()
                if not cl:
                    continue

                # 2a. RENAME TO nueva_tabla
                m_ren_t = re.match(r"^RENAME\s+TO\s+[`\"'\[]?(\w+)[`\"'\]]?$", cl, flags=re.IGNORECASE)
                if m_ren_t:
                    nuevo_t = m_ren_t.group(1).strip()
                    nuevo_k = nuevo_t.lower()
                    tabla_obj["nombre"] = nuevo_t
                    if nuevo_k != t_key:
                        tablas_map[nuevo_k] = tablas_map.pop(t_key)
                        if t_key in indices_por_tabla:
                            indices_por_tabla[nuevo_k] = indices_por_tabla.pop(t_key)
                        t_key = nuevo_k
                    continue

                # 2b. RENAME [COLUMN] vieja TO nueva
                m_ren_c = re.match(
                    r"^RENAME\s+(?:COLUMN\s+)?[`\"'\[]?(\w+)[`\"'\]]?\s+TO\s+[`\"'\[]?(\w+)[`\"'\]]?$",
                    cl,
                    flags=re.IGNORECASE,
                )
                if m_ren_c:
                    c_old, c_new = m_ren_c.group(1), m_ren_c.group(2)
                    c_old_l, c_new_l = c_old.lower(), c_new.lower()
                    for col in tabla_obj["columnas"]:
                        if col["nombre"].lower() == c_old_l:
                            col["nombre"] = c_new
                            col["origen"] = {"archivo": archivo_origen, "linea": linea_op}
                    for d_map in (tabla_obj.get("fks"), tabla_obj.get("fk_col_destinos"), tabla_obj.get("fk_on_delete")):
                        if isinstance(d_map, dict) and c_old_l in d_map:
                            d_map[c_new_l] = d_map.pop(c_old_l)
                    if t_key in indices_por_tabla and c_old_l in indices_por_tabla[t_key]:
                        indices_por_tabla[t_key].discard(c_old_l)
                        indices_por_tabla[t_key].add(c_new_l)
                    continue

                # 2c. DROP CONSTRAINT [IF EXISTS] nombre
                m_drop_con = re.match(
                    r"^DROP\s+CONSTRAINT\s+(?:IF\s+EXISTS\s+)?[`\"'\[]?(\w+)[`\"'\]]?(?:\s+(?:CASCADE|RESTRICT))?$",
                    cl,
                    flags=re.IGNORECASE,
                )
                if m_drop_con:
                    nom_c = m_drop_con.group(1).lower()
                    col_asoc = constraints_fk.pop((t_key, nom_c), None)
                    if col_asoc:
                        tabla_obj.get("fks", {}).pop(col_asoc, None)
                        tabla_obj.get("fk_col_destinos", {}).pop(col_asoc, None)
                        tabla_obj.get("fk_on_delete", {}).pop(col_asoc, None)
                        for col in tabla_obj["columnas"]:
                            if col["nombre"].lower() == col_asoc and col.get("tag") == "FK":
                                col["tag"] = ""
                    continue

                # 2d. DROP [COLUMN] [IF EXISTS] col
                m_drop_col = re.match(
                    r"^DROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?[`\"'\[]?(\w+)[`\"'\]]?(?:\s+(?:CASCADE|RESTRICT))?$",
                    cl,
                    flags=re.IGNORECASE,
                )
                if m_drop_col:
                    c_drop = m_drop_col.group(1).lower()
                    tabla_obj["columnas"] = [
                        c for c in tabla_obj["columnas"] if c["nombre"].lower() != c_drop
                    ]
                    tabla_obj.get("fks", {}).pop(c_drop, None)
                    tabla_obj.get("fk_col_destinos", {}).pop(c_drop, None)
                    tabla_obj.get("fk_on_delete", {}).pop(c_drop, None)
                    if t_key in indices_por_tabla:
                        indices_por_tabla[t_key].discard(c_drop)
                    continue

                # 2e. ALTER [COLUMN] col [SET DATA] TYPE nuevo_tipo
                m_alt_type = re.match(
                    r"^ALTER\s+(?:COLUMN\s+)?[`\"'\[]?(\w+)[`\"'\]]?\s+(?:SET\s+DATA\s+)?TYPE\s+([A-Za-z0-9_]+)",
                    cl,
                    flags=re.IGNORECASE,
                )
                if m_alt_type:
                    c_alt = m_alt_type.group(1).lower()
                    nuevo_t = _normalizar_tipo_columna(m_alt_type.group(2))
                    for col in tabla_obj["columnas"]:
                        if col["nombre"].lower() == c_alt:
                            col["tipo"] = nuevo_t
                            col["origen"] = {"archivo": archivo_origen, "linea": linea_op}
                    continue

                # 2f. ADD [CONSTRAINT nom] PRIMARY KEY (...)
                m_add_pk = re.match(
                    r"^ADD\s+(?:CONSTRAINT\s+[`\"'\[]?\w+[`\"'\]]?\s+)?PRIMARY\s+KEY\s*\(([^)]+)\)",
                    cl,
                    flags=re.IGNORECASE,
                )
                if m_add_pk:
                    tabla_obj["tiene_pk_explicita"] = True
                    cols_pk = {x.strip().strip("`\"'[]").lower() for x in m_add_pk.group(1).split(",") if x.strip()}
                    for col in tabla_obj["columnas"]:
                        if col["nombre"].lower() in cols_pk:
                            col["tag"] = "PK"
                    continue

                # 2g. ADD [CONSTRAINT nom] FOREIGN KEY (col) REFERENCES dest [(col_dest)] [ON DELETE ...]
                m_add_fk = re.match(
                    r"^ADD\s+(?:CONSTRAINT\s+[`\"'\[]?(\w+)[`\"'\]]?\s+)?FOREIGN\s+KEY\s*\(\s*[`\"'\[]?(\w+)[`\"'\]]?\s*\)\s*"
                    r"REFERENCES\s+(?:[`\"'\[]?\w+[`\"'\]]?\.)?[`\"'\[]?(\w+)[`\"'\]]?"
                    r"(?:\s*\(\s*[`\"'\[]?(\w+)[`\"'\]]?\s*\))?"
                    r"(?:\s+ON\s+DELETE\s+(CASCADE|RESTRICT|SET\s+NULL|NO\s+ACTION))?",
                    cl,
                    flags=re.IGNORECASE,
                )
                if m_add_fk:
                    nom_con = (m_add_fk.group(1) or "").lower()
                    col_fk_l = m_add_fk.group(2).lower()
                    dest_l = m_add_fk.group(3).lower()
                    dest_col_l = (m_add_fk.group(4) or "").lower()
                    on_del = re.sub(r"\s+", " ", m_add_fk.group(5).strip().upper()) if m_add_fk.group(5) else ""
                    tabla_obj.setdefault("fks", {})[col_fk_l] = dest_l
                    if dest_col_l:
                        tabla_obj.setdefault("fk_col_destinos", {})[col_fk_l] = dest_col_l
                    if on_del:
                        tabla_obj.setdefault("fk_on_delete", {})[col_fk_l] = on_del
                    if nom_con:
                        constraints_fk[(t_key, nom_con)] = col_fk_l
                    for col in tabla_obj["columnas"]:
                        if col["nombre"].lower() == col_fk_l:
                            if col.get("tag") != "PK":
                                col["tag"] = "FK"
                            if on_del:
                                col["on_delete"] = on_del
                    continue

                # 2h. ADD [CONSTRAINT nom] CHECK (...)
                m_add_chk = re.match(
                    r"^ADD\s+(?:CONSTRAINT\s+[`\"'\[]?\w+[`\"'\]]?\s+)?CHECK\s*\(([\s\S]+)\)$",
                    cl,
                    flags=re.IGNORECASE,
                )
                if m_add_chk:
                    expr = re.sub(r"\s+", " ", m_add_chk.group(1).strip())
                    if expr and expr not in tabla_obj.setdefault("checks", []):
                        tabla_obj["checks"].append(expr)
                    continue

                # 2i. ADD [COLUMN] [IF NOT EXISTS] col tipo [PRIMARY KEY | UNIQUE | REFERENCES ...]
                m_add_col = re.match(
                    r"^ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?[`\"'\[]?(\w+)[`\"'\]]?\s+([A-Za-z0-9_]+)(?:\s*\([^)]*\))?([\s\S]*)$",
                    cl,
                    flags=re.IGNORECASE,
                )
                if m_add_col and m_add_col.group(1).upper() not in {"CONSTRAINT", "PRIMARY", "FOREIGN", "UNIQUE", "CHECK"}:
                    c_nom = m_add_col.group(1)
                    c_low = c_nom.lower()
                    c_tipo_raw = m_add_col.group(2)
                    resto = m_add_col.group(3) or ""
                    if re.match(r"^(?:small|big)?serial$", c_tipo_raw, flags=re.IGNORECASE):
                        tabla_obj["usa_serial"] = True
                    c_tipo = _normalizar_tipo_columna(c_tipo_raw)
                    es_pk = "primary key" in resto.lower()
                    if es_pk:
                        tabla_obj["tiene_pk_explicita"] = True
                    es_uk = "unique" in resto.lower()
                    m_ref = re.search(
                        r"REFERENCES\s+(?:[`\"'\[]?\w+[`\"'\]]?\.)?[`\"'\[]?(\w+)[`\"'\]]?"
                        r"(?:\s*\(\s*[`\"'\[]?(\w+)[`\"'\]]?\s*\))?"
                        r"(?:\s+ON\s+DELETE\s+(CASCADE|RESTRICT|SET\s+NULL|NO\s+ACTION))?",
                        resto,
                        flags=re.IGNORECASE,
                    )
                    on_del_c = ""
                    if m_ref:
                        tabla_obj.setdefault("fks", {})[c_low] = m_ref.group(1).lower()
                        if m_ref.group(2):
                            tabla_obj.setdefault("fk_col_destinos", {})[c_low] = m_ref.group(2).lower()
                        if m_ref.group(3):
                            on_del_c = re.sub(r"\s+", " ", m_ref.group(3).strip().upper())
                            tabla_obj.setdefault("fk_on_delete", {})[c_low] = on_del_c
                    tag = "PK" if es_pk else ("FK" if c_low in tabla_obj.get("fks", {}) else ("UK" if es_uk else ""))
                    nuevo_col: Dict[str, Any] = {
                        "nombre": c_nom,
                        "tipo": c_tipo,
                        "tag": tag,
                        "origen": {"archivo": archivo_origen, "linea": linea_op},
                    }
                    if on_del_c:
                        nuevo_col["on_delete"] = on_del_c
                    cols_map_ex = {c["nombre"].lower(): idx for idx, c in enumerate(tabla_obj["columnas"])}
                    if c_low in cols_map_ex:
                        tabla_obj["columnas"][cols_map_ex[c_low]] = nuevo_col
                    else:
                        tabla_obj["columnas"].append(nuevo_col)

        # 3. Registrar índices explícitos CREATE [UNIQUE] INDEX ... ON [ONLY] [schema.]tabla [USING ...] (cols)
        for m_idx in re.finditer(
            r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?"
            r"[`\"'\[]?\w+[`\"'\]]?\s+ON\s+(?:ONLY\s+)?(?:[`\"'\[]?\w+[`\"'\]]?\.)?[`\"'\[]?(\w+)[`\"'\]]?"
            r"(?:\s+USING\s+\w+)?\s*\(([^)]+)\)",
            limpio_sql,
            flags=re.IGNORECASE,
        ):
            t_idx = m_idx.group(1).lower()
            dest_set = indices_por_tabla.setdefault(t_idx, set())
            for expr_col in m_idx.group(2).split(","):
                m_c = re.match(r"^\s*[`\"'\[]?([A-Za-z_]\w*)[`\"'\]]?", expr_col)
                if m_c:
                    col_i = m_c.group(1).lower()
                    dest_set.add(col_i)
                    indices_globales.add(col_i)

    return {
        "tablas": list(tablas_map.values()),
        "roles": roles_con_origen,
        "indices_por_tabla": indices_por_tabla,
        "indices_globales": indices_globales,
    }


def detectar_riesgos_migracion_sql(
    bloques_sql: List[Tuple[str, str, int]],
) -> List[str]:
    """
    Detecta patrones riesgosos para migraciones en producción con trazabilidad `archivo:linea`:
    1. `ADD [COLUMN] ... NOT NULL` sin `DEFAULT` ni `GENERATED`.
    2. `ALTER [COLUMN] ... TYPE` (reescritura de tabla y bloqueo exclusivo).
    3. `DROP TABLE` o `ALTER TABLE ... DROP [COLUMN]` destructivos.
    """
    riesgos: List[str] = []
    vistos: Set[str] = set()

    def _emitir(msg: str) -> None:
        if msg not in vistos:
            vistos.add(msg)
            riesgos.append(msg)

    for idx_b, (archivo_origen, raw_sql, linea_base) in enumerate(bloques_sql):
        if not raw_sql or not raw_sql.strip():
            continue
        limpio = _limpiar_comentarios_preservando_lineas(raw_sql)
        texto_sc = _enmascarar_punto_y_coma_en_literales(limpio) + "\n;"

        # DROP TABLE en migraciones evolutivas (o en cualquier archivo si no es IF EXISTS previo a CREATE de la misma tabla)
        tablas_creadas_mismo_archivo = {
            m.group(1).lower()
            for m in re.finditer(
                r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:[`\"'\[]?\w+[`\"'\]]?\s*\.\s*)?[`\"'\[]?(\w+)[`\"'\]]?",
                texto_sc,
                flags=re.IGNORECASE,
            )
        }
        for m_dt in re.finditer(
            r"\bDROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:[`\"'\[]?\w+[`\"'\]]?\s*\.\s*)?[`\"'\[]?(\w+)[`\"'\]]?",
            texto_sc,
            flags=re.IGNORECASE,
        ):
            t_nom = m_dt.group(1)
            if t_nom.lower() in tablas_creadas_mismo_archivo and idx_b == 0:
                continue
            lin = _calcular_linea_sql(texto_sc, m_dt.start(), linea_base)
            _emitir(
                f"[RIESGO MIGRACIÓN] `{archivo_origen}:{lin}` ejecuta `DROP TABLE {t_nom}` (pérdida de datos / ruptura de compatibilidad)."
            )

        for m_at in re.finditer(
            r"\bALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:[`\"'\[]?\w+[`\"'\]]?\s*\.\s*)?[`\"'\[]?(\w+)[`\"'\]]?\s+([\s\S]*?);",
            texto_sc,
            flags=re.IGNORECASE,
        ):
            t_nom = m_at.group(1)
            lin = _calcular_linea_sql(texto_sc, m_at.start(), linea_base)
            for cl in _dividir_clausulas_nivel_superior(m_at.group(2).replace("\x1f", ";")):
                cl_s = cl.strip()
                m_add = re.match(
                    r"^ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?[`\"'\[]?(\w+)[`\"'\]]?\s+([A-Za-z0-9_]+)([\s\S]*)$",
                    cl_s,
                    flags=re.IGNORECASE,
                )
                if m_add and m_add.group(1).upper() not in {"CONSTRAINT", "PRIMARY", "FOREIGN", "UNIQUE", "CHECK"}:
                    c_nom = m_add.group(1)
                    resto_low = (m_add.group(3) or "").lower()
                    if "not null" in resto_low and "default" not in resto_low and "generated" not in resto_low and "identity" not in resto_low:
                        _emitir(
                            f"[RIESGO MIGRACIÓN] `{archivo_origen}:{lin}` agrega `{t_nom}.{c_nom} NOT NULL` sin `DEFAULT` (falla o bloquea tablas con datos existentes)."
                        )

                m_type = re.match(
                    r"^ALTER\s+(?:COLUMN\s+)?[`\"'\[]?(\w+)[`\"'\]]?\s+(?:SET\s+DATA\s+)?TYPE\s+([A-Za-z0-9_]+)",
                    cl_s,
                    flags=re.IGNORECASE,
                )
                if m_type:
                    c_nom = m_type.group(1)
                    _emitir(
                        f"[RIESGO MIGRACIÓN] `{archivo_origen}:{lin}` cambia tipo de `{t_nom}.{c_nom}` (`ALTER TYPE` adquiere bloqueo exclusivo y reescribe tabla)."
                    )

                m_drop = re.match(
                    r"^DROP\s+(?:COLUMN\s+)?(?:IF\s+EXISTS\s+)?[`\"'\[]?(\w+)[`\"'\]]?(?:\s+(?:CASCADE|RESTRICT))?$",
                    cl_s,
                    flags=re.IGNORECASE,
                )
                if m_drop and m_drop.group(1).upper() != "CONSTRAINT":
                    c_nom = m_drop.group(1)
                    _emitir(
                        f"[RIESGO MIGRACIÓN] `{archivo_origen}:{lin}` elimina columna `{t_nom}.{c_nom}` (`DROP COLUMN` requiere despliegue en dos fases)."
                    )

    return riesgos
