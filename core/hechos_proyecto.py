"""
core/hechos_proyecto.py — Motor Universal de Extracción de Evidencia y Trazabilidad de Artefactos.

Extrae de forma determinista hechos verificables del proyecto desde:
1. Manifiestos sueltos (package.json, tsconfig.json, pom.xml, build.gradle, *.csproj,
   pyproject.toml, requirements.txt, pubspec.yaml, composer.json, go.mod, Cargo.toml).
2. Esquemas de datos en archivos sueltos (*.sql, *.prisma, @Entity) Y en bloques de código
   fenced (```sql ... ``` y ```mermaid erDiagram ... ```) dentro de archivos *.md.
3. Contratos de API OpenAPI/Swagger en archivos sueltos (*.json, *.yaml, *.yml) Y en bloques
   de código fenced (```json / ```yaml / ```yml / ```openapi) o tablas de endpoints dentro de *.md.
4. Estado de diseño y reglas de negocio (estado_diseno.json y secciones de reglas en *.md).

Cada hecho extraído registra su origen exacto: {"archivo": <ruta_relativa>, "linea": <linea_1_based>}.
"""
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from herramientas.modelador_datos import _dividir_elementos_dsl

_RUTA_MANIFIESTOS = Path(__file__).resolve().parent / "manifiestos_stack.json"


def _cargar_reglas_manifiestos() -> Dict[str, Any]:
    """Carga las reglas declarativas de manifiestos desde core/manifiestos_stack.json."""
    try:
        return json.loads(_RUTA_MANIFIESTOS.read_text(encoding="utf-8"))
    except Exception:
        return {}


_REGLAS_MANIF = _cargar_reglas_manifiestos()
_DIRS_EXCLUIDOS: Set[str] = set(_REGLAS_MANIF.get("dirs_excluidos") or [".git", "dist", "build"])
_CARPETAS_NO_SON_TABLAS: Set[str] = set(_REGLAS_MANIF.get("carpetas_no_entidad") or ["src", "lib", "api", "ui"])
_TOKENS_NO_ENTIDAD: Tuple[str, ...] = tuple(_REGLAS_MANIF.get("tokens_no_entidad") or ["panel", "router"])

_METODOS_HTTP_VALIDOS = ("get", "post", "put", "patch", "delete", "options", "head")


def _limpiar_version(ver_raw: str) -> str:
    """Extrae el número mayor o mayor.menor limpio de un rango semver (^16.2.10 -> 16)."""
    m = re.search(r"(\d+)(?:\.(\d+))?", str(ver_raw or ""))
    if not m:
        return ""
    mayor = m.group(1)
    menor = m.group(2)
    return mayor if mayor != "0" or not menor else f"{mayor}.{menor}"


def _ruta_relativa_segura(archivo: Path, carpeta_raiz: Optional[Path]) -> str:
    """Devuelve la ruta relativa con barras '/' respecto a la raíz del proyecto."""
    if carpeta_raiz is not None:
        try:
            return str(archivo.resolve().relative_to(carpeta_raiz.resolve())).replace("\\", "/")
        except Exception:
            pass
    return archivo.name


def _calcular_linea(texto: str, offset_char: int, linea_base: int = 1) -> int:
    """Calcula el número de línea (1-based) dado un desplazamiento de carácter y una línea base."""
    if offset_char <= 0:
        return max(1, int(linea_base))
    return max(1, int(linea_base) + texto[:offset_char].count("\n"))


def _buscar_linea_patron(texto: str, patron: str, linea_base: int = 1) -> int:
    """Busca la primera aparición de un patrón regex y devuelve su línea 1-based."""
    m = re.search(patron, texto, flags=re.IGNORECASE | re.MULTILINE)
    if not m:
        return max(1, int(linea_base))
    return _calcular_linea(texto, m.start(), linea_base)


def _iterar_archivos_proyecto(carpeta: Path, extensiones: Tuple[str, ...], max_archivos: int = 40) -> List[Path]:
    """Recorre archivos del proyecto en orden determinista ignorando carpetas de dependencias o compilación."""
    encontrados: List[Path] = []
    if not carpeta or not carpeta.is_dir():
        return encontrados
    try:
        candidatos = sorted(carpeta.rglob("*"), key=lambda x: str(x).lower())
        for p in candidatos:
            if len(encontrados) >= max_archivos:
                break
            if any(part in _DIRS_EXCLUIDOS for part in p.parts):
                continue
            if p.is_file() and p.suffix.lower() in extensiones:
                encontrados.append(p)
    except OSError:
        pass
    return encontrados


def extraer_bloques_codigo_md(
    md_text: str,
    archivo_origen: str = "documento.md",
) -> List[Dict[str, Any]]:
    """
    Extrae todos los bloques de código fenced (```lang ... ```) de un archivo Markdown,
    registrando el lenguaje declarado, el contenido, el archivo de origen y la línea exacta (1-based)
    donde inicia el contenido del bloque.
    """
    bloques: List[Dict[str, Any]] = []
    if not md_text:
        return bloques

    patron_bloque = re.compile(
        r"^[ \t]*`{3,}([a-zA-Z0-9_\-]*)[ \t]*\r?\n([\s\S]*?)^[ \t]*`{3,}[ \t]*$",
        flags=re.MULTILINE,
    )
    for m in patron_bloque.finditer(md_text):
        lang = (m.group(1) or "").strip().lower()
        contenido = m.group(2)
        linea_apertura = _calcular_linea(md_text, m.start(), 1)
        linea_contenido = linea_apertura + 1
        bloques.append({
            "lenguaje": lang,
            "contenido": contenido,
            "archivo": archivo_origen,
            "linea_inicio": linea_contenido,
        })
    return bloques


