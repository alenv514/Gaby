# =============================================================================
# herramientas/modelador_datos.py — Modelador de Bases de Datos y Diagramas ER
# =============================================================================
# Capacidades:
#   1. disenar_modelo_er: Genera diagrama Mermaid erDiagram, SQL DDL y modelos. [Nivel 1]
#   2. auditar_esquema_sql: Audita archivos .sql/.db y reconstruye erDiagram. [Nivel 0]
# =============================================================================
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _resolver_destino(ruta_destino: str) -> Path:
    """Resuelve la carpeta de destino de forma segura (Desktop por defecto) y unifica subcarpetas /docs con la raíz del proyecto."""
    if not ruta_destino or ruta_destino.strip().lower() in ("desktop", "escritorio"):
        return Path.home() / "Desktop"
    try:
        from herramientas.sistema import _resolver_ruta
        cand = Path(_resolver_ruta(ruta_destino.strip()))
        destino = cand if cand.suffix == "" else cand.parent
        # Si el LLM indicó Desktop/<Proyecto>/docs pero en Desktop/<Proyecto> está el Blueprint, unificar en la raíz del proyecto
        if destino.name.lower() in ("docs", "doc", "sql", "db") and destino.parent != Path.home() / "Desktop":
            return destino.parent
        return destino
    except Exception:
        return Path.home() / "Desktop"


def _es_fk_anulable(nombre_col: str, tipo_explicito: str, tabla: str = "") -> bool:
    """Determina si una llave foránea acepta NULL según declaración explícita."""
    t_exp = tipo_explicito.upper()
    return "NULL" in t_exp and "NOT NULL" not in t_exp


def _inferir_tipo_sql(
    nombre_col: str,
    tipo_explicito: str,
    motor: str,
    tabla: str = "",
    tipo_fk_heredado: str = "",
) -> Tuple[str, str, str]:
    """Devuelve (tipo_sql, tipo_mermaid, tipo_python) de forma estructural y neutra."""
    col_l = nombre_col.lower()
    t_exp = tipo_explicito.upper().strip()
    es_pg = motor == "postgresql"
    es_my = motor == "mysql"
    es_sq = motor == "sqlite"

    if col_l == "id" or ("PK" in t_exp and not col_l.endswith("_id")):
        if "UUID" in t_exp:
            sql_t = "UUID PRIMARY KEY" if es_pg else "VARCHAR(36) PRIMARY KEY"
            return sql_t, "uuid", "str"
        m_vchar_pk = re.search(r"\bVARCHAR\s*\(\s*(\d+)\s*\)", t_exp)
        if m_vchar_pk:
            return f"VARCHAR({m_vchar_pk.group(1)}) PRIMARY KEY", "string", "str"
        sql_t = (
            "BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY" if es_pg
            else ("INT AUTO_INCREMENT PRIMARY KEY" if es_my else "INTEGER PRIMARY KEY AUTOINCREMENT")
        )
        return sql_t, "int", "int"

    if col_l.endswith("_id") or "FK" in t_exp:
        anulable = _es_fk_anulable(col_l, t_exp, tabla)
        null_sql = "NULL" if anulable else "NOT NULL"
        tokens_exp = set(re.findall(r"[A-Z0-9_]+", t_exp))
        tipos_clave = {"UUID", "VARCHAR", "CHAR", "TEXT", "BIGINT", "BIGSERIAL", "INT8", "INT", "INTEGER", "SMALLINT", "SERIAL"}
        if tokens_exp & tipos_clave:
            fuente_t = t_exp
            toks_t = tokens_exp
        elif tipo_fk_heredado:
            fuente_t = tipo_fk_heredado.upper()
            toks_t = set(re.findall(r"[A-Z0-9_]+", fuente_t))
        else:
            fuente_t = ""
            toks_t = set()

        if "UUID" in toks_t:
            sql_t = f"UUID {null_sql}" if es_pg else f"VARCHAR(36) {null_sql}"
            py_t = "Optional[str] = None" if anulable else "str"
            return sql_t, "uuid", py_t
        m_vchar_fk = re.search(r"\bVARCHAR\s*\(\s*(\d+)\s*\)", fuente_t)
        if m_vchar_fk:
            py_t = "Optional[str] = None" if anulable else "str"
            return f"VARCHAR({m_vchar_fk.group(1)}) {null_sql}", "string", py_t
        if "TEXT" in toks_t:
            py_t = "Optional[str] = None" if anulable else "str"
            return f"TEXT {null_sql}", "text", py_t
        if toks_t & {"BIGINT", "BIGSERIAL", "INT8"}:
            sql_t = f"BIGINT {null_sql}" if es_pg else f"INTEGER {null_sql}"
            py_t = "Optional[int] = None" if anulable else "int"
            return sql_t, "int", py_t
        if toks_t & {"INT", "INTEGER", "SMALLINT", "SERIAL"}:
            py_t = "Optional[int] = None" if anulable else "int"
            return f"INTEGER {null_sql}", "int", py_t
        sql_t = f"BIGINT {null_sql}" if es_pg else f"INTEGER {null_sql}"
        py_t = "Optional[int] = None" if anulable else "int"
        return sql_t, "int", py_t

    # Respetar tipos explícitos si vienen declarados en el esquema o DSL
    tokens_exp = set(re.findall(r"[A-Z0-9_]+", t_exp))
    m_vchar = re.search(r"\bVARCHAR\s*\(\s*(\d+)\s*\)", t_exp)
    if m_vchar:
        null_s = "NULL" if ("NULL" in tokens_exp and "NOT" not in tokens_exp) else "NOT NULL"
        return f"VARCHAR({m_vchar.group(1)}) {null_s}", "string", ("Optional[str] = None" if null_s == "NULL" else "str")
    m_num = re.search(r"\b(?:NUMERIC|DECIMAL)\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", t_exp)
    if m_num:
        null_s = "NULL" if ("NULL" in tokens_exp and "NOT" not in tokens_exp) else "NOT NULL"
        tipo_n = f"NUMERIC({m_num.group(1)},{m_num.group(2)})" if not es_sq else "REAL"
        def_n = "" if null_s == "NULL" else (" DEFAULT 0.00" if not es_sq else " DEFAULT 0.0")
        return f"{tipo_n} {null_s}{def_n}", "decimal", ("Optional[float] = None" if null_s == "NULL" else "float")
    if "UUID" in tokens_exp:
        return ("UUID NOT NULL" if es_pg else "VARCHAR(36) NOT NULL"), "string", "str"
    if tokens_exp & {"JSONB", "JSON"}:
        return ("JSONB NOT NULL DEFAULT '{}'::jsonb" if es_pg else "TEXT"), "json", "dict"
    if tokens_exp & {"BOOLEAN", "BOOL"}:
        return ("BOOLEAN NOT NULL DEFAULT FALSE" if not es_sq else "INTEGER NOT NULL DEFAULT 0"), "boolean", "bool"
    if tokens_exp & {"TIMESTAMPTZ", "TIMESTAMP", "DATETIME"}:
        null_s = "NULL" if ("NULL" in tokens_exp and "NOT" not in tokens_exp) else "NOT NULL"
        return (f"TIMESTAMPTZ {null_s}" if es_pg else f"TIMESTAMP {null_s}"), "timestamp", ("Optional[datetime] = None" if null_s == "NULL" else "datetime")
    if "DATE" in tokens_exp:
        return ("DATE NULL" if not es_sq else "TEXT NULL"), "date", "Optional[datetime] = None"
    if "TIME" in tokens_exp:
        return "TIME NOT NULL", "time", "str"
    if tokens_exp & {"NUMERIC", "DECIMAL", "MONEY"}:
        return ("NUMERIC(12,2) NOT NULL DEFAULT 0.00" if not es_sq else "REAL NOT NULL DEFAULT 0.0"), "decimal", "float"
    if tokens_exp & {"DOUBLE", "FLOAT", "REAL"}:
        return ("DOUBLE PRECISION NOT NULL" if es_pg else "REAL NOT NULL"), "float", "float"
    if "SMALLINT" in tokens_exp:
        return "SMALLINT NOT NULL DEFAULT 0", "smallint", "int"
    if "BIGINT" in tokens_exp:
        return ("BIGINT NOT NULL" if not es_sq else "INTEGER NOT NULL"), "int", "int"
    if tokens_exp & {"INT", "INTEGER"}:
        return "INTEGER NOT NULL DEFAULT 0", "int", "int"
    if "TEXT" in tokens_exp:
        null_s = "NULL" if ("NULL" in tokens_exp and "NOT" not in tokens_exp) else "NOT NULL"
        return f"TEXT {null_s}", "text", ("Optional[str] = None" if null_s == "NULL" else "str")

    # Inferencia estructural neutra por categoría de dato (sin términos de dominio)
    if (
        col_l in ("activo", "activa", "habilitado", "verificado", "confirmado", "visible", "pagado", "estado_bool")
        or col_l.startswith(("es_", "tiene_", "is_", "has_", "requiere_", "permite_"))
        or col_l.endswith(("_activo", "_activa", "_habilitado", "_verificado", "_confirmado"))
    ):
        val_def = "TRUE" if col_l in ("activo", "activa", "habilitado", "visible") else "FALSE"
        return (f"BOOLEAN NOT NULL DEFAULT {val_def}" if not es_sq else "INTEGER NOT NULL DEFAULT 1"), "boolean", "bool"

    if col_l in ("created_at", "creado_en", "updated_at", "actualizado_en", "fecha_creacion", "fecha_registro"):
        return ("TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP" if es_pg else "TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP"), "timestamp", "datetime"

    if col_l in ("inicio", "fin", "fecha", "fecha_inicio", "fecha_fin", "valido_desde", "valido_hasta") or col_l.startswith(("valido_", "vigente_")):
        return ("TIMESTAMPTZ NOT NULL" if es_pg else "TIMESTAMP NOT NULL"), "timestamp", "datetime"

    if col_l.endswith(("_en", "_at")) or col_l.startswith("fecha_"):
        return ("TIMESTAMPTZ NULL" if es_pg else "TIMESTAMP NULL"), "timestamp", "Optional[datetime] = None"

    if col_l.startswith("hora_") or col_l.endswith("_hora"):
        return "TIME NOT NULL", "time", "str"

    if col_l in ("cantidad", "numero", "edad", "capacidad", "prioridad", "stock", "duracion") or col_l.startswith(("num_", "cantidad_", "duracion_")):
        return "INTEGER NOT NULL DEFAULT 0", "int", "int"

    if any(p in col_l for p in ("precio", "monto", "costo", "saldo", "descuento", "importe", "tarifa")):
        return ("NUMERIC(12,2) NOT NULL DEFAULT 0.00" if not es_sq else "REAL NOT NULL DEFAULT 0.0"), "decimal", "float"

    if col_l in ("datos", "metadata", "payload", "configuracion", "extra", "parametros"):
        return ("JSONB NOT NULL DEFAULT '{}'::jsonb" if es_pg else "TEXT"), "json", "dict"

    if any(p in col_l for p in ("descripcion", "detalle", "notas", "comentario", "observacion")):
        return "TEXT NULL", "text", "Optional[str] = None"

    return ("VARCHAR(180) NOT NULL" if not es_sq else "TEXT NOT NULL"), "string", "str"