def extraer_tablas_desde_texto_sql(
    sql_text: str,
    archivo_origen: str = "inline_sql",
    linea_base: int = 1,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Extrae tablas reales (CREATE TABLE [IF NOT EXISTS] [schema.]tabla), columnas (incluyendo
    ALTER TABLE ... ADD COLUMN), llaves primarias/foráneas (inline REFERENCES y FOREIGN KEY),
    restricciones CHECK y roles declarados en CHECK (role IN (...)).
    Registra en cada tabla y columna su origen exacto: {"archivo": archivo_origen, "linea": N}.
    """
    from core.migraciones_sql import (
        _enmascarar_punto_y_coma_en_literales,
        _limpiar_comentarios_preservando_lineas,
    )

    tablas_map: Dict[str, Dict[str, Any]] = {}
    roles_detectados: List[str] = []
    sql_limpio = _limpiar_comentarios_preservando_lineas(sql_text)
    sql_masked = _enmascarar_punto_y_coma_en_literales(sql_limpio)

    # 1. Roles desde CHECK (role/rol/tipo_usuario IN ('a', 'b', ...))
    for m_check in re.finditer(
        r"\b(?:role|rol|tipo_usuario)\b[^;\n]*?\bIN\s*\(([^)]+)\)",
        sql_masked,
        flags=re.IGNORECASE,
    ):
        for r_tok in re.findall(r"'([^']+)'", m_check.group(1).replace("\x1f", ";")):
            r_clean = r_tok.strip()
            if r_clean and r_clean not in roles_detectados:
                roles_detectados.append(r_clean)

    # 2. Sentencias CREATE TABLE (soporta public.profiles, `tabla`, "tabla", [dbo].[tabla])
    patron_create = re.compile(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
        r"(?:[`\"'\[]?\w+[`\"'\]]?\s*\.\s*)?[`\"'\[]?(\w+)[`\"'\]]?\s*\((.*?)\)\s*;",
        flags=re.IGNORECASE | re.DOTALL,
    )
    texto_con_punto_y_coma = sql_masked + ";"
    for m_tab in patron_create.finditer(texto_con_punto_y_coma):
        nombre_t = m_tab.group(1).strip()
        if nombre_t.lower().startswith("sqlite_"):
            continue
        linea_tabla = _calcular_linea(texto_con_punto_y_coma, m_tab.start(), linea_base)
        linea_cuerpo_base = _calcular_linea(texto_con_punto_y_coma, m_tab.start(2), linea_base)
        cuerpo = m_tab.group(2).replace("\x1f", ";")
        cuerpo_sin_comentarios = cuerpo

        fks_tabla: Dict[str, str] = {}
        fk_col_destinos: Dict[str, str] = {}
        fk_on_delete: Dict[str, str] = {}
        for m_fk in re.finditer(
            r"FOREIGN\s+KEY\s*\(\s*[`\"'\[]?(\w+)[`\"'\]]?\s*\)\s*REFERENCES\s+(?:[`\"'\[]?\w+[`\"'\]]?\.)?[`\"'\[]?(\w+)[`\"'\]]?(?:\s*\(\s*[`\"'\[]?(\w+)[`\"'\]]?\s*\))?(?:\s+ON\s+DELETE\s+(CASCADE|RESTRICT|SET\s+NULL|NO\s+ACTION))?",
            cuerpo_sin_comentarios,
            flags=re.IGNORECASE,
        ):
            col_fk_l = m_fk.group(1).lower()
            fks_tabla[col_fk_l] = m_fk.group(2).lower()
            if m_fk.group(3):
                fk_col_destinos[col_fk_l] = m_fk.group(3).lower()
            if m_fk.group(4):
                fk_on_delete[col_fk_l] = re.sub(r"\s+", " ", m_fk.group(4).strip().upper())

        checks_tabla: List[str] = []
        for m_chk in re.finditer(r"CHECK\s*\(((?:[^()]+|\([^()]*\))+)\)", cuerpo_sin_comentarios, flags=re.IGNORECASE):
            chk_expr = re.sub(r"\s+", " ", m_chk.group(1).strip())
            if chk_expr and chk_expr not in checks_tabla:
                checks_tabla.append(chk_expr)

        pks_compuestas: Set[str] = set()
        for m_pkc in re.finditer(r"PRIMARY\s+KEY\s*\(([^)]+)\)", cuerpo_sin_comentarios, flags=re.IGNORECASE):
            for tok_pk in m_pkc.group(1).split(","):
                limpio_pk = tok_pk.strip().strip("`\"'[]").lower()
                if limpio_pk:
                    pks_compuestas.add(limpio_pk)

        columnas: List[Dict[str, Any]] = []
        for elem in _dividir_elementos_dsl(cuerpo_sin_comentarios):
            linea = elem.strip()
            if not linea:
                continue
            if re.match(r"^(?:PRIMARY|FOREIGN|UNIQUE|CONSTRAINT|CHECK|EXCLUDE)\b", linea, re.IGNORECASE):
                continue
            partes = linea.split()
            if len(partes) < 2:
                continue
            col_nombre = partes[0].strip("`\"'[]")
            if not re.match(r"^[A-Za-z_]\w*$", col_nombre):
                continue
            col_tipo = re.sub(r"\(.*?\)", "", partes[1]).lower().strip(",")
            if col_tipo in ("timestamp", "timestamptz"):
                col_tipo = "timestamptz"
            elif col_tipo in ("character", "varchar", "text"):
                col_tipo = "string"
            elif col_tipo in ("int", "integer", "smallint", "serial"):
                col_tipo = "int"
            elif col_tipo == "bigserial":
                col_tipo = "bigint"

            linea_low = linea.lower()
            es_pk = "primary key" in linea_low or col_nombre.lower() in ("id", "key") or col_nombre.lower() in pks_compuestas
            es_uk = "unique" in linea_low

            m_inline_ref = re.search(
                r"REFERENCES\s+(?:[`\"'\[]?(\w+)[`\"'\]]?\.)?[`\"'\[]?(\w+)[`\"'\]]?(?:\s*\(\s*[`\"'\[]?(\w+)[`\"'\]]?\s*\))?(?:\s+ON\s+DELETE\s+(CASCADE|RESTRICT|SET\s+NULL|NO\s+ACTION))?",
                linea,
                flags=re.IGNORECASE,
            )
            if m_inline_ref:
                esquema_ref = (m_inline_ref.group(1) or "").lower()
                tabla_ref = m_inline_ref.group(2).lower()
                if esquema_ref != "auth" or not es_pk:
                    fks_tabla[col_nombre.lower()] = tabla_ref
                    if m_inline_ref.group(3):
                        fk_col_destinos[col_nombre.lower()] = m_inline_ref.group(3).lower()
                    if m_inline_ref.group(4):
                        fk_on_delete[col_nombre.lower()] = re.sub(r"\s+", " ", m_inline_ref.group(4).strip().upper())

            tag = "PK" if es_pk else ("FK" if col_nombre.lower() in fks_tabla else ("UK" if es_uk else ""))
            linea_col = _buscar_linea_patron(
                cuerpo,
                rf"^[ \t]*[`\"'\[]?{re.escape(col_nombre)}[`\"'\]]?\b",
                linea_cuerpo_base,
            )
            col_item: Dict[str, Any] = {
                "nombre": col_nombre,
                "tipo": col_tipo,
                "tag": tag,
                "origen": {"archivo": archivo_origen, "linea": linea_col},
            }
            if col_nombre.lower() in fk_on_delete:
                col_item["on_delete"] = fk_on_delete[col_nombre.lower()]
            columnas.append(col_item)

        tablas_map[nombre_t.lower()] = {
            "nombre": nombre_t,
            "columnas": columnas,
            "fks": fks_tabla,
            "fk_col_destinos": fk_col_destinos,
            "fk_on_delete": fk_on_delete,
            "checks": checks_tabla,
            "origen": {"archivo": archivo_origen, "linea": linea_tabla},
        }

    # 3. Capturar ALTER TABLE [schema.]tabla ADD COLUMN [IF NOT EXISTS] col tipo
    for m_alt in re.finditer(
        r"ALTER\s+TABLE\s+(?:ONLY\s+)?(?:[`\"'\[]?\w+[`\"'\]]?\.)?[`\"'\[]?(\w+)[`\"'\]]?\s+(.*?);",
        sql_masked,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        t_raw = m_alt.group(1).strip()
        t_key = t_raw.lower()
        linea_alt = _calcular_linea(sql_masked, m_alt.start(), linea_base)
        if t_key not in tablas_map:
            tablas_map[t_key] = {
                "nombre": t_raw,
                "columnas": [],
                "fks": {},
                "checks": [],
                "origen": {"archivo": archivo_origen, "linea": linea_alt},
            }
        cols_existentes = {c["nombre"].lower() for c in tablas_map[t_key]["columnas"]}
        for m_add in re.finditer(
            r"ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"'\[]?(\w+)[`\"'\]]?\s+([A-Za-z0-9_]+)",
            m_alt.group(2).replace("\x1f", ";"),
            flags=re.IGNORECASE,
        ):
            c_nom = m_add.group(1)
            c_tip = m_add.group(2).lower()
            if c_nom.lower() not in cols_existentes:
                tablas_map[t_key]["columnas"].append({
                    "nombre": c_nom,
                    "tipo": "timestamptz" if c_tip == "timestamp" else ("string" if c_tip == "text" else c_tip),
                    "tag": "",
                    "origen": {"archivo": archivo_origen, "linea": linea_alt},
                })
                cols_existentes.add(c_nom.lower())

    return list(tablas_map.values()), roles_detectados


def extraer_tablas_desde_mermaid_er(
    mermaid_text: str,
    archivo_origen: str = "documento.md",
    linea_base: int = 1,
) -> List[Dict[str, Any]]:
    """
    Extrae entidades, columnas y relaciones de un bloque Mermaid `erDiagram` dentro de un archivo .md,
    registrando archivo y línea de origen para cada tabla y columna.
    """
    if not mermaid_text or "erdiagram" not in mermaid_text.lower():
        return []

    tablas_map: Dict[str, Dict[str, Any]] = {}
    patron_ent = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}", flags=re.MULTILINE)
    for m_ent in patron_ent.finditer(mermaid_text):
        nombre_t = m_ent.group(1).strip()
        cuerpo = m_ent.group(2)
        linea_t = _calcular_linea(mermaid_text, m_ent.start(), linea_base)
        linea_cuerpo = _calcular_linea(mermaid_text, m_ent.start(2), linea_base)

        columnas: List[Dict[str, Any]] = []
        for offset_l, raw_l in enumerate(cuerpo.splitlines()):
            l_str = raw_l.strip()
            if not l_str or l_str.startswith("%%"):
                continue
            partes = l_str.split()
            if len(partes) >= 2:
                c_tipo = partes[0].strip()
                c_nom = partes[1].strip()
                c_tag = partes[2].strip().upper() if len(partes) >= 3 and partes[2].strip().upper() in ("PK", "FK", "UK") else ""
                columnas.append({
                    "nombre": c_nom,
                    "tipo": c_tipo,
                    "tag": c_tag,
                    "origen": {"archivo": archivo_origen, "linea": linea_cuerpo + offset_l},
                })
        tablas_map[nombre_t.lower()] = {
            "nombre": nombre_t,
            "columnas": columnas,
            "fks": {},
            "checks": [],
            "origen": {"archivo": archivo_origen, "linea": linea_t},
        }

    # Relaciones PADRE ||--o{ HIJO : "etiqueta"
    patron_rel = re.compile(
        r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s+[|o}{]+--[|o}{]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*\"?([^\n\"]*)\"?",
        flags=re.MULTILINE,
    )
    for m_rel in patron_rel.finditer(mermaid_text):
        padre = m_rel.group(1).strip().lower()
        hijo = m_rel.group(2).strip().lower()
        etiqueta = m_rel.group(3).strip().lower()
        if hijo in tablas_map:
            col_fk_cand = etiqueta if etiqueta.endswith("_id") else f"{padre.rstrip('s')}_id"
            tablas_map[hijo]["fks"][col_fk_cand] = padre

    return list(tablas_map.values())


def _parsear_yaml_openapi_nativo(yaml_text: str) -> Optional[Dict[str, Any]]:
    """
    Parser nativo determinista para especificaciones OpenAPI 3.x / Swagger 2.0 en formato YAML,
    sin requerir PyYAML externo. Extrae info, paths (métodos, summary, tags, parameters, responses,
    requestBody) y components.schemas (properties, required, type).
    """
    if not yaml_text or not re.search(r"^\s*(?:openapi|swagger)\s*:", yaml_text, re.IGNORECASE | re.MULTILINE):
        return None
    if not re.search(r"^\s*paths\s*:", yaml_text, re.IGNORECASE | re.MULTILINE):
        return None

    spec: Dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {},
        "paths": {},
        "components": {"schemas": {}},
    }

    lineas = yaml_text.splitlines()
    seccion_raiz = ""
    ruta_actual = ""
    metodo_actual = ""
    subseccion_metodo = ""
    schema_actual = ""
    subseccion_schema = ""
    prop_schema_actual = ""
    indent_ruta = None
    indent_metodo = None
    indent_schema = None
    indent_prop = None

    def _limpiar_val(v: str) -> str:
        v_s = v.strip()
        if len(v_s) >= 2 and ((v_s[0] == '"' and v_s[-1] == '"') or (v_s[0] == "'" and v_s[-1] == "'")):
            return v_s[1:-1]
        return v_s

    for raw_line in lineas:
        sin_comentario = re.sub(r"\s+#.*$", "", raw_line)
        if not sin_comentario.strip():
            continue
        indent = len(sin_comentario) - len(sin_comentario.lstrip(" "))
        stripped = sin_comentario.strip()

        # Nivel raíz (indent == 0)
        if indent == 0 and ":" in stripped and not stripped.startswith("-"):
            k_root, v_root = stripped.split(":", 1)
            k_root_l = k_root.strip().lower()
            v_root_clean = _limpiar_val(v_root)
            if k_root_l in ("openapi", "swagger"):
                spec["openapi"] = v_root_clean or "3.1.0"
                seccion_raiz = ""
            elif k_root_l in ("info", "paths", "components"):
                seccion_raiz = k_root_l
                ruta_actual = ""
                metodo_actual = ""
                schema_actual = ""
            else:
                seccion_raiz = k_root_l
            continue

        if seccion_raiz == "info" and ":" in stripped:
            k_i, v_i = stripped.split(":", 1)
            spec["info"][k_i.strip()] = _limpiar_val(v_i)
            continue

        if seccion_raiz == "paths":
            # Detectar ruta (/api/...)
            if stripped.startswith("/") and stripped.endswith(":"):
                ruta_actual = _limpiar_val(stripped[:-1])
                spec["paths"].setdefault(ruta_actual, {})
                indent_ruta = indent
                metodo_actual = ""
                subseccion_metodo = ""
                continue

            if not ruta_actual:
                continue

            # Detectar método HTTP bajo ruta_actual
            if ":" in stripped and not stripped.startswith("-"):
                k_m, v_m = stripped.split(":", 1)
                k_m_clean = _limpiar_val(k_m).lower()
                v_m_clean = _limpiar_val(v_m)

                if k_m_clean in _METODOS_HTTP_VALIDOS and (indent_ruta is None or indent > indent_ruta):
                    if indent_metodo is None or indent <= indent_metodo or not metodo_actual:
                        metodo_actual = k_m_clean
                        indent_metodo = indent
                        subseccion_metodo = ""
                        spec["paths"][ruta_actual][metodo_actual] = {
                            "summary": "",
                            "tags": [],
                            "parameters": [],
                            "responses": {},
                        }
                        continue

                if metodo_actual:
                    op_obj = spec["paths"][ruta_actual][metodo_actual]
                    if indent_metodo is not None and indent == indent_metodo + 2:
                        subseccion_metodo = k_m_clean
                        if k_m_clean in ("summary", "description", "operationid"):
                            if k_m_clean == "summary" or (k_m_clean == "description" and not op_obj.get("summary")):
                                op_obj["summary"] = v_m_clean
                        elif k_m_clean == "tags" and v_m_clean.startswith("[") and v_m_clean.endswith("]"):
                            op_obj["tags"] = [_limpiar_val(x) for x in v_m_clean[1:-1].split(",") if x.strip()]
                        continue

                    if subseccion_metodo == "responses":
                        if re.fullmatch(r"[1-5]\d{2}|default", k_m_clean):
                            op_obj["responses"][k_m_clean] = {"description": v_m_clean}
                        elif k_m_clean == "description" and op_obj["responses"]:
                            ult_cod = list(op_obj["responses"].keys())[-1]
                            if not op_obj["responses"][ult_cod].get("description"):
                                op_obj["responses"][ult_cod]["description"] = v_m_clean
                    elif subseccion_metodo == "parameters":
                        if k_m_clean == "name" and v_m_clean:
                            op_obj["parameters"].append({"name": v_m_clean})
                    elif subseccion_metodo == "requestbody":
                        if k_m_clean == "$ref" and "#/components/schemas/" in v_m_clean:
                            op_obj["requestBody"] = {
                                "content": {"application/json": {"schema": {"$ref": v_m_clean}}}
                            }

            elif stripped.startswith("-") and metodo_actual:
                op_obj = spec["paths"][ruta_actual][metodo_actual]
                item_val = stripped[1:].strip()
                if subseccion_metodo == "tags":
                    op_obj["tags"].append(_limpiar_val(item_val))
                elif subseccion_metodo == "parameters" and item_val.startswith("name:"):
                    op_obj["parameters"].append({"name": _limpiar_val(item_val.split(":", 1)[1])})

        elif seccion_raiz == "components":
            if stripped == "schemas:":
                schema_actual = ""
                subseccion_schema = ""
                continue

            if ":" in stripped and not stripped.startswith("-"):
                k_s, v_s = stripped.split(":", 1)
                k_s_clean = _limpiar_val(k_s)
                v_s_clean = _limpiar_val(v_s)

                if indent == 4 and not v_s_clean:
                    schema_actual = k_s_clean
                    indent_schema = indent
                    subseccion_schema = ""
                    prop_schema_actual = ""
                    spec["components"]["schemas"][schema_actual] = {
                        "type": "object",
                        "required": [],
                        "properties": {},
                    }
                    continue

                if schema_actual:
                    sc_obj = spec["components"]["schemas"][schema_actual]
                    if indent_schema is not None and indent == indent_schema + 2:
                        subseccion_schema = k_s_clean.lower()
                        prop_schema_actual = ""
                        if subseccion_schema == "type" and v_s_clean:
                            sc_obj["type"] = v_s_clean
                        elif subseccion_schema == "required" and v_s_clean.startswith("[") and v_s_clean.endswith("]"):
                            sc_obj["required"] = [_limpiar_val(x) for x in v_s_clean[1:-1].split(",") if x.strip()]
                        continue

                    if subseccion_schema == "properties":
                        if indent_schema is not None and indent == indent_schema + 4:
                            prop_schema_actual = k_s_clean
                            indent_prop = indent
                            sc_obj["properties"][prop_schema_actual] = {"type": v_s_clean or "string"}
                        elif prop_schema_actual and indent_prop is not None and indent > indent_prop:
                            if k_s_clean.lower() == "type" and v_s_clean:
                                sc_obj["properties"][prop_schema_actual]["type"] = v_s_clean
            elif stripped.startswith("-") and schema_actual and subseccion_schema == "required":
                req_item = _limpiar_val(stripped[1:].strip())
                if req_item:
                    spec["components"]["schemas"][schema_actual]["required"].append(req_item)

    return spec if spec["paths"] else None


def extraer_openapi_desde_texto(
    raw_text: str,
    archivo_origen: str = "openapi.json",
    linea_base: int = 1,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Extrae endpoints y schemas desde un texto OpenAPI (JSON o YAML),
    registrando en cada endpoint y schema su origen exacto: {"archivo": archivo_origen, "linea": N}.
    """
    endpoints: List[Dict[str, Any]] = []
    schemas: List[Dict[str, Any]] = []
    if not raw_text or not raw_text.strip():
        return endpoints, schemas

    data: Optional[Dict[str, Any]] = None
    stripped = raw_text.strip()
    if stripped.startswith("{"):
        try:
            cand = json.loads(stripped)
            if isinstance(cand, dict) and isinstance(cand.get("paths"), dict):
                data = cand
        except Exception:
            data = None
    if data is None:
        data = _parsear_yaml_openapi_nativo(raw_text)

    if not data or not isinstance(data.get("paths"), dict):
        return endpoints, schemas

    for ruta, metodos_dict in data.get("paths", {}).items():
        if not isinstance(metodos_dict, dict):
            continue
        linea_ruta = _buscar_linea_patron(raw_text, rf"['\"]?{re.escape(str(ruta))}['\"]?\s*:", linea_base)
        idx_ruta = raw_text.find(str(ruta))
        sub_ruta = raw_text[idx_ruta:] if idx_ruta >= 0 else raw_text
        for metodo, meta in metodos_dict.items():
            m_low = str(metodo).lower()
            if m_low not in _METODOS_HTTP_VALIDOS or not isinstance(meta, dict):
                continue
            linea_met = _buscar_linea_patron(sub_ruta, rf"^\s*['\"]?{re.escape(m_low)}['\"]?\s*:", linea_ruta)
            resps = meta.get("responses")
            codigos = [str(c) for c in resps.keys()] if isinstance(resps, dict) else []
            params_raw = meta.get("parameters")
            parametros = [
                str(p.get("name"))
                for p in (params_raw if isinstance(params_raw, list) else [])
                if isinstance(p, dict) and p.get("name")
            ]
            schema_ref = ""
            req_body = meta.get("requestBody")
            if isinstance(req_body, dict):
                ref_str = json.dumps(req_body)
                m_ref = re.search(r"#/components/schemas/([A-Za-z0-9_]+)", ref_str)
                if m_ref:
                    schema_ref = m_ref.group(1)

            endpoints.append({
                "metodo": m_low.upper(),
                "ruta": str(ruta),
                "resumen": str(meta.get("summary") or meta.get("description") or "").strip(),
                "tags": list(meta.get("tags") or []),
                "parametros": parametros,
                "codigos_respuesta": codigos,
                "schema_ref": schema_ref,
                "origen": {"archivo": archivo_origen, "linea": linea_met},
            })

    schemas_dict = (data.get("components") or {}).get("schemas")
    if isinstance(schemas_dict, dict):
        for sc_name, sc_meta in schemas_dict.items():
            if not isinstance(sc_meta, dict):
                continue
            linea_sc = _buscar_linea_patron(raw_text, rf"^\s*['\"]?{re.escape(str(sc_name))}['\"]?\s*:", linea_base)
            props_dict = sc_meta.get("properties") if isinstance(sc_meta.get("properties"), dict) else {}
            propiedades = [
                {"nombre": str(pk), "tipo": str((pv or {}).get("type", "string")) if isinstance(pv, dict) else "string"}
                for pk, pv in props_dict.items()
            ]
            requeridos = [str(r) for r in (sc_meta.get("required") or []) if isinstance(r, str)]
            schemas.append({
                "nombre": str(sc_name),
                "propiedades": propiedades,
                "requeridos": requeridos,
                "origen": {"archivo": archivo_origen, "linea": linea_sc},
            })

    return endpoints, schemas


def extraer_endpoints_desde_tabla_md(
    md_text: str,
    archivo_origen: str = "Contrato_API.md",
) -> List[Dict[str, Any]]:
    """
    Extrae endpoints documentados en tablas Markdown (ej. `| GET | /api/v1/recurso | Resumen | 200 OK |`)
    cuando un archivo .md define rutas en tabla además o en lugar de bloques JSON/YAML.
    """
    endpoints: List[Dict[str, Any]] = []
    if not md_text:
        return endpoints

    patron_fila = re.compile(
        r"^\s*\|\s*`?(GET|POST|PUT|PATCH|DELETE)`?\s*\|\s*`?(/[A-Za-z0-9_\-/{}.]+)`?\s*\|\s*([^|]*)\|\s*([^|]*)\|",
        flags=re.IGNORECASE | re.MULTILINE,
    )
    for m in patron_fila.finditer(md_text):
        metodo = m.group(1).upper()
        ruta = m.group(2).strip()
        resumen = m.group(3).strip()
        cods_raw = m.group(4).strip()
        codigos = re.findall(r"\b([1-5]\d{2})\b", cods_raw)
        linea = _calcular_linea(md_text, m.start(), 1)
        endpoints.append({
            "metodo": metodo,
            "ruta": ruta,
            "resumen": resumen,
            "tags": [],
            "parametros": re.findall(r"\{([A-Za-z0-9_]+)\}", ruta),
            "codigos_respuesta": codigos,
            "schema_ref": "",
            "origen": {"archivo": archivo_origen, "linea": linea},
        })
    return endpoints


def _extraer_tablas_desde_prisma_o_entidades(
    carpeta: Path,
) -> List[Dict[str, Any]]:
    """Si no hay SQL, busca modelos en schema.prisma, @Entity (Java/Kotlin/TS) o DbSet (C#) con su archivo y línea."""
    tablas: List[Dict[str, Any]] = []
    if not carpeta or not carpeta.is_dir():
        return tablas

    # 1. Prisma (schema.prisma)
    for p_file in _iterar_archivos_proyecto(carpeta, (".prisma",), max_archivos=5):
        rel = _ruta_relativa_segura(p_file, carpeta)
        try:
            txt = p_file.read_text(encoding="utf-8", errors="ignore")
            for m_mod in re.finditer(r"model\s+(\w+)\s*\{([^}]+)\}", txt):
                nom = m_mod.group(1)
                linea_mod = _calcular_linea(txt, m_mod.start(), 1)
                linea_cuerpo = _calcular_linea(txt, m_mod.start(2), 1)
                cols = []
                fks = {}
                for offset_l, l in enumerate(m_mod.group(2).splitlines()):
                    l_str = l.strip()
                    if not l_str or l_str.startswith("//") or l_str.startswith("@@"):
                        continue
                    partes = l_str.split()
                    if len(partes) >= 2:
                        c_n = partes[0]
                        c_t = partes[1].rstrip("?[]").lower()
                        tag = "PK" if "@id" in l_str else ("UK" if "@unique" in l_str else "")
                        cols.append({
                            "nombre": c_n,
                            "tipo": c_t,
                            "tag": tag,
                            "origen": {"archivo": rel, "linea": linea_cuerpo + offset_l},
                        })
                tablas.append({
                    "nombre": nom,
                    "columnas": cols[:15],
                    "fks": fks,
                    "checks": [],
                    "origen": {"archivo": rel, "linea": linea_mod},
                })
        except OSError:
            pass
    if tablas:
        return tablas

    # 2. Java / Kotlin (@Entity)
    for j_file in _iterar_archivos_proyecto(carpeta, (".java", ".kt"), max_archivos=40):
        rel = _ruta_relativa_segura(j_file, carpeta)
        try:
            txt = j_file.read_text(encoding="utf-8", errors="ignore")
            if "@Entity" not in txt:
                continue
            m_cls = re.search(r"class\s+(\w+)", txt)
            if not m_cls:
                continue
            nom = m_cls.group(1)
            linea_cls = _calcular_linea(txt, m_cls.start(), 1)
            cols = []
            for m_f in re.finditer(r"private\s+([A-Za-z0-9_<>]+)\s+(\w+)\s*;", txt):
                t_java = m_f.group(1).lower()
                c_nom = m_f.group(2)
                tag = "PK" if c_nom.lower() == "id" else ""
                linea_f = _calcular_linea(txt, m_f.start(), 1)
                cols.append({
                    "nombre": c_nom,
                    "tipo": t_java,
                    "tag": tag,
                    "origen": {"archivo": rel, "linea": linea_f},
                })
            tablas.append({
                "nombre": nom,
                "columnas": cols[:15],
                "fks": {},
                "checks": [],
                "origen": {"archivo": rel, "linea": linea_cls},
            })
        except OSError:
            pass

    return tablas


def extraer_hechos_proyecto(
    carpeta: Optional[Path],
    nombre_proyecto: str = "",
    descripcion: str = "",
    stack_hint: str = "auto",
) -> Dict[str, Any]:
    """
    Inspecciona el directorio del proyecto y devuelve los Hechos Verificados en disco
    (tanto de archivos sueltos como de bloques de código dentro de archivos .md),
    registrando en cada hecho de qué archivo y línea salió:
    - stack_verificado: str
    - dependencias_presentes: Set[str]
    - dependencias_ausentes: List[str]
    - scripts: Dict[str, str]
    - tiene_script_test: bool
    - tablas_bd: List[Dict] (con origen {"archivo", "linea"} en tabla y columnas)
    - archivos_sql: List[str]
    - endpoints_api: List[Dict] (con origen {"archivo", "linea"})
    - schemas_api: List[Dict] (con origen {"archivo", "linea"})
    - archivos_openapi: List[str]
    - reglas_negocio: List[Dict] (con origen {"archivo", "linea"})
    - roles_reales: List[str]
    - roles_detalle: List[Dict] (con origen {"archivo", "linea"})
    - registro_fuentes: List[Dict] (trazabilidad completa de cada hecho extraído)
    - manifiestos_leidos: List[str]
    - cliente_datos_label: str
    """
    hechos: Dict[str, Any] = {
        "tiene_manifiesto": False,
        "tiene_manifiesto_node": False,
        "manifiestos_leidos": [],
        "stack_verificado": "",
        "dependencias_presentes": set(),
        "dependencias_ausentes": [],
        "scripts": {},
        "tiene_script_test": False,
        "tablas_bd": [],
        "archivos_sql": [],
        "riesgos_migraciones_sql": [],
        "endpoints_api": [],
        "schemas_api": [],
        "archivos_openapi": [],
        "reglas_negocio": [],
        "roles_reales": [],
        "roles_detalle": [],
        "registro_fuentes": [],
        "cliente_datos_label": "",
    }
    if not carpeta or not isinstance(carpeta, Path) or not carpeta.is_dir():
        return hechos

    deps_presentes: Set[str] = set()
    piezas_stack: List[str] = []
    registro_fuentes: List[Dict[str, Any]] = []

    def _registrar_fuente(tipo: str, identificador: str, archivo: str, linea: int = 1) -> None:
        registro_fuentes.append({
            "tipo": tipo,
            "identificador": identificador,
            "archivo": archivo,
            "linea": max(1, int(linea)),
        })

    # 1. Node.js / TypeScript (package.json)
    pkg_path = carpeta / "package.json"
    if pkg_path.is_file():
        try:
            raw_pkg = pkg_path.read_text(encoding="utf-8", errors="ignore")
            pkg = json.loads(raw_pkg)
            hechos["tiene_manifiesto"] = True
            hechos["tiene_manifiesto_node"] = True
            hechos["manifiestos_leidos"].append("package.json")
            _registrar_fuente("manifiesto", "package.json", "package.json", 1)
            scripts_raw = pkg.get("scripts") or {}
            if isinstance(scripts_raw, dict):
                hechos["scripts"] = {str(k): str(v) for k, v in scripts_raw.items()}
                hechos["tiene_script_test"] = "test" in scripts_raw and "no test specified" not in str(scripts_raw.get("test", "")).lower()

            all_deps: Dict[str, str] = {}
            for sec in ("dependencies", "devDependencies"):
                if isinstance(pkg.get(sec), dict):
                    for k, v in pkg[sec].items():
                        all_deps[k.lower()] = str(v)
                        deps_presentes.add(k.lower())
                        linea_dep = _buscar_linea_patron(raw_pkg, rf'"{re.escape(str(k))}"\s*:', 1)
                        _registrar_fuente("dependencia", k.lower(), "package.json", linea_dep)

            if "typescript" in all_deps or (carpeta / "tsconfig.json").is_file():
                piezas_stack.append("TypeScript")
            else:
                piezas_stack.append("JavaScript")

            reglas_man = _cargar_reglas_manifiestos()
            for fw in reglas_man.get("node_frameworks") or []:
                dep_u = fw.get("dep")
                deps_any = fw.get("deps_any") or []
                if dep_u and dep_u in all_deps:
                    ver = _limpiar_version(all_deps[dep_u]) if fw.get("con_version") else ""
                    suf = " (App Router)" if fw.get("app_router_check") and ((carpeta / "src" / "app").is_dir() or (carpeta / "app").is_dir()) else ""
                    piezas_stack.append(f"{fw['nombre']} {ver}{suf}".strip())
                elif deps_any and any(d in all_deps for d in deps_any):
                    piezas_stack.append(fw["nombre"])

            for dr in reglas_man.get("node_datos") or []:
                if any(d in all_deps for d in (dr.get("deps_any") or [])):
                    piezas_stack.append(dr["nombre"])
                    hechos["cliente_datos_label"] = dr.get("cliente_label", "")
                    break

            for ex in reglas_man.get("node_extras") or []:
                if any(d in all_deps for d in (ex.get("deps_any") or [])):
                    piezas_stack.append(ex["nombre"])
        except Exception:
            pass

    # 2. Manifiesto XML de proyecto compilado (pom.xml)
    pom_path = carpeta / "pom.xml"
    if pom_path.is_file() and not piezas_stack:
        try:
            raw_pom = pom_path.read_text(encoding="utf-8", errors="ignore")
            hechos["tiene_manifiesto"] = True
            hechos["manifiestos_leidos"].append("pom.xml")
            _registrar_fuente("manifiesto", "pom.xml", "pom.xml", 1)
            m_jv = re.search(r"<java\.version>\s*(\d+)\s*</java\.version>", raw_pom)
            jv = m_jv.group(1) if m_jv else "21"
            piezas_stack.append(f"Java {jv}")
            raw_pom_low = raw_pom.lower()
            for regla_j in (_cargar_reglas_manifiestos().get("java_reglas") or []):
                if regla_j["clave"] in raw_pom_low:
                    piezas_stack.append(regla_j["etiqueta"])
                    if regla_j.get("dep_id"):
                        deps_presentes.add(regla_j["dep_id"])
                    if regla_j.get("cliente_label"):
                        hechos["cliente_datos_label"] = regla_j["cliente_label"]
        except Exception:
            pass

    # 2b. Manifiesto Gradle (build.gradle / build.gradle.kts)
    gradle_kts_path = carpeta / "build.gradle.kts"
    gradle_groovy_path = carpeta / "build.gradle"
    gradle_path = gradle_kts_path if gradle_kts_path.is_file() else (gradle_groovy_path if gradle_groovy_path.is_file() else None)
    if gradle_path is not None and not piezas_stack:
        try:
            raw_gradle = gradle_path.read_text(encoding="utf-8", errors="ignore")
            nom_gradle = gradle_path.name
            hechos["tiene_manifiesto"] = True
            hechos["manifiestos_leidos"].append(nom_gradle)
            _registrar_fuente("manifiesto", nom_gradle, nom_gradle, 1)
            raw_gradle_low = raw_gradle.lower()
            m_toolchain = re.search(
                r"(?:jvmToolchain\s*\(\s*(\d+)\s*\)|JavaLanguageVersion\.of\s*\(\s*(\d+)\s*\)|VERSION_(\d+))",
                raw_gradle,
                re.IGNORECASE,
            )
            ver_jvm = next((g for g in m_toolchain.groups() if g), "") if m_toolchain else ""
            es_kotlin = nom_gradle.endswith(".kts") or "kotlin" in raw_gradle_low
            if es_kotlin:
                piezas_stack.append(f"Kotlin / Gradle (JVM {ver_jvm})" if ver_jvm else "Kotlin / Gradle")
                deps_presentes.add("kotlin")
            else:
                piezas_stack.append(f"Java {ver_jvm} / Gradle" if ver_jvm else "Java / Gradle")
                deps_presentes.add("java")
            for regla_j in (_cargar_reglas_manifiestos().get("java_reglas") or []):
                if regla_j["clave"] in raw_gradle_low:
                    piezas_stack.append(regla_j["etiqueta"])
                    if regla_j.get("dep_id"):
                        deps_presentes.add(regla_j["dep_id"])
                    if regla_j.get("cliente_label"):
                        hechos["cliente_datos_label"] = regla_j["cliente_label"]
        except Exception:
            pass

    # 3. Manifiesto de solución (.csproj)
    csprojs = list(carpeta.glob("*.csproj")) + list(carpeta.glob("*/*.csproj"))
    if csprojs and not piezas_stack:
        try:
            raw_cs = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in csprojs[:5])
            hechos["tiene_manifiesto"] = True
            hechos["manifiestos_leidos"].append(csprojs[0].name)
            _registrar_fuente("manifiesto", csprojs[0].name, _ruta_relativa_segura(csprojs[0], carpeta), 1)
            m_tf = re.search(r"<TargetFramework>\s*net(\d+\.\d+)\s*</TargetFramework>", raw_cs, re.I)
            ver_net = m_tf.group(1) if m_tf else "8.0"
            piezas_stack.append(f"C# / .NET {ver_net}")
            deps_presentes.update({".net", "c#"})
            raw_cs_low = raw_cs.lower()
            for regla_d in (_cargar_reglas_manifiestos().get("dotnet_reglas") or []):
                if any(c in raw_cs_low for c in (regla_d.get("claves_any") or [])):
                    piezas_stack.append(regla_d["etiqueta"])
                    if regla_d.get("dep_id"):
                        deps_presentes.add(regla_d["dep_id"])
                    if regla_d.get("cliente_label"):
                        hechos["cliente_datos_label"] = regla_d["cliente_label"]
        except Exception:
            pass

    # 4. Manifiesto Python (pyproject.toml / requirements.txt)
    if ((carpeta / "pyproject.toml").is_file() or (carpeta / "requirements.txt").is_file()) and not piezas_stack:
        hechos["tiene_manifiesto"] = True
        raw_py = ""
        if (carpeta / "pyproject.toml").is_file():
            hechos["manifiestos_leidos"].append("pyproject.toml")
            _registrar_fuente("manifiesto", "pyproject.toml", "pyproject.toml", 1)
            raw_py += (carpeta / "pyproject.toml").read_text(encoding="utf-8", errors="ignore").lower()
        if (carpeta / "requirements.txt").is_file():
            hechos["manifiestos_leidos"].append("requirements.txt")
            _registrar_fuente("manifiesto", "requirements.txt", "requirements.txt", 1)
            raw_py += "\n" + (carpeta / "requirements.txt").read_text(encoding="utf-8", errors="ignore").lower()
        piezas_stack.append("Python")
        deps_presentes.add("python")
        for regla_p in (_cargar_reglas_manifiestos().get("python_reglas") or []):
            kw = regla_p["clave"]
            if kw in raw_py:
                piezas_stack.append(regla_p["etiqueta"])
                deps_presentes.add(kw)

    # 4b. Otros manifiestos declarados en manifiestos_stack.json
    for item_om in (_cargar_reglas_manifiestos().get("otros_manifiestos") or []):
        nom_manif = item_om["archivo"]
        lbl_st = item_om["etiqueta"]
        p_manif = carpeta / nom_manif
        if p_manif.is_file():
            hechos["tiene_manifiesto"] = True
            if nom_manif not in hechos["manifiestos_leidos"]:
                hechos["manifiestos_leidos"].append(nom_manif)
                _registrar_fuente("manifiesto", nom_manif, nom_manif, 1)
            if not piezas_stack:
                piezas_stack.append(lbl_st)

    if piezas_stack:
        hechos["stack_verificado"] = " / ".join(piezas_stack)

    # 5. Calcular dependencias ausentes cuando existe manifiesto real
    if hechos["tiene_manifiesto"]:
        st_ver_low = hechos["stack_verificado"].lower()
        candidatos_ausentes = _cargar_reglas_manifiestos().get("candidatos_ausentes") or []
        ausentes: List[str] = []
        for k1, k2, etiqueta in candidatos_ausentes:
            if k1 not in deps_presentes and k2 not in deps_presentes and etiqueta.lower() not in st_ver_low:
                if etiqueta not in ausentes:
                    ausentes.append(etiqueta)
        hechos["dependencias_ausentes"] = ausentes

    hechos["dependencias_presentes"] = deps_presentes

    # 6. Extraer tablas reales desde archivos *.sql sueltos y carpetas de migraciones en orden secuencial
    from core.migraciones_sql import (
        descubrir_archivos_migraciones_sql,
        detectar_riesgos_migracion_sql,
        reducir_migraciones_ddl,
    )

    archivos_sql = descubrir_archivos_migraciones_sql(carpeta, max_archivos=80)
    tablas_acumuladas: Dict[str, Dict[str, Any]] = {}
    roles_acumulados: List[str] = []
    roles_detalle: List[Dict[str, Any]] = []

    def _fusionar_tablas(nuevas_tablas: List[Dict[str, Any]], fuente_archivo: str) -> None:
        if not nuevas_tablas:
            return
        if fuente_archivo and fuente_archivo not in hechos["archivos_sql"]:
            hechos["archivos_sql"].append(fuente_archivo)
        for t in nuevas_tablas:
            t_key = t["nombre"].lower()
            orig_t = t.get("origen") or {"archivo": fuente_archivo, "linea": 1}
            if orig_t.get("archivo") and orig_t["archivo"] not in hechos["archivos_sql"]:
                hechos["archivos_sql"].append(orig_t["archivo"])
            if t_key not in tablas_acumuladas:
                tablas_acumuladas[t_key] = t
                _registrar_fuente("tabla", t["nombre"], orig_t["archivo"], orig_t["linea"])
                for col in t.get("columnas") or []:
                    orig_c = col.get("origen") or orig_t
                    if orig_c.get("archivo") and orig_c["archivo"] not in hechos["archivos_sql"]:
                        hechos["archivos_sql"].append(orig_c["archivo"])
                    _registrar_fuente("columna", f"{t['nombre']}.{col['nombre']}", orig_c["archivo"], orig_c["linea"])
            else:
                existente = tablas_acumuladas[t_key]
                cols_exist = {c["nombre"].lower() for c in existente.get("columnas") or []}
                for col in t.get("columnas") or []:
                    if col["nombre"].lower() not in cols_exist:
                        existente["columnas"].append(col)
                        cols_exist.add(col["nombre"].lower())
                        orig_c = col.get("origen") or orig_t
                        if orig_c.get("archivo") and orig_c["archivo"] not in hechos["archivos_sql"]:
                            hechos["archivos_sql"].append(orig_c["archivo"])
                        _registrar_fuente("columna", f"{existente['nombre']}.{col['nombre']}", orig_c["archivo"], orig_c["linea"])
                for fk_k, fk_v in (t.get("fks") or {}).items():
                    existente.setdefault("fks", {})[fk_k] = fk_v
                for fk_k, col_v in (t.get("fk_col_destinos") or {}).items():
                    existente.setdefault("fk_col_destinos", {})[fk_k] = col_v
                for fk_k, pol_v in (t.get("fk_on_delete") or {}).items():
                    existente.setdefault("fk_on_delete", {})[fk_k] = pol_v
                for chk in (t.get("checks") or []):
                    if chk not in existente.setdefault("checks", []):
                        existente["checks"].append(chk)

    def _registrar_roles_extraidos(roles_nuevos: List[str], texto_fuente: str, archivo_rel: str, linea_base: int = 1) -> None:
        for r in roles_nuevos:
            if r not in roles_acumulados:
                roles_acumulados.append(r)
                linea_r = _buscar_linea_patron(texto_fuente, rf"'{re.escape(r)}'", linea_base)
                roles_detalle.append({
                    "rol": r,
                    "origen": {"archivo": archivo_rel, "linea": linea_r},
                })
                _registrar_fuente("rol", r, archivo_rel, linea_r)

    bloques_sql_disco: List[Tuple[str, str, int]] = []
    for sql_file in archivos_sql:
        rel_sql = _ruta_relativa_segura(sql_file, carpeta)
        try:
            raw_sql = sql_file.read_text(encoding="utf-8", errors="ignore")
            bloques_sql_disco.append((rel_sql, raw_sql, 1))
            if rel_sql not in hechos["archivos_sql"]:
                hechos["archivos_sql"].append(rel_sql)
        except OSError:
            pass

    if bloques_sql_disco:
        res_ddl = reducir_migraciones_ddl(bloques_sql_disco)
        _fusionar_tablas(res_ddl["tablas"], bloques_sql_disco[0][0])
        for rol_nom, arch_r, lin_r in res_ddl["roles"]:
            if rol_nom not in roles_acumulados:
                roles_acumulados.append(rol_nom)
                roles_detalle.append({"rol": rol_nom, "origen": {"archivo": arch_r, "linea": lin_r}})
                _registrar_fuente("rol", rol_nom, arch_r, lin_r)
        hechos["riesgos_migraciones_sql"] = detectar_riesgos_migracion_sql(bloques_sql_disco)

    # 7. Extraer contratos OpenAPI desde archivos sueltos (*.json, *.yaml, *.yml)
    endpoints_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    schemas_map: Dict[str, Dict[str, Any]] = {}

    def _fusionar_openapi(
        nuevos_eps: List[Dict[str, Any]],
        nuevos_scs: List[Dict[str, Any]],
        fuente_archivo: str,
    ) -> None:
        if nuevos_eps or nuevos_scs:
            if fuente_archivo not in hechos["archivos_openapi"]:
                hechos["archivos_openapi"].append(fuente_archivo)
        for ep in nuevos_eps:
            clave_ep = (ep["metodo"].upper(), ep["ruta"])
            if clave_ep not in endpoints_map:
                endpoints_map[clave_ep] = ep
                orig_ep = ep.get("origen") or {"archivo": fuente_archivo, "linea": 1}
                _registrar_fuente("endpoint", f"{ep['metodo']} {ep['ruta']}", orig_ep["archivo"], orig_ep["linea"])
        for sc in nuevos_scs:
            clave_sc = sc["nombre"].lower()
            if clave_sc not in schemas_map:
                schemas_map[clave_sc] = sc
                orig_sc = sc.get("origen") or {"archivo": fuente_archivo, "linea": 1}
                _registrar_fuente("schema_api", sc["nombre"], orig_sc["archivo"], orig_sc["linea"])

    archivos_oa_candidatos = _iterar_archivos_proyecto(carpeta, (".json", ".yaml", ".yml"), max_archivos=30)
    nombres_ignorar_oa = {
        "package.json", "package-lock.json", "tsconfig.json", "turbo.json",
        "angular.json", "ionic.config.json", "composer.json", "estado_diseno.json",
        "decisiones_arquitectura.json", "lecciones_arquitectura.json",
    }
    for oa_file in archivos_oa_candidatos:
        if oa_file.name.lower() in nombres_ignorar_oa or oa_file.name.lower().startswith("postman_"):
            continue
        rel_oa = _ruta_relativa_segura(oa_file, carpeta)
        try:
            raw_oa = oa_file.read_text(encoding="utf-8", errors="ignore")
            if "paths" not in raw_oa or not any(k in raw_oa for k in ("openapi", "swagger")):
                continue
            eps, scs = extraer_openapi_desde_texto(raw_oa, archivo_origen=rel_oa, linea_base=1)
            _fusionar_openapi(eps, scs, rel_oa)
        except OSError:
            pass

    # 8. Extraer artefactos desde bloques de código dentro de archivos *.md (SQL, OpenAPI JSON/YAML, Mermaid ER y tablas de endpoints)
    archivos_md = _iterar_archivos_proyecto(carpeta, (".md",), max_archivos=25)
    tablas_mermaid_md: List[Tuple[List[Dict[str, Any]], str]] = []
    endpoints_tabla_md: List[Tuple[List[Dict[str, Any]], str]] = []

    for md_file in archivos_md:
        rel_md = _ruta_relativa_segura(md_file, carpeta)
        try:
            raw_md = md_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        bloques = extraer_bloques_codigo_md(raw_md, archivo_origen=rel_md)
        for b in bloques:
            lang = b["lenguaje"]
            cont = b["contenido"]
            l_ini = b["linea_inicio"]

            # 8a. Bloques SQL dentro de .md
            if lang == "sql" or (not lang and re.search(r"\bCREATE\s+TABLE\b", cont, re.IGNORECASE)):
                tabs_md, roles_md = extraer_tablas_desde_texto_sql(cont, archivo_origen=rel_md, linea_base=l_ini)
                _fusionar_tablas(tabs_md, rel_md)
                _registrar_roles_extraidos(roles_md, cont, rel_md, l_ini)

            # 8b. Bloques OpenAPI (JSON o YAML) dentro de .md
            elif lang in ("json", "yaml", "yml", "openapi", "swagger") or (
                not lang and "paths" in cont and any(k in cont for k in ("openapi", "swagger"))
            ):
                eps_md, scs_md = extraer_openapi_desde_texto(cont, archivo_origen=rel_md, linea_base=l_ini)
                _fusionar_openapi(eps_md, scs_md, rel_md)

            # 8c. Bloques Mermaid erDiagram dentro de .md (respaldo si no hay CREATE TABLE)
            elif lang == "mermaid" and "erdiagram" in cont.lower():
                tabs_er = extraer_tablas_desde_mermaid_er(cont, archivo_origen=rel_md, linea_base=l_ini)
                if tabs_er:
                    tablas_mermaid_md.append((tabs_er, rel_md))

        # 8d. Tablas Markdown de endpoints (| Método | Ruta | ... |)
        eps_tabla = extraer_endpoints_desde_tabla_md(raw_md, archivo_origen=rel_md)
        if eps_tabla:
            endpoints_tabla_md.append((eps_tabla, rel_md))

        # 8e. Secciones de Reglas de Negocio y Roles en archivos Markdown de especificación
        nom_md_low = md_file.name.lower()
        prefijos_salida_md = ("blueprint_", "plan_refactorizacion_", "modelo_datos_", "contrato_api_", "informe_verificacion_")
        if nom_md_low != "readme.md" and not nom_md_low.startswith(prefijos_salida_md):
            seccion_md = ""
            en_bloque_cod = False
            indent_rol_actual: Optional[int] = None
            rol_actual_obj: Optional[Dict[str, Any]] = None
            nombres_tab_excluir: Set[str] = set(tablas_acumuladas.keys())
            for tabs_er_l, _ in tablas_mermaid_md:
                for t_er_l in tabs_er_l:
                    if isinstance(t_er_l, dict) and t_er_l.get("nombre"):
                        nombres_tab_excluir.add(str(t_er_l["nombre"]).lower())

            nivel_seccion_md = 0
            for idx_lin, linea_raw in enumerate(raw_md.splitlines(), 1):
                st_l = linea_raw.strip()
                if st_l.startswith("```"):
                    en_bloque_cod = not en_bloque_cod
                    continue
                if en_bloque_cod:
                    continue
                if st_l.startswith("#"):
                    nivel_hdr = len(st_l) - len(st_l.lstrip("#"))
                    hdr_low = st_l.lstrip("#").strip().lower()
                    indent_rol_actual = None
                    rol_actual_obj = None
                    if "regla" in hdr_low:
                        seccion_md = "reglas"
                        nivel_seccion_md = nivel_hdr
                    elif re.search(r"\b(?:rol|roles|actor|actores|perfil|perfiles)\b", hdr_low) and not any(
                        k in hdr_low for k in ("matriz", "entidad", "tabla", "recurso", "permiso por")
                    ):
                        seccion_md = "roles"
                        nivel_seccion_md = nivel_hdr
                    elif (
                        seccion_md == "reglas"
                        and nivel_seccion_md > 0
                        and nivel_hdr > nivel_seccion_md
                        and not any(k in hdr_low for k in ("fase 0", "driver", "pregunta", "entidad", "tabla", "endpoint", "diagrama"))
                    ):
                        # Mantener subcategorías bajo el encabezado principal de reglas
                        pass
                    else:
                        seccion_md = ""
                        nivel_seccion_md = 0
                    continue
                if seccion_md == "reglas" and re.match(r"^(?:\d+[\.\)]|\-|\*)\s+", st_l):
                    r_txt = re.sub(r"^(?:\d+[\.\)]|\-|\*)\s+", "", st_l).strip()
                    if r_txt and not any(x["texto"] == r_txt for x in hechos["reglas_negocio"]):
                        m_rid = re.match(r"^\*{0,2}`?((?:RN|RF|RNF|BR)[\-_]?\d+)`?\*{0,2}", r_txt, re.IGNORECASE)
                        rid_md = m_rid.group(1).upper().replace("_", "-") if m_rid else f"R-{len(hechos['reglas_negocio']) + 1:02d}"
                        hechos["reglas_negocio"].append({
                            "id": rid_md,
                            "texto": r_txt,
                            "origen": {"archivo": rel_md, "linea": idx_lin},
                        })
                        _registrar_fuente("regla_negocio", rid_md, rel_md, idx_lin)
                elif seccion_md == "roles":
                    indent_l = len(linea_raw) - len(linea_raw.lstrip())
                    if st_l.startswith("|") and st_l.endswith("|"):
                        celdas_r = [c.strip().strip("*`") for c in st_l.strip("|").split("|")]
                        if celdas_r and celdas_r[0] and not re.match(r"^[:\-]+$", celdas_r[0]):
                            rol_cand = limpiar_nombre_rol(celdas_r[0])
                            if es_identificador_rol_valido(rol_cand, nombres_tab_excluir) and rol_cand not in roles_acumulados:
                                permisos_r = [p.strip() for p in re.split(r"[,;]+", " ".join(celdas_r[1:])) if p.strip()]
                                roles_acumulados.append(rol_cand)
                                rol_actual_obj = {
                                    "rol": rol_cand,
                                    "permisos": permisos_r,
                                    "origen": {"archivo": rel_md, "linea": idx_lin},
                                }
                                indent_rol_actual = None
                                roles_detalle.append(rol_actual_obj)
                                _registrar_fuente("rol", rol_cand, rel_md, idx_lin)
                    elif re.match(r"^(?:\d+[\.\)]|\-|\*)\s+", st_l):
                        item_r = re.sub(r"^(?:\d+[\.\)]|\-|\*)\s+", "", st_l).strip()
                        if rol_actual_obj is not None and indent_rol_actual is not None and indent_l > indent_rol_actual:
                            if item_r:
                                rol_actual_obj["permisos"].append(item_r.strip("*` "))
                            continue
                        rol_m, permisos_r = parsear_linea_rol_markdown(item_r)
                        if rol_m and es_identificador_rol_valido(rol_m, nombres_tab_excluir):
                            if rol_m not in roles_acumulados:
                                roles_acumulados.append(rol_m)
                                rol_actual_obj = {
                                    "rol": rol_m,
                                    "permisos": permisos_r,
                                    "origen": {"archivo": rel_md, "linea": idx_lin},
                                }
                                indent_rol_actual = indent_l
                                roles_detalle.append(rol_actual_obj)
                                _registrar_fuente("rol", rol_m, rel_md, idx_lin)
                            else:
                                rol_actual_obj = next((x for x in roles_detalle if x["rol"] == rol_m), None)
                                indent_rol_actual = indent_l

    # Si no hubo CREATE TABLE en .sql ni en bloques ```sql de .md, usar erDiagram de .md o Prisma/@Entity
    if not tablas_acumuladas and tablas_mermaid_md:
        for tabs_er, rel_md in tablas_mermaid_md:
            _fusionar_tablas(tabs_er, rel_md)

    if tablas_acumuladas:
        hechos["tablas_bd"] = list(tablas_acumuladas.values())
    else:
        tabs_orm = _extraer_tablas_desde_prisma_o_entidades(carpeta)
        for t in tabs_orm:
            orig_t = t.get("origen") or {"archivo": "orm", "linea": 1}
            _registrar_fuente("tabla", t["nombre"], orig_t["archivo"], orig_t["linea"])
            for col in t.get("columnas") or []:
                orig_c = col.get("origen") or orig_t
                _registrar_fuente("columna", f"{t['nombre']}.{col['nombre']}", orig_c["archivo"], orig_c["linea"])
        hechos["tablas_bd"] = tabs_orm

    # Si hay endpoints en tablas Markdown que aún no estaban en OpenAPI JSON/YAML, incorporarlos con su origen
    for eps_t, rel_md in endpoints_tabla_md:
        _fusionar_openapi(eps_t, [], rel_md)

    hechos["endpoints_api"] = list(endpoints_map.values())
    hechos["schemas_api"] = list(schemas_map.values())

    # 9. Leer estado_diseno.json si existe en la carpeta del proyecto
    estado_path = carpeta / "estado_diseno.json"
    if estado_path.is_file():
        try:
            raw_est = estado_path.read_text(encoding="utf-8", errors="ignore")
            est_data = json.loads(raw_est)
            if isinstance(est_data, dict):
                for idx_r, reg in enumerate(est_data.get("reglas_negocio") or [], 1):
                    reg_str = str(reg).strip()
                    if reg_str:
                        linea_reg = _buscar_linea_patron(raw_est, re.escape(reg_str[:30]), 1)
                        hechos["reglas_negocio"].append({
                            "id": f"R-{idx_r:02d}",
                            "texto": reg_str,
                            "origen": {"archivo": "estado_diseno.json", "linea": linea_reg},
                        })
                        _registrar_fuente("regla_negocio", f"R-{idx_r:02d}", "estado_diseno.json", linea_reg)
        except Exception:
            pass

    hechos["roles_reales"] = list(roles_acumulados)
    hechos["roles_detalle"] = roles_detalle
    hechos["registro_fuentes"] = registro_fuentes

    return hechos


def construir_mermaid_er_desde_hechos(hechos: Dict[str, Any]) -> Optional[str]:
    """
    Construye un bloque erDiagram de Mermaid directamente desde las tablas reales
    extraídas de *.sql, bloques SQL en *.md, schema.prisma o @Entity del proyecto.
    Retorna None si el proyecto no tiene tablas extraídas en disco.
    """
    tablas: List[Dict[str, Any]] = hechos.get("tablas_bd") or []
    if not tablas:
        return None

    lineas: List[str] = ["erDiagram"]
    relaciones: List[str] = []
    nombres_tablas_upper = {t["nombre"].upper() for t in tablas}

    for t in tablas[:15]:
        t_up = re.sub(r"[^A-Za-z0-9_]", "_", t["nombre"].upper())
        lineas.append(f"    {t_up} {{")
        cols = t.get("columnas") or []
        for c in cols[:15]:
            c_tipo = re.sub(r"[^A-Za-z0-9_]", "_", str(c.get("tipo") or "string"))
            c_nom = re.sub(r"[^A-Za-z0-9_]", "_", str(c.get("nombre") or "campo"))
            c_tag = f" {c['tag']}" if c.get("tag") else ""
            lineas.append(f"        {c_tipo} {c_nom}{c_tag}")
        lineas.append("    }")

        for col_fk, target_tab in (t.get("fks") or {}).items():
            target_up = re.sub(r"[^A-Za-z0-9_]", "_", target_tab.upper())
            if target_up in nombres_tablas_upper:
                relaciones.append(f'    {target_up} ||--o{{ {t_up} : "{col_fk}"')

    if relaciones:
        lineas.append("")
        lineas.extend(relaciones)

    return "\n".join(lineas)