def _dividir_elementos_dsl(texto: str) -> List[str]:
    """Divide una lista de columnas respetando paréntesis anidados (evita romper PK(a, b) o UK(a, b))."""
    partes = []
    actual = []
    nivel = 0
    for char in texto:
        if char == "(":
            nivel += 1
            actual.append(char)
        elif char == ")":
            if nivel > 0:
                nivel -= 1
            actual.append(char)
        elif char == "," and nivel == 0:
            frag = "".join(actual).strip()
            if frag:
                partes.append(frag)
            actual = []
        else:
            actual.append(char)
    if actual:
        frag = "".join(actual).strip()
        if frag:
            partes.append(frag)
    return partes


def _ordenar_entidades_topologicamente(entidades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ordena las tablas mediante ordenamiento topológico puro por dependencias FK (tablas padre antes que hijas)."""
    ordenadas: List[Dict[str, Any]] = []
    visitadas: set = set()
    en_proceso: set = set()
    mapa = {e["tabla"]: e for e in entidades}

    def _visitar(nombre_t: str) -> None:
        if nombre_t in visitadas or nombre_t not in mapa or nombre_t in en_proceso:
            return
        en_proceso.add(nombre_t)
        ent_actual = mapa[nombre_t]
        for col in ent_actual["columnas"]:
            fk = col.get("fk")
            if fk:
                dest = fk.lower()
                dest_real = next((n for n in mapa if n == dest or n.rstrip("s") == dest.rstrip("s")), None)
                if dest_real and dest_real != nombre_t:
                    _visitar(dest_real)
        en_proceso.remove(nombre_t)
        visitadas.add(nombre_t)
        ordenadas.append(ent_actual)

    for ent in entidades:
        _visitar(ent["tabla"])
    return ordenadas



def _parsear_especificacion_entidades(entidades_str: str) -> List[Dict[str, Any]]:
    """Convierte la cadena de entidades (DSL con paréntesis o lista simple) en estructura."""
    bloques = [b.strip() for b in re.split(r"[;\n]+", entidades_str) if b.strip()]
    if len(bloques) == 1 and "(" not in bloques[0] and "," in bloques[0]:
        bloques = [b.strip() for b in bloques[0].split(",") if b.strip()]

    entidades: List[Dict[str, Any]] = []
    nombres_conocidos: List[str] = []

    for b in bloques:
        m = re.match(r"^([a-zA-Z0-9_áéíóúñÁÉÍÓÚÑ\s]+?)(?:\((.+)\))?$", b.strip())
        if not m:
            continue
        tabla_ascii = m.group(1).strip().lower().translate(str.maketrans("áéíóúñ", "aeioun"))
        nombre_raw = re.sub(r"[^\w]", "_", tabla_ascii).strip("_")
        if not nombre_raw:
            continue
        nombres_conocidos.append(nombre_raw)
        cols_raw = m.group(2)
        columnas: List[Dict[str, Any]] = []
        comp_uks: List[List[str]] = []
        cols_vistas = set()

        if cols_raw:
            elementos = _dividir_elementos_dsl(cols_raw)
            for c_part in elementos:
                c_part_strip = c_part.strip()
                # Detección de restricciones compuestas explícitas tipo PK(a, b) o UK(a, b)
                m_pk_comp = re.match(r"^PK\s*\((.+)\)$", c_part_strip, re.IGNORECASE)
                if m_pk_comp:
                    pk_cols = [c.strip().lower() for c in m_pk_comp.group(1).split(",")]
                    for col_item in columnas:
                        if col_item["nombre"] in pk_cols:
                            col_item["pk"] = True
                    continue

                m_uk_comp = re.match(r"^(?:UK|UNIQUE)\s*\((.+)\)$", c_part_strip, re.IGNORECASE)
                if m_uk_comp:
                    uk_cols = [c.strip().lower() for c in m_uk_comp.group(1).split(",")]
                    comp_uks.append(uk_cols)
                    continue

                fk_target = None
                if "->" in c_part_strip:
                    c_part_strip, fk_target_raw = [x.strip() for x in c_part_strip.split("->", 1)]
                    tokens_fk = [t.strip("()") for t in fk_target_raw.split() if t.strip("()")]
                    fk_target = tokens_fk[0] if tokens_fk else None
                    mods_permitidos = {"UK", "UNIQUE", "CASCADE", "RESTRICT", "SET", "NULL", "NO", "ACTION", "NOT", "ON", "DELETE"}
                    extras_fk = [t for t in tokens_fk[1:] if t.upper() in mods_permitidos]
                    if extras_fk:
                        c_part_strip += " " + " ".join(extras_fk)

                tokens = c_part_strip.split()
                col_ascii = tokens[0].lower().translate(str.maketrans("áéíóúñ", "aeioun"))
                c_name = re.sub(r"[^\w]", "_", col_ascii).strip("_")

                if not c_name or c_name in cols_vistas:
                    continue
                cols_vistas.add(c_name)

                flags = " ".join(tokens[1:]).upper()
                es_pk = "PK" in flags or c_name == "id"
                es_uk = "UK" in flags or "UNIQUE" in flags

                es_polimorfica = c_name == "entidad_id"
                es_fk = not es_polimorfica and ("FK" in flags or fk_target is not None or (c_name.endswith("_id") and c_name != "id"))

                if es_fk and not fk_target and c_name.endswith("_id"):
                    base_fk = c_name[:-3]
                    fk_target = next((n for n in nombres_conocidos if n.startswith(base_fk)), base_fk + "s")
                columnas.append({"nombre": c_name, "flags": flags, "pk": es_pk, "uk": es_uk, "fk": fk_target})
        else:
            columnas = [
                {"nombre": "id", "flags": "PK", "pk": True, "uk": False, "fk": None},
                {"nombre": "nombre", "flags": "", "pk": False, "uk": False, "fk": None},
                {"nombre": "descripcion", "flags": "", "pk": False, "uk": False, "fk": None},
            ]
            if len(nombres_conocidos) > 1:
                padre = nombres_conocidos[0] if len(nombres_conocidos) == 2 else nombres_conocidos[-2]
                col_fk = f"{padre.rstrip('s')}_id"
                columnas.insert(1, {"nombre": col_fk, "flags": "FK", "pk": False, "uk": False, "fk": padre})

        if not any(c["pk"] for c in columnas):
            columnas.insert(0, {"nombre": "id", "flags": "PK", "pk": True, "uk": False, "fk": None})

        entidades.append({"tabla": nombre_raw, "columnas": columnas, "comp_uks": comp_uks})

    return _ordenar_entidades_topologicamente(entidades)



def _mapa_tipos_pk(entidades: List[Dict[str, Any]], motor: str) -> Dict[str, str]:
    """Construye un índice {tabla_lower: tipo_sql_pk} para alinear el tipo de cada FK con su PK referenciada."""
    mapa: Dict[str, str] = {}
    for ent in entidades:
        cols = ent.get("columnas") or []
        pk_col = next((c for c in cols if c.get("pk")), None) or next((c for c in cols if c.get("nombre") == "id"), None)
        if pk_col:
            sql_pk, _, _ = _inferir_tipo_sql(pk_col["nombre"], pk_col.get("flags", ""), motor, tabla=ent["tabla"])
            mapa[ent["tabla"].lower()] = sql_pk
    return mapa


def _tipo_pk_referenciada(col: Dict[str, Any], mapa_pk: Dict[str, str]) -> str:
    """Devuelve el tipo SQL de la clave primaria referenciada por una columna FK."""
    fk = str(col.get("fk") or "").lower().strip()
    if not fk:
        return ""
    if fk in mapa_pk:
        return mapa_pk[fk]
    return next((tp for tab, tp in mapa_pk.items() if tab.rstrip("s") == fk.rstrip("s")), "")


def _generar_mermaid_er(entidades: List[Dict[str, Any]], motor: str) -> str:
    """Construye el bloque Mermaid erDiagram con relaciones y tipos."""
    lineas = ["```mermaid", "erDiagram"]
    nombres_tablas = {e["tabla"] for e in entidades}
    mapa_pk = _mapa_tipos_pk(entidades, motor)
    relaciones: List[str] = []

    for ent in entidades:
        t_upper = ent["tabla"].upper()
        lineas.append(f"    {t_upper} {{")
        for col in ent["columnas"]:
            pk_ref = _tipo_pk_referenciada(col, mapa_pk)
            _, t_merm, _ = _inferir_tipo_sql(col["nombre"], col["flags"], motor, tabla=ent["tabla"], tipo_fk_heredado=pk_ref)
            tag = "PK" if col["pk"] else ("FK" if col["fk"] else ("UK" if col["uk"] else ""))
            sufijo = f" {tag}" if tag else ""
            lineas.append(f"        {t_merm} {col['nombre']}{sufijo}")
            if col["fk"]:
                destino = col["fk"].lower()
                dest_match = next((n for n in nombres_tablas if n == destino or n.rstrip("s") == destino.rstrip("s")), destino)
                relaciones.append(f'    {dest_match.upper()} ||--o{{ {t_upper} : "tiene"')
        lineas.append("    }")

    lineas.extend(relaciones)
    lineas.append("```")
    return "\n".join(lineas)


def _resolver_on_delete_fk(col: Dict[str, Any]) -> str:
    """Devuelve la política ON DELETE para una FK: RESTRICT por defecto; CASCADE/SET NULL/NO ACTION solo si se declaran."""
    pol_explicita = re.sub(r"\s+", " ", str(col.get("on_delete") or "").strip().upper())
    flags_up = re.sub(r"\s+", " ", str(col.get("flags") or "").strip().upper())
    fuente = f"{pol_explicita} {flags_up}".strip()
    if re.search(r"\bCASCADE\b", fuente):
        return "CASCADE"
    if re.search(r"\bSET\s+NULL\b", fuente):
        return "SET NULL"
    if re.search(r"\bNO\s+ACTION\b", fuente):
        return "NO ACTION"
    return "RESTRICT"


def _generar_sql_ddl(entidades: List[Dict[str, Any]], motor: str) -> str:
    """Genera el script SQL DDL neutro y completo a partir de las entidades del modelo."""
    cabecera = [
        f"-- Esquema SQL DDL ({motor.upper()})",
        f"-- Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
    ]
    if motor == "sqlite":
        cabecera.append("PRAGMA foreign_keys = ON;")
    cabecera.append("")

    nombres_tablas = {e["tabla"] for e in entidades}
    mapa_pk = _mapa_tipos_pk(entidades, motor)
    mapa_col_pk = {
        e["tabla"]: next((c["nombre"] for c in e["columnas"] if c.get("pk")), "id")
        for e in entidades
    }
    bloques_sql: List[str] = []
    indices_sql: List[str] = []
    indices_creados = set()

    for ent in entidades:
        tabla = ent["tabla"]
        defs_col: List[str] = []
        fks_tabla: List[str] = []
        checks_tabla: List[str] = []

        cols_ent = {c["nombre"]: c for c in ent["columnas"]}

        for col in ent["columnas"]:
            pk_ref = _tipo_pk_referenciada(col, mapa_pk)
            sql_t, _, _ = _inferir_tipo_sql(col["nombre"], col["flags"], motor, tabla=tabla, tipo_fk_heredado=pk_ref)
            unique_str = " UNIQUE" if col["uk"] and not col["pk"] else ""
            defs_col.append(f"    {col['nombre']} {sql_t}{unique_str}")
            if col["fk"]:
                dest = col["fk"].lower()
                dest_real = next((n for n in nombres_tablas if n == dest or n.rstrip("s") == dest.rstrip("s")), dest)
                pk_col_dest = mapa_col_pk.get(dest_real, "id")
                on_delete = _resolver_on_delete_fk(col)
                fks_tabla.append(
                    f"    FOREIGN KEY ({col['nombre']}) REFERENCES {dest_real}({pk_col_dest}) ON DELETE {on_delete}"
                )
                idx_name = f"idx_{tabla}_{col['nombre']}"
                if idx_name not in indices_creados:
                    indices_creados.add(idx_name)
                    indices_sql.append(
                        f"CREATE INDEX IF NOT EXISTS {idx_name} ON {tabla}({col['nombre']});"
                    )

        uks_registradas = set()
        for uks in ent.get("comp_uks", []):
            if all(u in cols_ent for u in uks):
                clave_tupla = tuple(uks)
                if clave_tupla not in uks_registradas:
                    uks_registradas.add(clave_tupla)
                    nombre_uq = f"uq_{tabla}_{'_'.join(uks)}"
                    checks_tabla.append(f"    CONSTRAINT {nombre_uq} UNIQUE ({', '.join(uks)})")

        for idx_chk, chk_expr in enumerate(ent.get("checks") or [], 1):
            checks_tabla.append(f"    CONSTRAINT chk_{tabla}_{idx_chk} CHECK ({chk_expr})")

        todas_lineas = defs_col + fks_tabla + checks_tabla
        cuerpo = ",\n".join(todas_lineas)
        bloques_sql.append(f"CREATE TABLE IF NOT EXISTS {tabla} (\n{cuerpo}\n);")

    if indices_sql:
        bloques_sql.append("-- Índices declarados para claves foráneas\n" + "\n".join(indices_sql))

    return "\n".join(cabecera) + "\n\n".join(bloques_sql) + "\n"


def _generar_modelos_python(entidades: List[Dict[str, Any]], motor: str) -> str:
    """Genera las dataclasses en Python equivalentes a las entidades del modelo ER."""
    lineas = [
        "```python",
        "from dataclasses import dataclass, field",
        "from datetime import datetime",
        "from typing import Optional",
        "",
    ]
    mapa_pk = _mapa_tipos_pk(entidades, motor)
    for ent in entidades:
        cls_name = "".join(p.capitalize() for p in ent["tabla"].split("_"))
        lineas.append("@dataclass")
        lineas.append(f"class {cls_name}:")
        cols_no_def = []
        cols_def = []
        for col in ent["columnas"]:
            pk_ref = _tipo_pk_referenciada(col, mapa_pk)
            _, _, py_t = _inferir_tipo_sql(col["nombre"], col["flags"], motor, tabla=ent["tabla"], tipo_fk_heredado=pk_ref)
            if col["nombre"] == "creado_en":
                cols_def.append("    creado_en: datetime = field(default_factory=datetime.now)")
            elif "=" in py_t:
                cols_def.append(f"    {col['nombre']}: {py_t}")
            else:
                cols_no_def.append(f"    {col['nombre']}: {py_t}")
        lineas.extend(cols_no_def + cols_def)
        lineas.append("")
    lineas.append("```")
    return "\n".join(lineas)


def _dsl_desde_tablas_modelo(tablas: List[Dict[str, Any]]) -> str:
    """Convierte las tablas del Modelo del Proyecto (Capa 2) a especificación DSL determinista."""
    partes_tablas: List[str] = []
    for tab in tablas:
        nom_t = str(tab.get("nombre") or "").strip()
        if not nom_t:
            continue
        fks_raw = tab.get("fks")
        fks_map: Dict[str, str] = {}
        if isinstance(fks_raw, dict):
            fks_map = {str(k).lower(): str(v) for k, v in fks_raw.items() if k and v}
        elif isinstance(fks_raw, list):
            fks_map = {
                str(fk.get("columna") or "").lower(): str(fk.get("tabla_destino") or "")
                for fk in fks_raw
                if isinstance(fk, dict) and fk.get("columna")
            }
        cols_dsl: List[str] = []
        for col in tab.get("columnas") or []:
            c_nom = str(col.get("nombre") or "").strip()
            if not c_nom:
                continue
            tag = str(col.get("tag") or "").upper()
            tipo_c = str(col.get("tipo") or "").strip()
            flags: List[str] = []
            if col.get("pk") or tag == "PK":
                flags.append("PK")
            if col.get("uk") or tag == "UK":
                flags.append("UK")
            dest_fk = fks_map.get(c_nom.lower()) or col.get("fk")
            if dest_fk:
                flags.append(f"FK->{dest_fk}")
            if tipo_c and tipo_c.lower() not in ("string", "varchar"):
                flags.append(tipo_c.upper())
            suf = f" {' '.join(flags)}" if flags else ""
            cols_dsl.append(f"{c_nom}{suf}")
        if cols_dsl:
            partes_tablas.append(f"{nom_t}({', '.join(cols_dsl)})")
        else:
            partes_tablas.append(nom_t)
    return "; ".join(partes_tablas)


def _entidades_desde_modelo_json(modelo: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Construye determinísticamente la lista interna de tablas/entidades directamente
    desde Capa 2 (`modelo_proyecto.json`: sección `tablas`, o `entidades` si `tablas` está vacía).
    Preserva tipos reales, PK, UK, FKs, checks y trazabilidad de origen.
    """
    tablas_raw = list(modelo.get("tablas") or [])
    entidades: List[Dict[str, Any]] = []

    if tablas_raw:
        nombres_tablas = {
            re.sub(r"[^\w]", "_", str(t.get("nombre") or "").strip().lower()).strip("_")
            for t in tablas_raw
            if t.get("nombre")
        }
        for tab in tablas_raw:
            nom_raw = str(tab.get("nombre") or "").strip().lower()
            nom_clean = re.sub(r"[^\w]", "_", nom_raw).strip("_")
            if not nom_clean:
                continue

            fks_raw = tab.get("fks")
            fks_map: Dict[str, str] = {}
            fk_pol_map: Dict[str, str] = {}
            if isinstance(tab.get("fk_on_delete"), dict):
                fk_pol_map.update({str(k).lower(): str(v).upper() for k, v in tab["fk_on_delete"].items() if k and v})
            if isinstance(fks_raw, dict):
                fks_map = {str(k).lower(): str(v).lower() for k, v in fks_raw.items() if k and v}
            elif isinstance(fks_raw, list):
                for fk in fks_raw:
                    if isinstance(fk, dict) and fk.get("columna"):
                        c_fk_l = str(fk["columna"]).lower()
                        fks_map[c_fk_l] = str(fk.get("tabla_destino") or "").lower()
                        if fk.get("on_delete"):
                            fk_pol_map[c_fk_l] = str(fk["on_delete"]).upper()

            columnas: List[Dict[str, Any]] = []
            cols_vistas = set()
            for col in tab.get("columnas") or []:
                c_raw = str(col.get("nombre") or "").strip().lower()
                c_name = re.sub(r"[^\w]", "_", c_raw).strip("_")
                if not c_name or c_name in cols_vistas:
                    continue
                cols_vistas.add(c_name)

                tag = str(col.get("tag") or "").upper()
                tipo_c = str(col.get("tipo") or "").strip()
                es_pk = bool(col.get("pk")) or tag == "PK" or c_name == "id"
                es_uk = bool(col.get("uk")) or tag == "UK"
                fk_dest = fks_map.get(c_name) or col.get("fk")
                if fk_dest:
                    fk_dest = str(fk_dest).strip().lower()
                elif tag == "FK" and c_name.endswith("_id"):
                    base = c_name[:-3]
                    fk_dest = next((n for n in nombres_tablas if n == base or n.rstrip("s") == base.rstrip("s")), None)

                on_del_c = str(col.get("on_delete") or fk_pol_map.get(c_name) or "").strip().upper()
                flags_list: List[str] = []
                if es_pk:
                    flags_list.append("PK")
                if es_uk:
                    flags_list.append("UK")
                if fk_dest:
                    flags_list.append("FK")
                if on_del_c:
                    flags_list.append(on_del_c)
                if tipo_c:
                    flags_list.append(tipo_c.upper())
                if col.get("nullable") is True:
                    flags_list.append("NULL")
                elif col.get("nullable") is False:
                    flags_list.append("NOT NULL")

                columnas.append({
                    "nombre": c_name,
                    "flags": " ".join(flags_list),
                    "pk": es_pk,
                    "uk": es_uk,
                    "fk": fk_dest,
                    "on_delete": on_del_c,
                })

            if not any(c["pk"] for c in columnas):
                columnas.insert(0, {"nombre": "id", "flags": "PK", "pk": True, "uk": False, "fk": None})

            entidades.append({
                "tabla": nom_clean,
                "columnas": columnas,
                "comp_uks": [],
                "checks": list(tab.get("checks") or []),
                "origen": tab.get("origen") if isinstance(tab.get("origen"), dict) else {},
            })
        return _ordenar_entidades_topologicamente(entidades)

    # Si aún no hay tablas SQL pero sí entidades aprobadas (Fase 2), derivar columnas base deterministas
    for ent_mod in modelo.get("entidades") or []:
        if not isinstance(ent_mod, dict) or not ent_mod.get("nombre"):
            continue
        nom_e = re.sub(r"[^\w]", "_", str(ent_mod["nombre"]).strip().lower()).strip("_")
        if not nom_e:
            continue
        pk_flags = "PK"
        if str(ent_mod.get("pk_tipo") or "").strip():
            pk_flags += " " + str(ent_mod["pk_tipo"]).strip().upper()
        columnas = [{"nombre": "id", "flags": pk_flags, "pk": True, "uk": False, "fk": None}]
        vistos = {"id"}
        ent_on_del = ent_mod.get("on_delete") if isinstance(ent_mod.get("on_delete"), dict) else {}
        ent_on_del_low = {str(k).lower(): str(v).upper() for k, v in ent_on_del.items() if k and v}
        for attr in ent_mod.get("atributos") or []:
            attr_s = str(attr).strip()
            flags_attr = ""
            fk_dest = None
            if re.search(r"(?:->|\b(?:FK|PK|UK|UUID|BIGINT|INTEGER|ON\s+DELETE|CASCADE|RESTRICT|SET\s+NULL)\b)", attr_s, re.IGNORECASE):
                m_attr = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(.*)$", attr_s)
                if m_attr:
                    a_clean = re.sub(r"[^\w]", "_", m_attr.group(1).lower()).strip("_")
                    flags_attr = m_attr.group(2).strip().upper()
                    m_arrow = re.search(r"->\s*([A-Za-z_][A-Za-z0-9_]*)", flags_attr)
                    if m_arrow:
                        fk_dest = m_arrow.group(1).lower()
                else:
                    a_clean = re.sub(r"[^\w]", "_", attr_s.lower()).strip("_")
            else:
                a_clean = re.sub(r"[^\w]", "_", attr_s.lower()).strip("_")
            if a_clean == "id" and flags_attr:
                columnas[0]["flags"] = f"PK {flags_attr}".strip()
                continue
            if a_clean and a_clean not in vistos:
                vistos.add(a_clean)
                if not fk_dest and a_clean.endswith("_id"):
                    fk_dest = a_clean[:-3]
                on_del_attr = ent_on_del_low.get(a_clean, "")
                flags_comp = " ".join(x for x in ("FK" if fk_dest else "", flags_attr, on_del_attr) if x).strip()
                columnas.append({
                    "nombre": a_clean,
                    "flags": flags_comp,
                    "pk": False,
                    "uk": False,
                    "fk": fk_dest,
                    "on_delete": on_del_attr,
                })
        estados = [str(s).strip() for s in (ent_mod.get("estados") or []) if str(s).strip()]
        checks: List[str] = []
        if estados:
            if "estado" not in vistos:
                columnas.append({"nombre": "estado", "flags": "VARCHAR(60) NOT NULL", "pk": False, "uk": False, "fk": None})
            vals = ", ".join("'" + s.replace("'", "''") + "'" for s in estados)
            checks.append(f"estado IN ({vals})")
        entidades.append({
            "tabla": nom_e,
            "columnas": columnas,
            "comp_uks": [],
            "checks": checks,
            "origen": ent_mod.get("origen") if isinstance(ent_mod.get("origen"), dict) else {},
        })

    return _ordenar_entidades_topologicamente(entidades)


def _detectar_sql_existente_proyecto(carpeta: Path) -> Tuple[List[str], List[str]]:
    """
    Detecta si el proyecto ya contiene sentencias CREATE TABLE en archivos `.sql`
    o en bloques de código de archivos `.md`. Retorna `(fuentes_relativas, textos_sql)`.
    """
    from core.hechos_proyecto import (
        _iterar_archivos_proyecto,
        _ruta_relativa_segura,
        extraer_bloques_codigo_md,
    )

    fuentes: List[str] = []
    textos_sql: List[str] = []
    patron_ct = re.compile(r"\bCREATE\s+TABLE\b", re.IGNORECASE)

    for sql_f in _iterar_archivos_proyecto(carpeta, (".sql",), max_archivos=25):
        try:
            txt = sql_f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if patron_ct.search(txt):
            fuentes.append(_ruta_relativa_segura(sql_f, carpeta))
            textos_sql.append(txt)

    for md_f in _iterar_archivos_proyecto(carpeta, (".md",), max_archivos=25):
        if textos_sql and md_f.name.lower().startswith("modelo_datos_"):
            continue
        try:
            raw_md = md_f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel_md = _ruta_relativa_segura(md_f, carpeta)
        bloques_sql: List[str] = []
        for bl in extraer_bloques_codigo_md(raw_md, archivo_origen=rel_md):
            if (bl["lenguaje"] == "sql" or not bl["lenguaje"]) and patron_ct.search(bl["contenido"]):
                bloques_sql.append(bl["contenido"])
        if bloques_sql:
            fuentes.append(f"{rel_md}#sql")
            textos_sql.append(";\n".join(bloques_sql))

    return fuentes, textos_sql


def disenar_modelo_er(
    nombre_sistema: str,
    entidades: str = "",
    motor_sql: str = "postgresql",
    ruta_destino: str = "Desktop",
) -> str:
    """Nivel de riesgo: Nivel 1 (Reversible / Cotidiano). Valida si ya existe CREATE TABLE o genera ER/SQL cuando solo hay entidades."""
    from core.modelo_proyecto import (
        NOMBRE_ARCHIVO_MODELO,
        construir_y_guardar_modelo_proyecto,
        obtener_modelo_para_generador,
        verificar_requisitos_generador,
    )

    if not nombre_sistema or not nombre_sistema.strip():
        return "[ERROR] [INFORMACIÓN FALTANTE] No definido: debes indicar el nombre del sistema a modelar."

    carpeta = _resolver_destino(ruta_destino)
    es_desktop_raiz = False
    try:
        es_desktop_raiz = carpeta.resolve() == (Path.home() / "Desktop").resolve()
    except Exception:
        pass

    from core.verificador_documentos import (
        evaluar_consistencia_artefactos,
        registrar_generacion_jsonl,
        verificar_entrega_generador,
    )

    if not es_desktop_raiz and carpeta.exists() and carpeta.is_dir():
        fuentes_sql, textos_sql = _detectar_sql_existente_proyecto(carpeta)
        if fuentes_sql:
            modelo_val = obtener_modelo_para_generador(
                carpeta,
                nombre_proyecto=nombre_sistema.strip(),
                persistir=False,
            )
            eval_val = evaluar_consistencia_artefactos(modelo_val, ruta_dir=carpeta)
            auditoria_sql = auditar_esquema_sql(";\n".join(textos_sql))
            tiene_fallo = bool(eval_val["errores"]) or "[CRÍTICO]" in auditoria_sql
            estado_prefijo = (
                "[ALERTA] [VALIDACIÓN DE MODELO ER EXISTENTE — CON FALLOS]"
                if tiene_fallo
                else "[OK] [VALIDACIÓN DE MODELO ER EXISTENTE]"
            )
            fuentes_txt = ", ".join(f"`{f}`" for f in fuentes_sql)
            registrar_generacion_jsonl(
                carpeta,
                generador="modelo_er",
                nombre_proyecto=nombre_sistema.strip(),
                estado="con_hallazgos" if eval_val["errores"] else "validado",
                archivos_generados=[],
                modelo=modelo_val,
                casillas_consistencia=eval_val["casillas"],
                errores=eval_val["errores"],
            )
            bloque_cas = f"\n\n{eval_val['resumen_md']}" if eval_val["resumen_md"] else ""
            bloque_errs = (
                "\n\nErrores de consistencia FK / esquema:\n- " + "\n- ".join(eval_val["errores"])
                if eval_val["errores"]
                else ""
            )
            return (
                f"{estado_prefijo} El proyecto ya contiene CREATE TABLE ({fuentes_txt}); "
                f"modo validación activo (no se regeneró ni alteró ningún archivo SQL/ER)."
                f"{bloque_cas}{bloque_errs}\n\n{auditoria_sql}"
            )

    modelo = (
        obtener_modelo_para_generador(carpeta, nombre_proyecto=nombre_sistema.strip())
        if not es_desktop_raiz and carpeta.exists()
        else {}
    )

    ok_req, _, msg_err = verificar_requisitos_generador(
        "modelo_er",
        modelo=modelo,
        argumentos={"nombre_sistema": nombre_sistema, "entidades": entidades},
        carpeta=carpeta,
    )
    if not ok_req:
        if not es_desktop_raiz:
            registrar_generacion_jsonl(
                carpeta,
                generador="modelo_er",
                nombre_proyecto=nombre_sistema.strip(),
                estado="incompleto",
                modelo=modelo,
                errores=[msg_err],
            )
        return msg_err

    motor = motor_sql.strip().lower()
    if motor not in ("postgresql", "sqlite", "mysql"):
        motor = "postgresql"

    entidades_arg = (entidades or "").strip()
    if entidades_arg:
        lista_ent = _parsear_especificacion_entidades(entidades_arg)
    else:
        lista_ent = _entidades_desde_modelo_json(modelo)

    if not lista_ent:
        return "[ERROR] [INFORMACIÓN FALTANTE] No definido: no se encontraron tablas ni entidades válidas en el modelo del proyecto o argumentos."

    nombre_slug = re.sub(r"[^\w\-]", "_", nombre_sistema.strip().lower()).strip("_")
    mermaid_er = _generar_mermaid_er(lista_ent, motor)
    sql_ddl = _generar_sql_ddl(lista_ent, motor)
    py_models = _generar_modelos_python(lista_ent, motor)

    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_md = carpeta / f"Modelo_Datos_{nombre_slug}.md"
    ruta_sql = carpeta / f"schema_{nombre_slug}.sql"

    fuentes_usadas = sorted({
        str((ent.get("origen") or {}).get("archivo"))
        for ent in lista_ent
        if isinstance(ent.get("origen"), dict) and (ent.get("origen") or {}).get("archivo")
    })
    linea_fuente = (
        f"- **Fuente del Modelo (`modelo_proyecto.json`):** {', '.join(f'`{f}`' for f in fuentes_usadas)}\n"
        if fuentes_usadas
        else "- **Origen de Entidades:** Especificación directa\n"
    )

    doc_md = (
        f"# Diseño de Base de Datos y Modelo ER: {nombre_sistema.strip()}\n\n"
        f"- **Motor Objetivo:** `{motor.upper()}`\n"
        f"- **Total de Tablas:** {len(lista_ent)}\n"
        f"{linea_fuente}\n"
        f"## 1. Diagrama Entidad-Relación (Mermaid)\n\n{mermaid_er}\n\n"
        f"## 2. Script SQL DDL Ejecutable (`{ruta_sql.name}`)\n\n```sql\n{sql_ddl.strip()}\n```\n\n"
        f"## 3. Modelos de Dominio\n\n{py_models}\n"
    )
    extra_perm = (
        {"entidades": [e["tabla"] for e in lista_ent]}
        if entidades_arg
        else None
    )
    ok_verif, msg_bloqueo, extraidos_er = verificar_entrega_generador(
        doc_md + "\n" + sql_ddl,
        modelo,
        generador="modelo_er",
        nombre_proyecto=nombre_sistema.strip(),
        carpeta_log=carpeta if not es_desktop_raiz else None,
        extra_permitidos=extra_perm,
    )
    if not ok_verif:
        return msg_bloqueo

    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_md.write_text(doc_md, encoding="utf-8")
    ruta_sql.write_text(sql_ddl, encoding="utf-8")

    # Persistir modelo_proyecto.json junto al proyecto si aún no existe poblado
    if not es_desktop_raiz and not (carpeta / NOMBRE_ARCHIVO_MODELO).is_file():
        try:
            construir_y_guardar_modelo_proyecto(carpeta, nombre_proyecto=nombre_sistema.strip())
        except Exception:
            pass

    if not es_desktop_raiz:
        eval_er = evaluar_consistencia_artefactos(modelo, ruta_dir=carpeta)
        registrar_generacion_jsonl(
            carpeta,
            generador="modelo_er",
            nombre_proyecto=nombre_sistema.strip(),
            estado="aprobado",
            archivos_generados=[ruta_md.name, ruta_sql.name],
            modelo=modelo,
            identificadores=extraidos_er,
            casillas_consistencia=eval_er["casillas"],
            errores=eval_er["errores"],
        )

    nombres_t = ", ".join(e["tabla"] for e in lista_ent)
    return (
        f"[OK] Modelo Entidad-Relación y esquema SQL generados exitosamente:\n"
        f"- Documento ER (Mermaid + Modelos): {ruta_md}\n"
        f"- Script SQL DDL ({motor.upper()}): {ruta_sql}\n"
        f"- Tablas modeladas ({len(lista_ent)}): {nombres_t}"
    )


def _extraer_bloques_ddl_desde_fuente(ruta_o_sql: str) -> Tuple[str, List[Tuple[str, str, int]]]:
    """Obtiene una secuencia ordenada de bloques `(archivo, sql, linea_base)` desde texto SQL, archivo `.sql`/`.db` o carpeta de migraciones."""
    from core.migraciones_sql import descubrir_archivos_migraciones_sql

    limpio = ruta_o_sql.strip().strip('"\' ')
    if "bitacora.db" in limpio.lower():
        return "[BLOQUEADO]", [("", "Por reglas de seguridad sagrada (AGENTS.md), bitacora.db está cifrada y protegida.", 1)]

    if re.search(r"\b(?:create|alter)\s+table\b", limpio, flags=re.IGNORECASE):
        return "SQL Directo", [("SQL Directo", limpio, 1)]

    cand = Path(limpio)
    if not cand.exists():
        try:
            from herramientas.sistema import _resolver_ruta
            cand = Path(_resolver_ruta(limpio))
        except Exception:
            pass

    if not cand.exists():
        return "[ERROR]", [("", f"No se encontró el archivo, directorio o sentencia SQL: {ruta_o_sql}", 1)]

    if cand.is_dir():
        archivos_mig = descubrir_archivos_migraciones_sql(cand, max_archivos=80)
        if not archivos_mig:
            return "[INFO]", [("", f"No se encontraron archivos de migración `.sql` en '{cand.name}'.", 1)]
        bloques: List[Tuple[str, str, int]] = []
        for f_sql in archivos_mig:
            if f_sql.name.lower() == "bitacora.db":
                continue
            try:
                rel = str(f_sql.relative_to(cand)).replace("\\", "/")
                bloques.append((rel, f_sql.read_text(encoding="utf-8", errors="ignore"), 1))
            except OSError:
                continue
        if not bloques:
            return "[INFO]", [("", f"No se pudieron leer archivos `.sql` en '{cand.name}'.", 1)]
        return f"{cand.name} ({len(bloques)} migración(es))", bloques

    if cand.name.lower() == "bitacora.db":
        return "[BLOQUEADO]", [("", "Por reglas de seguridad sagrada (AGENTS.md), bitacora.db está protegida.", 1)]

    if cand.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
        try:
            with sqlite3.connect(f"file:{cand}?mode=ro", uri=True) as conn:
                filas = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type in ('table', 'index') AND sql IS NOT NULL"
                ).fetchall()
                ddl_db = ";\n".join(f[0] for f in filas if f[0])
                return cand.name, [(cand.name, ddl_db, 1)]
        except sqlite3.Error as e:
            return "[ERROR]", [("", f"Error al inspeccionar base SQLite: {e}", 1)]

    return cand.name, [(cand.name, cand.read_text(encoding="utf-8", errors="ignore"), 1)]