def es_nombre_carpeta_no_entidad(nombre: str) -> bool:
    """Devuelve True si el término parece una carpeta técnica/infraestructura y no una entidad de datos."""
    limpio = re.sub(r"[^a-z0-9_]", "_", str(nombre or "").strip().lower()).strip("_")
    if limpio in _CARPETAS_NO_SON_TABLAS:
        return True
    return any(tok in limpio for tok in _TOKENS_NO_ENTIDAD)


_PALABRAS_METADATA_ROL: Set[str] = {
    "rol", "roles", "actor", "actores", "perfil", "perfiles", "entidad", "entidades",
    "tabla", "tablas", "recurso", "recursos", "permiso", "permisos", "regla", "reglas",
    "matriz", "descripcion", "nota", "notas", "catalogo", "catalogos", "sin", "todos",
}


def limpiar_nombre_rol(candidato: str) -> str:
    """Normaliza un candidato de rol removiendo marcas Markdown y notas entre paréntesis."""
    txt = str(candidato or "").strip().strip("*`\"' ")
    txt = re.sub(r"\s*\([^)]*\)\s*$", "", txt).strip().strip("*`\"' ")
    return txt


def es_identificador_rol_valido(
    candidato: str,
    nombres_excluir: Optional[Set[str]] = None,
) -> bool:
    """Valida estructuralmente que una cadena represente un identificador de rol y no prosa ni una tabla."""
    txt_raw = str(candidato or "").strip()
    if "`" in txt_raw:
        return False
    txt = limpiar_nombre_rol(txt_raw)
    if not txt or len(txt) > 36:
        return False
    if any(ch in txt for ch in (".", ",", ":", ";", "?", "!", "/", "=", "(", ")", "[", "]")):
        return False
    palabras = [p for p in txt.split() if p]
    if not palabras or len(palabras) > 4:
        return False
    low = txt.lower()
    if low in _PALABRAS_METADATA_ROL:
        return False
    if re.match(r"^(?:rn|r|req|rf|rnf|hu)-?\d+$", low):
        return False
    if re.match(r"^[:\-_0-9]+$", low):
        return False
    if nombres_excluir:
        ex_low = {str(n).strip().lower() for n in nombres_excluir if str(n).strip()}
        ex_stems = set(ex_low)
        for item in ex_low:
            if item.endswith("es") and len(item) > 4:
                ex_stems.add(item[:-2])
            if item.endswith("s") and len(item) > 3:
                ex_stems.add(item[:-1])
        cand_stem = low[:-1] if low.endswith("s") and len(low) > 3 else low
        if low in ex_stems or cand_stem in ex_stems:
            return False
    # Rechazar frases en minúsculas con conectores largos cuando hay >= 3 palabras sin formato título/mayúscula
    if len(palabras) >= 3 and txt == low and "_" not in txt:
        return False
    return True