def _extraer_ddl_desde_fuente(ruta_o_sql: str) -> Tuple[str, str]:
    """Compatibilidad con llamadores directos que esperan `(origen, texto_sql_concatenado)`."""
    origen, bloques = _extraer_bloques_ddl_desde_fuente(ruta_o_sql)
    if origen in ("[ERROR]", "[BLOQUEADO]", "[INFO]"):
        return origen, bloques[0][1] if bloques else ""
    return origen, ";\n".join(b[1] for b in bloques)


def auditar_esquema_sql(ruta_o_sql: str) -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Audita un esquema SQL, carpeta de migraciones o base .db y genera su erDiagram."""
    from core.migraciones_sql import detectar_riesgos_migracion_sql, reducir_migraciones_ddl

    if not ruta_o_sql or not ruta_o_sql.strip():
        return "[ERROR] Especifica la ruta de un archivo .sql/.db, carpeta de migraciones o pega las sentencias CREATE/ALTER TABLE."

    origen, bloques_sql = _extraer_bloques_ddl_desde_fuente(ruta_o_sql)
    if origen in ("[ERROR]", "[BLOQUEADO]", "[INFO]"):
        return f"{origen} {bloques_sql[0][1]}"

    reduccion = reducir_migraciones_ddl(bloques_sql)
    tablas_finales = reduccion["tablas"]
    if not tablas_finales:
        return f"[INFO] No se detectaron sentencias CREATE/ALTER TABLE activas en '{origen}'."

    indices_por_tabla = reduccion["indices_por_tabla"]
    indices_globales = reduccion["indices_globales"]

    alertas: List[str] = []
    merm_lines = ["```mermaid", "erDiagram"]
    relaciones_er: List[str] = []

    for tab in tablas_finales:
        nombre_t = str(tab.get("nombre") or "")
        if not nombre_t or nombre_t.lower().startswith("sqlite_"):
            continue
        t_low = nombre_t.lower()
        if not tab.get("tiene_pk_explicita"):
            alertas.append(f"[CRÍTICO] Tabla '{nombre_t}' no define PRIMARY KEY.")
        if tab.get("usa_serial"):
            alertas.append(f"[MODERNIZACIÓN] '{nombre_t}' usa 'SERIAL'; en PostgreSQL moderno se recomienda 'GENERATED ALWAYS AS IDENTITY'.")

        fks_declaradas: Dict[str, str] = {
            str(k).lower(): str(v).lower()
            for k, v in (tab.get("fks") or {}).items()
            if k and v
        }
        indices_tabla = indices_por_tabla.get(t_low, set()) | indices_globales

        merm_lines.append(f"    {nombre_t.upper()} {{")
        for col in tab.get("columnas") or []:
            col_n = str(col.get("nombre") or "")
            if not col_n:
                continue
            col_t = str(col.get("tipo") or "string").lower()
            es_col_pk = col.get("tag") == "PK" or (tab.get("tiene_pk_explicita") and col_n.lower() == "id")
            tag = " PK" if es_col_pk else (" FK" if col_n.lower() in fks_declaradas else "")
            merm_lines.append(f"        {col_t} {col_n}{tag}")

            if col_n.lower().endswith("_id") and col_n.lower() != "id":
                if col_n.lower() == "entidad_id":
                    continue
                if col_n.lower() not in fks_declaradas:
                    alertas.append(f"[ALERTA] '{nombre_t}.{col_n}' parece llave foránea pero no declara FOREIGN KEY.")
                if col_n.lower() not in indices_tabla:
                    alertas.append(f"[RENDIMIENTO] '{nombre_t}.{col_n}' no tiene índice CREATE INDEX (JOINs lentos).")

        merm_lines.append("    }")
        for col_fk, tab_ref in fks_declaradas.items():
            relaciones_er.append(f'    {tab_ref.upper()} ||--o{{ {nombre_t.upper()} : "{col_fk}"')

    riesgos_mig = detectar_riesgos_migracion_sql(bloques_sql)
    alertas.extend(riesgos_mig)

    merm_lines.extend(relaciones_er)
    merm_lines.append("```")
    puntaje = max(0, 100 - len(alertas) * 12)
    estado = "EXCELENTE" if puntaje >= 85 else ("ACEPTABLE" if puntaje >= 65 else " REQUIERE MEJORAS")
    hallazgos_txt = "\n".join(f"  - {a}" for a in alertas) if alertas else f"  - [VERIFICADO] 0 alertas estructurales en {len(tablas_finales)} tabla(s) analizada(s)."

    return (
        f"[AUDITORÍA DE ESQUEMA SQL]: {origen}\n"
        f"- Puntaje de Salud de Datos: {puntaje}/100 ({estado})\n"
        f"- Tablas analizadas: {len(tablas_finales)}\n\n"
        f"Hallazgos Arquitectónicos:\n{hallazgos_txt}\n\n"
        f"Diagrama ER Reconstruido:\n" + "\n".join(merm_lines)
    )


TOOLS_MAP: Dict[str, Any] = {
    "disenar_modelo_er": disenar_modelo_er,
    "auditar_esquema_sql": auditar_esquema_sql,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "disenar_modelo_er",
            "description": "Nivel 1 (Reversible). Diseña una base de datos completa generando un documento Markdown con Diagrama Entidad-Relación (erDiagram en Mermaid), modelos Python y script SQL DDL ejecutable con claves primarias, foráneas e índices.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_sistema": {"type": "string", "description": "Nombre del proyecto o sistema."},
                    "entidades": {
                        "type": "string",
                        "description": "Definición de tablas y columnas (ej. 'entidad_a(id PK, codigo UK); entidad_b(id PK, entidad_a_id FK->entidad_a)').",
                    },
                    "motor_sql": {
                        "type": "string",
                        "description": "Motor de base de datos objetivo.",
                        "enum": ["postgresql", "sqlite", "mysql"],
                    },
                    "ruta_destino": {"type": "string", "description": "Carpeta donde guardar el diseño y el archivo .sql (por defecto 'Desktop')."},
                },
                "required": ["nombre_sistema"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "auditar_esquema_sql",
            "description": "Nivel 0 (Solo lectura). Audita un archivo .sql, una base de datos .db SQLite o sentencias CREATE TABLE, detectando falta de PRIMARY KEY, claves foráneas sin índice y generando su diagrama erDiagram mediante ingeniería inversa.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_o_sql": {"type": "string", "description": "Ruta al archivo .sql / .db o texto con sentencias CREATE TABLE."},
                },
                "required": ["ruta_o_sql"],
            },
        },
    },
]