def parsear_linea_rol_markdown(item_limpio: str) -> Tuple[Optional[str], List[str]]:
    """Extrae `(rol, permisos)` de un ítem Markdown (`**ROL** (desc)` o `ROL: permisos`)."""
    item = str(item_limpio or "").strip()
    if not item:
        return None, []
    if ":" in item:
        rp_nom, rp_perm = item.split(":", 1)
        rol_nom = limpiar_nombre_rol(rp_nom)
        permisos = [p.strip() for p in re.split(r"[,;]+", rp_perm) if p.strip()]
        return rol_nom, permisos
    m_bold = re.match(r"^\*\*([^*]+)\*\*(.*)$", item)
    if m_bold:
        rol_nom = limpiar_nombre_rol(m_bold.group(1))
        resto = re.sub(r"^\s*\([^)]*\)\s*", "", m_bold.group(2)).strip(" -–—:")
        permisos = [p.strip() for p in re.split(r"[,;]+", resto) if p.strip()] if resto else []
        return rol_nom, permisos
    return limpiar_nombre_rol(item), []


def validar_y_sanear_entrega(doc: str, hechos: Dict[str, Any]) -> Tuple[str, List[str]]:
    """
    Validador determinista neutro: verifica scripts declarados en manifiestos
    y reporta cualquier referencia a dependencias ausentes detectadas en disco.
    """
    correcciones: List[str] = []
    if not hechos or not hechos.get("tiene_manifiesto"):
        return doc, correcciones

    ausentes = set(hechos.get("dependencias_ausentes") or [])
    cliente_real = hechos.get("cliente_datos_label") or "capa de datos del proyecto"
    for dep_aus in sorted(ausentes):
        if dep_aus and dep_aus in doc:
            doc = doc.replace(dep_aus, cliente_real)
            correcciones.append(f"Reemplazada tecnología ausente '{dep_aus}' -> '{cliente_real}'")

    if hechos.get("tiene_manifiesto_node") and not hechos.get("tiene_script_test"):
        scripts_disp = ", ".join(f"`npm run {k}`" for k in (hechos.get("scripts") or {}).keys()) or "`npm run build`"
        if "`npm test`" in doc:
            doc = doc.replace("`npm test`", f"{scripts_disp} (script `test` no declarado en manifiesto)")
            correcciones.append("Ajustada referencia a `npm test` (no declarado en manifiesto)")

    return doc, correcciones
