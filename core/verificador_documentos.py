"""
core/verificador_documentos.py — Capa 3: Verificador determinista post-generación.

Extrae identificadores técnicos estructurados (tablas SQL, entidades erDiagram,
dataclasses de dominio, rutas HTTP/OpenAPI, esquemas, roles de secuencia y módulos
de flujo/QA) desde los documentos generados y comprueba que existan en
`modelo_proyecto.json` (Capa 2) o en los parámetros explícitos de entrada.
Si detecta identificadores no respaldados, reporta los hallazgos y bloquea la entrega.
"""
from datetime import datetime
import json
from pathlib import Path
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

NOMBRE_ARCHIVO_REGISTRO_JSONL = "registro_generaciones.jsonl"

_EXT_ARCHIVOS_IGNORADAS = {
    "py", "sql", "md", "json", "yaml", "yml", "txt", "toml", "env",
    "ts", "tsx", "js", "jsx", "cs", "go", "rs", "java", "kt", "rb", "php",
}

_ACTORES_NEUTRALES = {
    "actor",
    "cliente",
    "cliente / actor externo",
    "usuario",
    "sistema",
}

_COMPONENTES_NEUTRALES = {
    "no definido",
    "no definido en los artefactos del proyecto",
    "sin componentes declarados",
    "capa de entrada",
    "persistencia",
    "persistencia / almacenamiento",
    "persistencia del proyecto",
    "dominio principal",
    "persistencia y concurrencia",
    "modulo",
    "moduloprincipal",
    "cliente",
    "clientes",
    "cliente / actor externo",
    "gateway",
    "bus de eventos",
    "capa de ingesta",
    "consumidores del modelo",
    "servicios del modelo",
    "capa de servicios",
    "servicio",
    "api",
    "presentacion",
    "presentación",
    "contratos",
}

_SCHEMAS_NEUTRALES = {
    "errorenvelope",
}

_COLUMNAS_ESTRUCTURALES_BASE = {
    "id",
    "creado_en",
    "actualizado_en",
    "estado",
    "nombre",
    "descripcion",
    "codigo",
}


def _ascii_sin_acentos(texto: str) -> str:
    """Normaliza caracteres acentuados a ASCII plano para comparación uniforme."""
    return unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")


def normalizar_clave_identificador(nombre: str) -> str:
    """Normaliza identificadores (CamelCase, snake_case, kebab-case) a una clave comparable."""
    limpio = re.sub(
        r"^(?:M[oó]dulo|Microservicio|Frontend\s*/\s*App|Paquete\s+Compartido)\s*:\s*",
        "",
        _ascii_sin_acentos(nombre).strip(),
        flags=re.IGNORECASE,
    )
    alnum = re.sub(r"[^a-z0-9]", "", limpio.lower())
    if len(alnum) > 4 and alnum.endswith("ces"):
        return alnum[:-3] + "z"
    if len(alnum) > 4 and alnum.endswith("es") and alnum[-3] not in "aeiou":
        return alnum[:-2]
    if len(alnum) > 4 and alnum.endswith("s"):
        return alnum[:-1]
    return alnum


def _variantes_identificador(nombre: str) -> Set[str]:
    """Genera formas normalizadas equivalentes de un identificador para comparación determinista."""
    raw = str(nombre or "").strip()
    if not raw:
        return set()
    limpio = re.sub(
        r"^(?:M[oó]dulo|Microservicio|Frontend\s*/\s*App|Paquete\s+Compartido)\s*:\s*",
        "",
        _ascii_sin_acentos(raw),
        flags=re.IGNORECASE,
    )
    snake = re.sub(r"[^a-z0-9]+", "_", limpio.lower()).strip("_")
    kebab = re.sub(r"[^a-z0-9]+", "-", limpio.lower()).strip("-")
    clave = normalizar_clave_identificador(limpio)
    formas_snake = {limpio.lower(), snake, kebab, clave}
    if snake and not snake.endswith("s"):
        formas_snake.add(snake + "s")
        formas_snake.add(snake + "es")
    if snake.endswith("s") and len(snake) > 2:
        formas_snake.add(snake[:-1])
    if len(snake) > 3 and snake.endswith("es") and snake[-3] not in "aeiou":
        formas_snake.add(snake[:-2])
    if len(snake) > 4 and snake.endswith("ces"):
        formas_snake.add(snake[:-3] + "z")
    variantes: Set[str] = set()
    for v in formas_snake:
        if v:
            variantes.add(v)
            compacta = re.sub(r"[^a-z0-9]", "", v)
            if compacta:
                variantes.add(compacta)
    return variantes


def _registrar_variantes(destino: Set[str], valores: Iterable[Any]) -> None:
    """Agrega al conjunto `destino` todas las variantes normalizadas de `valores`."""
    for val in valores:
        if val is not None and str(val).strip():
            destino.update(_variantes_identificador(str(val)))


def _normalizar_ruta_http(ruta: str) -> str:
    """Normaliza una ruta HTTP estandarizando placeholders `{...}` para comparación exacta."""
    clean = str(ruta or "").strip().split("?")[0].rstrip("/") or "/"
    return re.sub(r"\{[^}]+\}", "{param}", clean).lower()


def _segmentos_recurso_ruta(ruta: str) -> List[str]:
    """Extrae los segmentos de recurso no paramétricos y no versionados de una ruta HTTP."""
    segs = []
    for seg in str(ruta or "").split("/"):
        s = seg.strip()
        if not s or (s.startswith("{") and s.endswith("}")):
            continue
        if re.match(r"^(api|v\d+)$", s, re.IGNORECASE):
            continue
        segs.append(s)
    return segs


def _pascal_variantes_desde_nombre(nombre: str) -> Set[str]:
    """Genera variantes base de esquema OpenAPI derivadas de una tabla/entidad declarada."""
    base = re.sub(r"[^a-z0-9]", "", _ascii_sin_acentos(nombre).lower())
    if not base:
        return set()
    clave = normalizar_clave_identificador(nombre)
    formas = {base, clave}
    if len(base) > 4 and base.endswith("s"):
        formas.add(base[:-1])
    sal: Set[str] = set()
    for f in formas:
        if f:
            sal.update({f, f"{f}create", f"{f}update"})
    return sal


def construir_indice_modelo(
    modelo: Optional[Dict[str, Any]],
    extra_permitidos: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Construye el índice canónico de identificadores permitidos desde `modelo_proyecto.json`
    y cualquier lista explícita de entrada del usuario pasada al generador.
    """
    mod = modelo if isinstance(modelo, dict) else {}
    ext = extra_permitidos if isinstance(extra_permitidos, dict) else {}

    tablas: Set[str] = set()
    columnas: Set[str] = set(_COLUMNAS_ESTRUCTURALES_BASE)
    endpoints_exactos: Set[str] = set()
    endpoints_en_reglas: Set[str] = set()
    segmentos_endpoint: Set[str] = set()
    schemas: Set[str] = set(_SCHEMAS_NEUTRALES)
    roles: Set[str] = set(_ACTORES_NEUTRALES)
    componentes: Set[str] = set(_COMPONENTES_NEUTRALES)

    for tab in mod.get("tablas") or []:
        if not isinstance(tab, dict) or not tab.get("nombre"):
            continue
        t_nom = str(tab["nombre"]).strip()
        _registrar_variantes(tablas, [t_nom])
        schemas.update(_pascal_variantes_desde_nombre(t_nom))
        for col in tab.get("columnas") or []:
            if isinstance(col, dict) and col.get("nombre"):
                _registrar_variantes(columnas, [col["nombre"]])
        fks = tab.get("fks")
        if isinstance(fks, dict):
            _registrar_variantes(tablas, fks.values())
            _registrar_variantes(columnas, fks.keys())
        elif isinstance(fks, list):
            for fk in fks:
                if isinstance(fk, dict):
                    _registrar_variantes(tablas, [fk.get("tabla_destino")])
                    _registrar_variantes(columnas, [fk.get("columna")])

    for ent in mod.get("entidades") or []:
        if not isinstance(ent, dict) or not ent.get("nombre"):
            continue
        e_nom = str(ent["nombre"]).strip()
        _registrar_variantes(tablas, [e_nom])
        schemas.update(_pascal_variantes_desde_nombre(e_nom))
        _registrar_variantes(columnas, ent.get("atributos") or [])

    for ep in mod.get("endpoints") or []:
        if not isinstance(ep, dict) or not ep.get("ruta"):
            continue
        ruta = str(ep["ruta"]).strip()
        endpoints_exactos.add(_normalizar_ruta_http(ruta))
        _registrar_variantes(segmentos_endpoint, _segmentos_recurso_ruta(ruta))
        _registrar_variantes(tablas, ep.get("tags") or [])
        if ep.get("tabla_destino"):
            _registrar_variantes(tablas, [ep["tabla_destino"]])
        if ep.get("schema_ref"):
            sc_ref = str(ep["schema_ref"]).strip()
            if normalizar_clave_identificador(sc_ref) in tablas or not mod.get("schemas_api"):
                _registrar_variantes(schemas, [sc_ref])

    for sc in mod.get("schemas_api") or []:
        if isinstance(sc, dict) and sc.get("nombre"):
            _registrar_variantes(schemas, [sc["nombre"]])

    for rp in mod.get("roles_permisos") or []:
        if isinstance(rp, dict) and rp.get("rol"):
            _registrar_variantes(roles, [rp["rol"]])

    textos_reglas: List[str] = [str(r) for r in (mod.get("reglas_negocio") or []) if str(r).strip()]
    for r_det in mod.get("reglas_negocio_detalle") or []:
        if isinstance(r_det, dict) and r_det.get("texto"):
            textos_reglas.append(str(r_det["texto"]))
    for comp_txt in mod.get("componentes") or []:
        if isinstance(comp_txt, dict) and comp_txt.get("nombre"):
            textos_reglas.append(str(comp_txt["nombre"]))
    for txt_reg in textos_reglas:
        for m_reg_ep in re.finditer(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+`?(/[A-Za-z0-9_\-/{}]+)", txt_reg, re.IGNORECASE):
            ruta_reg = m_reg_ep.group(1).rstrip(").,;:`")
            if ruta_reg:
                endpoints_en_reglas.add(_normalizar_ruta_http(ruta_reg))
        for m_rn in re.finditer(r"\b((?:RN|RF|RNF|BR|R)[\-_]\d+)\b", txt_reg, re.IGNORECASE):
            _registrar_variantes(componentes, [m_rn.group(1)])
    for reg_d in mod.get("reglas_negocio_detalle") or []:
        if isinstance(reg_d, dict) and reg_d.get("id"):
            _registrar_variantes(componentes, [str(reg_d["id"])])

    for comp in mod.get("componentes") or []:
        if isinstance(comp, dict) and comp.get("nombre"):
            _registrar_variantes(componentes, [comp["nombre"]])

    stack_mod = mod.get("stack") if isinstance(mod.get("stack"), dict) else {}
    if stack_mod.get("cliente_datos_label"):
        _registrar_variantes(componentes, [stack_mod["cliente_datos_label"]])
    if ext.get("cliente_datos_label"):
        _registrar_variantes(componentes, [ext["cliente_datos_label"]])
    deps_ausentes: List[str] = []
    if stack_mod.get("tiene_manifiesto"):
        deps_ausentes.extend(str(d).strip() for d in (stack_mod.get("dependencias_ausentes") or []) if str(d).strip())
    for d_ext in ext.get("dependencias_ausentes") or []:
        if str(d_ext).strip() and str(d_ext).strip() not in deps_ausentes:
            deps_ausentes.append(str(d_ext).strip())

    for key_ext in ("tablas", "entidades", "recursos"):
        for val in ext.get(key_ext) or []:
            _registrar_variantes(tablas, [val])
            schemas.update(_pascal_variantes_desde_nombre(str(val)))
            _registrar_variantes(componentes, [val])

    for comp_ext in ext.get("componentes") or []:
        _registrar_variantes(componentes, [comp_ext])
        _registrar_variantes(tablas, [comp_ext])

    _registrar_variantes(columnas, ext.get("columnas") or [])
    _registrar_variantes(roles, ext.get("roles") or [])
    _registrar_variantes(schemas, ext.get("schemas") or [])
    for r_ext in ext.get("endpoints") or []:
        endpoints_exactos.add(_normalizar_ruta_http(str(r_ext)))
        _registrar_variantes(segmentos_endpoint, _segmentos_recurso_ruta(str(r_ext)))

    componentes.update(tablas)
    componentes.update(segmentos_endpoint)
    return {
        "tablas": tablas,
        "columnas": columnas,
        "endpoints_exactos": endpoints_exactos,
        "endpoints_en_reglas": endpoints_en_reglas,
        "segmentos_endpoint": segmentos_endpoint,
        "schemas": schemas,
        "roles": roles,
        "componentes": componentes,
        "dependencias_ausentes": deps_ausentes,
        "tiene_endpoints_modelo": bool(mod.get("endpoints")),
    }


def _es_etiqueta_estructural_neutra(etiqueta: str) -> bool:
    """Indica si una etiqueta de nodo corresponde a una envoltura arquitectónica neutra del generador."""
    low = str(etiqueta or "").strip().lower()
    if not low or low in _COMPONENTES_NEUTRALES:
        return True
    if re.match(r"^persistencia\s*\(\d+\s*tabla\(s\)\)$", low):
        return True
    if re.match(r"^api\s*\(/api/[a-z0-9_\-/]+\)$", low):
        return True
    return False


def _es_flowchart_de_actividades(lineas: List[str]) -> bool:
    """Distingue un diagrama operativo de actividades (pasos y decisiones) de uno de componentes."""
    if any(re.match(r"^\s*subgraph\b", l, re.IGNORECASE) for l in lineas):
        return False
    unido = "\n".join(lineas)
    return bool(
        re.search(r'\bInicio\(\[\s*"Inicio:', unido)
        or re.search(r'\bFin(?:OK|Error)?\(\[\s*"Fin:', unido)
        or re.search(r'\{\s*"¿', unido)
    )


def _extraer_labels_diagrama_componentes(bloque: str) -> List[str]:
    """Extrae etiquetas de todos los nodos en diagramas Mermaid `graph` o `flowchart` de arquitectura."""
    etiquetas: List[str] = []
    patrones_citados = (
        r'\b([A-Za-z_][A-Za-z0-9_]*)\[\(\s*"([^"]+)"\s*\)\]',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\(\[\s*"([^"]+)"\s*\]\)',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\{\{\s*"([^"]+)"\s*\}\}',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\(\(\s*"([^"]+)"\s*\)\)',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\[\[\s*"([^"]+)"\s*\]\]',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\[\s*"([^"]+)"\s*\]',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\(\s*"([^"]+)"\s*\)',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\{\s*"([^"]+)"\s*\}',
    )
    patrones_sin_comillas = (
        r'\b([A-Za-z_][A-Za-z0-9_]*)\[\(([^)"\]]+)\)\]',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\(\[([^\]"]+)\]\s*\)',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\{\{([^\}"]+)\}\}',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\[([^\]"\[\(]+)\]',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\(([^)"\(\[]+)\)',
        r'\b([A-Za-z_][A-Za-z0-9_]*)\{([^\}"\{]+)\}',
    )
    for idx, lin in enumerate((bloque or "").splitlines()):
        st = lin.strip()
        if idx == 0 or not st or st.startswith("%%"):
            continue
        if re.match(r"^(?:subgraph|end|style|classDef|class|click|linkStyle|direction)\b", st, re.IGNORECASE):
            continue
        trabajo = re.sub(r"\|[^|]*\|", " ", st)
        trabajo = re.sub(r'--\s*"[^"]*"\s*-->', " --> ", trabajo)
        trabajo = re.sub(r'-\.\s*"[^"]*"\s*\.->', " -.-> ", trabajo)
        trabajo = re.sub(r'==\s*"[^"]*"\s*==>', " ==> ", trabajo)

        hallados_linea: List[Tuple[int, str]] = []
        for pat in patrones_citados:
            for m in re.finditer(pat, trabajo):
                hallados_linea.append((m.start(), m.group(2).strip()))
            trabajo = re.sub(pat, r"\1", trabajo)
        for pat in patrones_sin_comillas:
            for m in re.finditer(pat, trabajo):
                hallados_linea.append((m.start(), m.group(2).strip()))
            trabajo = re.sub(pat, r"\1", trabajo)

        for _, lbl in sorted(hallados_linea, key=lambda x: x[0]):
            if lbl and not _es_etiqueta_estructural_neutra(lbl):
                etiquetas.append(lbl)
    return etiquetas


def _extraer_bloques_fenced(documento: str, lenguaje: str) -> List[str]:
    """Extrae el contenido de todos los bloques ```<lenguaje> ... ``` presentes en un Markdown."""
    patron = re.compile(rf"```{re.escape(lenguaje)}\s*\r?\n(.*?)```", re.DOTALL | re.IGNORECASE)
    return [m.group(1) for m in patron.finditer(documento or "")]


def extraer_identificadores_documento(
    documento: str,
    spec_openapi: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[str]]:
    """
    Extrae de forma determinista identificadores técnicos presentes en los artefactos generados:
    tablas SQL, entidades erDiagram, clases Python de dominio, rutas HTTP/OpenAPI, esquemas `$ref`,
    actores/roles de secuencia, módulos de flujo/QA y referencias FK en auditoría Red Team.
    """
    txt = str(documento or "")
    sql_bloques = _extraer_bloques_fenced(txt, "sql")
    sql_fuente = "\n".join(sql_bloques) if sql_bloques else (txt if re.search(r"^\s*CREATE\s+TABLE\b", txt, re.IGNORECASE | re.MULTILINE) else "")

    tablas_sql: List[str] = []
    if sql_fuente:
        for m in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:[\w.]+\.)?([A-Za-z_]\w*)", sql_fuente, re.IGNORECASE):
            tablas_sql.append(m.group(1))
        for m in re.finditer(r"\bREFERENCES\s+(?:[\w.]+\.)?([A-Za-z_]\w*)", sql_fuente, re.IGNORECASE):
            tablas_sql.append(m.group(1))

    tablas_er: List[str] = []
    roles_sec: List[str] = []
    participantes_sec: List[str] = []
    componentes_flujo: List[str] = []
    for bloque_m in _extraer_bloques_fenced(txt, "mermaid"):
        lineas_m = bloque_m.splitlines()
        primera = next((l.strip().lower() for l in lineas_m if l.strip()), "")
        if primera.startswith("erdiagram"):
            for lin in lineas_m:
                st = lin.strip()
                if not st or st.startswith("%%"):
                    continue
                m_ent = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\{", st)
                if m_ent:
                    tablas_er.append(m_ent.group(1))
                m_rel = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+[|o\}][|\-o\.]+[|o\{]\s+([A-Za-z_][A-Za-z0-9_]*)\s*:", st)
                if m_rel:
                    tablas_er.extend([m_rel.group(1), m_rel.group(2)])
        elif primera.startswith("sequencediagram"):
            for lin in lineas_m:
                st_l = lin.strip()
                m_act = re.match(r"^actor\s+\w+\s+as\s+([^\r\n]+?)\s*$", st_l, re.IGNORECASE)
                if m_act:
                    roles_sec.append(m_act.group(1).strip())
                    continue
                m_part = re.match(r"^participant\s+\w+\s+as\s+([^\r\n]+?)\s*$", st_l, re.IGNORECASE)
                if m_part:
                    lbl_p = m_part.group(1).strip()
                    if lbl_p and not _es_etiqueta_estructural_neutra(lbl_p):
                        participantes_sec.append(lbl_p)
        elif primera.startswith(("graph", "flowchart")):
            if not _es_flowchart_de_actividades(lineas_m):
                componentes_flujo.extend(_extraer_labels_diagrama_componentes(bloque_m))

    dataclasses_py: List[str] = []
    if re.search(r"##\s*\d*\.?\s*Modelos\s+de\s+Dominio", txt, re.IGNORECASE):
        for bloque_py in _extraer_bloques_fenced(txt, "python"):
            for m_cls in re.finditer(r"^\s*class\s+([A-Za-z_]\w*)\s*:", bloque_py, re.MULTILINE):
                dataclasses_py.append(m_cls.group(1))

    endpoints_rutas: List[str] = []
    schemas_api: List[str] = []
    oa_specs: List[Dict[str, Any]] = []
    if isinstance(spec_openapi, dict) and isinstance(spec_openapi.get("paths"), dict):
        oa_specs.append(spec_openapi)
    for bloque_js in _extraer_bloques_fenced(txt, "json"):
        try:
            obj = json.loads(bloque_js)
            if isinstance(obj, dict) and isinstance(obj.get("paths"), dict):
                oa_specs.append(obj)
        except Exception:
            pass

    for oa in oa_specs:
        endpoints_rutas.extend(str(p) for p in (oa.get("paths") or {}).keys())
        schemas_dict = (oa.get("components") or {}).get("schemas") if isinstance(oa.get("components"), dict) else {}
        if isinstance(schemas_dict, dict):
            schemas_api.extend(str(k) for k in schemas_dict.keys())
        oa_str = json.dumps(oa, ensure_ascii=False)
        schemas_api.extend(re.findall(r"#/components/schemas/([A-Za-z_][A-Za-z0-9_]*)", oa_str))

    txt_sin_alertas = "\n".join(l for l in txt.splitlines() if not l.lstrip().startswith("- [ALERTA]"))
    for m_ep in re.finditer(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+`?(/[A-Za-z0-9_\-/{}]+)", txt_sin_alertas):
        endpoints_rutas.append(m_ep.group(1).rstrip(").,;:`"))
    for m_sc in re.finditer(r"#/components/schemas/([A-Za-z_][A-Za-z0-9_]*)", txt_sin_alertas):
        schemas_api.append(m_sc.group(1))

    en_tabla_qa = False
    for lin in txt.splitlines():
        st = lin.strip()
        if re.match(r"^###\s+11\.1\b|^####\s+B\.\s+Asignación\s+de\s+Módulos", st, re.IGNORECASE):
            en_tabla_qa = True
            continue
        if en_tabla_qa and st.startswith("##"):
            en_tabla_qa = False
            continue
        if en_tabla_qa and st.startswith("|"):
            m_fila = re.match(r"^\|\s*\*\*([^*|]+)\*\*\s*\|", st)
            if m_fila:
                mod_qa = m_fila.group(1).strip()
                if mod_qa.lower() not in _COMPONENTES_NEUTRALES:
                    componentes_flujo.append(mod_qa)

    fks_red_team: List[str] = []
    for m_rt in re.finditer(r"Integridad Referencial\s+—\s+`([A-Za-z_]\w*)\.[A-Za-z_]\w*`\s*->\s*`([A-Za-z_]\w*)`", txt):
        fks_red_team.extend([m_rt.group(1), m_rt.group(2)])
    for m_rt2 in re.finditer(r"\[Esquema FK\][^`\n]*`([A-Za-z_]\w*)\.[A-Za-z_]\w*`[^`\n]*`([A-Za-z_]\w*)`", txt):
        fks_red_team.extend([m_rt2.group(1), m_rt2.group(2)])

    def _dedup(items: List[str]) -> List[str]:
        vistos: Set[str] = set()
        out: List[str] = []
        for x in items:
            if x and x not in vistos:
                vistos.add(x)
                out.append(x)
        return out

    return {
        "tablas_sql": _dedup(tablas_sql),
        "tablas_er": _dedup(tablas_er),
        "dataclasses_py": _dedup(dataclasses_py),
        "endpoints_rutas": _dedup(endpoints_rutas),
        "schemas_api": _dedup(schemas_api),
        "roles": _dedup(roles_sec),
        "participantes_secuencia": _dedup(participantes_sec),
        "componentes_flujo": _dedup(componentes_flujo),
        "fks_red_team": _dedup(fks_red_team),
    }


def _identificador_en_indice(ident: str, permitidos: Set[str]) -> bool:
    """Comprueba si alguna variante normalizada del identificador existe en el conjunto permitido."""
    vars_id = _variantes_identificador(ident)
    return bool(vars_id & permitidos)


def _encontrar_dependencia_ausente(texto: str, deps_ausentes: Iterable[str]) -> Optional[str]:
    """Retorna la primera dependencia ausente del manifiesto citada dentro de `texto`, o None."""
    txt_low = str(texto or "").lower()
    if not txt_low:
        return None
    for dep in deps_ausentes:
        d_str = str(dep or "").strip()
        if not d_str:
            continue
        patron = rf"(?:^|(?<![a-z0-9_])){re.escape(d_str.lower())}(?:$|(?![a-z0-9_]))"
        if re.search(patron, txt_low):
            return d_str
        if d_str.lower() == "prisma orm" and re.search(r"(?:^|(?<![a-z0-9_]))prisma(?:$|(?![a-z0-9_]))", txt_low):
            return d_str
    return None


def _componente_respaldado_en_indice(
    ident: str,
    permitidos: Set[str],
    roles_ok: Set[str],
    deps_ausentes: Iterable[str] = (),
    categoria_error: str = "componente_o_modulo",
) -> Tuple[bool, str]:
    """
    Valida que una etiqueta de nodo o participante Mermaid esté respaldada por el modelo
    y no referencie tecnologías listadas como ausentes en el manifiesto del proyecto.
    """
    dep_prohibida = _encontrar_dependencia_ausente(ident, deps_ausentes)
    if dep_prohibida:
        return (
            False,
            f"Nodo o componente '{ident}' referencia tecnología ausente en el manifiesto: '{dep_prohibida}'.",
        )
    if _es_etiqueta_estructural_neutra(ident):
        return True, ""
    universo_comp = permitidos | roles_ok
    if _identificador_en_indice(ident, universo_comp):
        return True, ""
    if "," in ident and "(" not in ident:
        partes_rol = [p.strip() for p in ident.split(",") if p.strip()]
        if partes_rol and all(_identificador_en_indice(p, roles_ok) for p in partes_rol):
            return True, ""
    m_base = re.match(r"^([^(]+?)\s*\(([^)]+)\)\s*$", str(ident or "").strip())
    if m_base:
        base_nom = m_base.group(1).strip()
        if base_nom and (_es_etiqueta_estructural_neutra(base_nom) or _identificador_en_indice(base_nom, universo_comp)):
            return True, ""
    return False, f"Identificador no respaldado por el modelo [{categoria_error}]: '{ident}'."


def verificar_documento_contra_modelo(
    documento: str,
    modelo: Optional[Dict[str, Any]],
    *,
    extra_permitidos: Optional[Dict[str, Any]] = None,
    spec_openapi: Optional[Dict[str, Any]] = None,
    strict_endpoints_modelo: bool = False,
) -> Tuple[bool, List[str], Dict[str, List[str]]]:
    """
    Capa 3: Comprueba que todo identificador técnico extraído del documento generado
    exista en `modelo_proyecto.json` (o en las entradas explícitas autorizadas).
    Retorna `(es_valido, errores, identificadores_extraidos)`.
    """
    indice = construir_indice_modelo(modelo, extra_permitidos=extra_permitidos)
    extraidos = extraer_identificadores_documento(documento, spec_openapi=spec_openapi)
    errores: List[str] = []
    deps_ausentes = indice.get("dependencias_ausentes") or []

    pares_tabla = (
        ("tabla_sql", extraidos["tablas_sql"], indice["tablas"]),
        ("entidad_er", extraidos["tablas_er"], indice["tablas"]),
        ("modelo_dominio", extraidos["dataclasses_py"], indice["tablas"]),
        ("referencia_fk_red_team", extraidos["fks_red_team"], indice["tablas"]),
        ("schema_api", extraidos["schemas_api"], indice["schemas"]),
    )
    for categoria, lista_ids, conj_ok in pares_tabla:
        for ident in lista_ids:
            if not _identificador_en_indice(ident, conj_ok):
                errores.append(
                    f"Identificador no respaldado por el modelo [{categoria}]: '{ident}'."
                )

    for rol_id in extraidos["roles"]:
        dep_rol = _encontrar_dependencia_ausente(rol_id, deps_ausentes)
        if dep_rol:
            errores.append(f"Actor '{rol_id}' referencia tecnología ausente en el manifiesto: '{dep_rol}'.")
            continue
        partes_r = [p.strip() for p in rol_id.split(",") if p.strip()] if "," in rol_id else [rol_id]
        if not (partes_r and all(_identificador_en_indice(p, indice["roles"]) for p in partes_r)):
            errores.append(f"Identificador no respaldado por el modelo [rol]: '{rol_id}'.")

    for part_id in extraidos.get("participantes_secuencia") or []:
        ok_p, msg_p = _componente_respaldado_en_indice(
            part_id,
            indice["componentes"] | indice["tablas"],
            indice["roles"],
            deps_ausentes=deps_ausentes,
            categoria_error="participante_secuencia",
        )
        if not ok_p:
            errores.append(msg_p)

    for comp_id in extraidos["componentes_flujo"]:
        ok_c, msg_c = _componente_respaldado_en_indice(
            comp_id,
            indice["componentes"],
            indice["roles"],
            deps_ausentes=deps_ausentes,
            categoria_error="componente_o_modulo",
        )
        if not ok_c:
            errores.append(msg_c)

    endpoints_ext = extraidos["endpoints_rutas"]
    permitir_derivados_recurso = not strict_endpoints_modelo and not (
        indice["tiene_endpoints_modelo"] and not (extra_permitidos or {}).get("recursos")
    )
    for ruta in endpoints_ext:
        ruta_norm = _normalizar_ruta_http(ruta)
        if ruta_norm in indice["endpoints_exactos"]:
            continue
        if not strict_endpoints_modelo and ruta_norm in indice.get("endpoints_en_reglas", set()):
            continue
        if permitir_derivados_recurso:
            segs = _segmentos_recurso_ruta(ruta)
            if segs and any(_identificador_en_indice(s, indice["tablas"]) or _identificador_en_indice(s, indice["componentes"]) for s in segs):
                continue
        errores.append(
            f"Identificador no respaldado por el modelo [endpoint]: '{ruta}'."
        )

    return len(errores) == 0, errores, extraidos


def _familia_tipo_sql(tipo_sql: str) -> str:
    """Clasifica un tipo SQL a su familia JSON/OpenAPI comparable ('integer', 'number', 'boolean', 'string', 'json', '')."""
    t = re.sub(r"\(.*?\)", "", str(tipo_sql or "").strip().lower())
    tok = t.split()[0] if t.split() else ""
    if tok in {"json", "jsonb"}:
        return "json"
    if tok in {"bool", "boolean"}:
        return "boolean"
    if tok in {"int", "integer", "bigint", "smallint", "tinyint", "serial", "bigserial", "smallserial"}:
        return "integer"
    if tok in {"numeric", "decimal", "float", "double", "real", "money"}:
        return "number"
    if tok in {"varchar", "char", "character", "text", "uuid", "date", "time", "timestamp", "timestamptz", "string"}:
        return "string"
    return ""


def _tipos_compatibles_sql_openapi(tipo_sql: str, tipo_oa: str) -> bool:
    """Determina si un tipo SQL es compatible con el tipo declarado en OpenAPI."""
    fam_sql = _familia_tipo_sql(tipo_sql)
    fam_oa = str(tipo_oa or "").strip().lower()
    if not fam_sql or not fam_oa:
        return True
    if fam_sql == "json":
        return fam_oa in {"string", "object", "array"}
    if fam_sql == "integer":
        return fam_oa in {"integer", "number"}
    return fam_sql == fam_oa


def _extraer_esquemas_disco_con_errores(ruta_dir: Optional[Path]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Lee archivos OpenAPI (.json/.yaml) en disco devolviendo esquemas tipados y errores de sintaxis/$ref."""
    from core.hechos_proyecto import extraer_openapi_desde_texto

    esquemas: List[Dict[str, Any]] = []
    errores: List[str] = []
    if not ruta_dir or not ruta_dir.exists() or not ruta_dir.is_dir():
        return esquemas, errores

    archivos_oa = (
        list(ruta_dir.glob("*openapi*.json"))
        + list(ruta_dir.glob("*swagger*.json"))
        + list(ruta_dir.glob("*openapi*.yaml"))
        + list(ruta_dir.glob("*openapi*.yml"))
        + list(ruta_dir.glob("*swagger*.yaml"))
        + list(ruta_dir.glob("*swagger*.yml"))
    )
    vistos_p: Set[Path] = set()
    for arch in archivos_oa[:8]:
        if arch in vistos_p or not arch.is_file():
            continue
        vistos_p.add(arch)
        try:
            raw = arch.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if arch.suffix.lower() == ".json":
            try:
                data = json.loads(raw)
            except Exception:
                errores.append(f"JSON inválido en contrato de API `{arch.name}`.")
                continue
            if isinstance(data, dict):
                sc_dict = (data.get("components") or {}).get("schemas") if isinstance(data.get("components"), dict) else {}
                sc_names = set(sc_dict.keys()) if isinstance(sc_dict, dict) else set()
                for ref in re.findall(r"#/components/schemas/([A-Za-z_][A-Za-z0-9_]*)", raw):
                    if ref not in sc_names and ref != "ErrorEnvelope":
                        errores.append(f"Referencia `$ref` no resuelta en `{arch.name}`: `#/components/schemas/{ref}`.")
        _, scs = extraer_openapi_desde_texto(raw, archivo_origen=arch.name)
        esquemas.extend(scs)
    return esquemas, errores


def _normalizar_tipo_clave_fk(tipo_raw: str) -> str:
    """Normaliza tipos SQL/modelo de llaves PK y FK para verificar compatibilidad estricta."""
    limpio = re.sub(r"\(.*?\)", "", str(tipo_raw or "").strip().lower())
    partes = [p for p in re.split(r"[\s,]+", limpio) if p]
    if not partes:
        return ""
    tok = partes[0]
    if tok == "uuid":
        return "uuid"
    if tok in {"bigint", "bigserial", "int8"}:
        return "bigint"
    if tok in {"int", "integer", "serial", "int4", "smallint", "smallserial", "int2", "tinyint"}:
        return "int"
    if tok in {"varchar", "character", "char", "nvarchar", "text", "string"}:
        return "string"
    if tok in {"numeric", "decimal", "money"}:
        return "numeric"
    return tok


def _tipos_fk_pk_compatibles(tipo_fk: str, tipo_pk: str) -> bool:
    """Comprueba que el tipo de la FK coincida con el tipo de la clave referenciada."""
    norm_fk = _normalizar_tipo_clave_fk(tipo_fk)
    norm_pk = _normalizar_tipo_clave_fk(tipo_pk)
    if not norm_fk or not norm_pk:
        return True
    return norm_fk == norm_pk


def _verificar_fks_sql_y_modelo(
    ruta_dir: Optional[Path],
    tablas_mod: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Comprueba que todas las FKs resuelvan a tablas existentes y coincidan en tipo con la clave referenciada."""
    from core.hechos_proyecto import extraer_bloques_codigo_md, extraer_tablas_desde_texto_sql

    tablas_conocidas: Set[str] = set()
    cols_por_tabla: Dict[str, Dict[str, str]] = {}
    pk_col_por_tabla: Dict[str, str] = {}
    nombre_real_tabla: Dict[str, str] = {}
    fk_edges: List[Tuple[str, str, str, str, str]] = []
    edges_vistos: Set[Tuple[str, str, str]] = set()
    sql_texts: List[Tuple[str, str]] = []
    errores: List[str] = []
    vistos_err: Set[str] = set()

    def _registrar_tabla_en_indice(tab: Dict[str, Any], fuente: str) -> None:
        t_nom = str(tab.get("nombre") or "").strip()
        if not t_nom:
            return
        t_low = t_nom.lower()
        tablas_conocidas.add(t_low)
        nombre_real_tabla.setdefault(t_low, t_nom)
        cols_map = cols_por_tabla.setdefault(t_low, {})
        for col in tab.get("columnas") or []:
            if not isinstance(col, dict) or not col.get("nombre"):
                continue
            c_nom = str(col["nombre"]).strip()
            c_low = c_nom.lower()
            c_tipo = str(col.get("tipo") or "").strip()
            if c_tipo and c_low not in cols_map:
                cols_map[c_low] = c_tipo
            es_pk = bool(col.get("pk")) or str(col.get("tag") or "").upper() == "PK"
            if es_pk and t_low not in pk_col_por_tabla:
                pk_col_por_tabla[t_low] = c_nom
        if t_low not in pk_col_por_tabla and "id" in cols_map:
            pk_col_por_tabla[t_low] = "id"

        fk_dest_cols = tab.get("fk_col_destinos") if isinstance(tab.get("fk_col_destinos"), dict) else {}
        fks_raw = tab.get("fks")
        pares: List[Tuple[str, str, str]] = []
        if isinstance(fks_raw, dict):
            for k, v in fks_raw.items():
                if k and v:
                    pares.append((str(k), str(v), str(fk_dest_cols.get(str(k).lower()) or "")))
        elif isinstance(fks_raw, list):
            for fk in fks_raw:
                if isinstance(fk, dict) and fk.get("columna") and fk.get("tabla_destino"):
                    pares.append((
                        str(fk["columna"]),
                        str(fk["tabla_destino"]),
                        str(fk.get("columna_destino") or ""),
                    ))
        for col_fk, dest, dest_col in pares:
            clave_e = (t_low, col_fk.lower(), dest.lower())
            if clave_e not in edges_vistos:
                edges_vistos.add(clave_e)
                fk_edges.append((fuente, t_nom, col_fk, dest, dest_col))

    if ruta_dir and ruta_dir.exists() and ruta_dir.is_dir():
        from core.migraciones_sql import descubrir_archivos_migraciones_sql, reducir_migraciones_ddl

        bloques_dir: List[Tuple[str, str, int]] = []
        tiene_drops_dir = False
        for sql_f in descubrir_archivos_migraciones_sql(ruta_dir, max_archivos=80):
            try:
                txt = sql_f.read_text(encoding="utf-8", errors="ignore")
                rel_nom = str(sql_f.relative_to(ruta_dir)).replace("\\", "/")
            except Exception:
                continue
            bloques_dir.append((rel_nom, txt, 1))
            if re.search(r"\bDROP\s+(?:TABLE|COLUMN|CONSTRAINT)\b", txt, re.IGNORECASE):
                tiene_drops_dir = True
        if bloques_dir:
            res_dir = reducir_migraciones_ddl(bloques_dir)
            for t_sql in res_dir["tablas"]:
                fuente_t = str((t_sql.get("origen") or {}).get("archivo") or bloques_dir[0][0])
                _registrar_tabla_en_indice(t_sql, fuente_t)
            if not tiene_drops_dir:
                for rel_nom, txt, _ in bloques_dir:
                    sql_texts.append((rel_nom, txt))

        prefijos_salida = ("blueprint_", "plan_refactorizacion_", "modelo_datos_", "contrato_api_", "informe_verificacion_")
        for md_f in sorted(ruta_dir.glob("*.md"))[:10]:
            nom_low = md_f.name.lower()
            if nom_low == "readme.md" or nom_low.startswith(prefijos_salida):
                continue
            try:
                raw_md = md_f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for bl in extraer_bloques_codigo_md(raw_md, archivo_origen=md_f.name):
                if bl["lenguaje"] == "sql" or (not bl["lenguaje"] and re.search(r"\bCREATE\s+TABLE\b", bl["contenido"], re.IGNORECASE)):
                    sql_texts.append((md_f.name, bl["contenido"]))
                    tabs_md, _ = extraer_tablas_desde_texto_sql(bl["contenido"], archivo_origen=md_f.name, linea_base=bl["linea_inicio"])
                    for t_md in tabs_md:
                        _registrar_tabla_en_indice(t_md, md_f.name)

    for tab in tablas_mod:
        _registrar_tabla_en_indice(tab, "modelo")

    total_fks = len(fk_edges)
    for fuente, t_nom, col_fk, dest, dest_col in fk_edges:
        dest_low = dest.lower()
        t_low = t_nom.lower()
        if dest_low not in tablas_conocidas:
            clave_err = f"missing:{dest_low}"
            if clave_err not in vistos_err:
                vistos_err.add(clave_err)
                errores.append(
                    f"Referencia FK sin tabla destino en `{fuente}`: `{t_nom}.{col_fk}` apunta a `{dest}`, no declarada en el esquema."
                )
            continue

        dest_col_real = dest_col or pk_col_por_tabla.get(dest_low) or "id"
        tipo_fk = cols_por_tabla.get(t_low, {}).get(col_fk.lower(), "")
        tipo_pk = cols_por_tabla.get(dest_low, {}).get(dest_col_real.lower(), "")
        if tipo_fk and tipo_pk and not _tipos_fk_pk_compatibles(tipo_fk, tipo_pk):
            clave_tipo_err = f"type:{t_low}.{col_fk.lower()}->{dest_low}.{dest_col_real.lower()}"
            if clave_tipo_err not in vistos_err:
                vistos_err.add(clave_tipo_err)
                errores.append(
                    f"Inconsistencia de tipos FK -> clave referenciada en `{fuente}`: "
                    f"`{t_nom}.{col_fk}` ({tipo_fk}) apunta a `{dest}.{dest_col_real}` ({tipo_pk})."
                )

    for nom_sql, txt in sql_texts:
        for ref in re.finditer(r"REFERENCES\s+(?:[\w.]+\.)?(\w+)", txt, re.IGNORECASE):
            dest = ref.group(1).lower()
            if tablas_conocidas and dest not in tablas_conocidas:
                clave_err = f"missing:{dest}"
                if clave_err not in vistos_err:
                    vistos_err.add(clave_err)
                    total_fks += 1
                    errores.append(
                        f"Referencia externa o tabla faltante en `{nom_sql}`: `REFERENCES {dest}` no está declarada en el esquema."
                    )

    if not sql_texts and not tablas_mod:
        return None

    evidencia = (
        f"{len(tablas_conocidas)} tabla(s), {total_fks} referencia(s) FK evaluadas"
        if not errores
        else f"{len(errores)} error(es) de integridad o tipo en FKs"
    )
    return {
        "id": "integridad_fk_tablas",
        "nombre": "Referencias FK entre tablas",
        "estado": "FALLO" if errores else "OK",
        "evidencia": evidencia,
        "errores": errores,
    }


def _verificar_contratos_openapi_y_modelo(
    ruta_dir: Optional[Path],
    tablas_mod: List[Dict[str, Any]],
    entidades_mod: List[Dict[str, Any]],
    endpoints_mod: List[Dict[str, Any]],
    schemas_mod: List[Dict[str, Any]],
    esquemas_disco: List[Dict[str, Any]],
    errs_oa_disco: List[str],
) -> Optional[Dict[str, Any]]:
    """Verifica validez sintáctica OpenAPI, resolución de esquemas/$ref y tabla_destino contra el modelo."""
    tiene_oa_disco = bool(esquemas_disco or errs_oa_disco or (
        ruta_dir and ruta_dir.exists() and (
            list(ruta_dir.glob("*openapi*.json")) + list(ruta_dir.glob("*openapi*.yaml")) + list(ruta_dir.glob("*openapi*.yml"))
        )
    ))
    if not tiene_oa_disco and not endpoints_mod and not schemas_mod:
        return None

    errores: List[str] = list(errs_oa_disco)
    tablas_low = {str(t["nombre"]).lower() for t in tablas_mod}
    claves_tablas = {normalizar_clave_identificador(t["nombre"]) for t in tablas_mod} | {
        normalizar_clave_identificador(e["nombre"]) for e in entidades_mod
    }
    schemas_all = list(schemas_mod) + [s for s in esquemas_disco if s.get("nombre")]
    schemas_low = {str(s["nombre"]).lower() for s in schemas_all if s.get("nombre")}

    for ep in endpoints_mod:
        met = str(ep.get("metodo") or "GET").upper()
        ruta = str(ep.get("ruta") or "")
        t_dest = str(ep.get("tabla_destino") or "").strip()
        if t_dest and tablas_low and t_dest.lower() not in tablas_low:
            errores.append(
                f"Endpoint `{met} {ruta}` referencia `tabla_destino` `{t_dest}` inexistente en `tablas`."
            )
        for k_sc in ("schema_entrada", "schema_salida", "schema_ref"):
            sc_ref = str(ep.get(k_sc) or "").strip()
            if not sc_ref:
                continue
            sc_in_schemas = sc_ref.lower() in schemas_low
            sc_en_tablas = normalizar_clave_identificador(sc_ref) in claves_tablas
            if (schemas_low and not sc_in_schemas) or (not schemas_low and claves_tablas and not sc_en_tablas):
                errores.append(
                    f"Esquema de API faltante para `{met} {ruta}`: `{sc_ref}` no existe en esquemas/tablas del modelo."
                )

    evidencia = (
        f"{len(endpoints_mod)} endpoint(s), {len(schemas_low)} esquema(s) verificados"
        if not errores
        else f"{len(errores)} error(es) en contratos OpenAPI/referencias"
    )
    return {
        "id": "contratos_openapi_y_esquemas",
        "nombre": "Contratos OpenAPI y referencias de esquemas",
        "estado": "FALLO" if errores else "OK",
        "evidencia": evidencia,
        "errores": errores,
    }


def _verificar_coherencia_tipos_sql_openapi(
    tablas_mod: List[Dict[str, Any]],
    schemas_mod: List[Dict[str, Any]],
    esquemas_disco: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Compara tipos de columna SQL contra propiedades de esquemas OpenAPI equivalentes."""
    if not tablas_mod:
        return None

    tablas_por_clave: Dict[str, Dict[str, Any]] = {}
    for tab in tablas_mod:
        for var_t in _variantes_identificador(tab["nombre"]):
            tablas_por_clave.setdefault(var_t, tab)

    esquemas_todos = list(schemas_mod) + list(esquemas_disco)
    errores: List[str] = []
    campos_verificados = 0
    vistas: Set[Tuple[str, str, str]] = set()

    for sc in esquemas_todos:
        sc_nom = str(sc.get("nombre") or "").strip()
        if not sc_nom or sc_nom == "ErrorEnvelope":
            continue
        base_nom = re.sub(r"(?:Create|Update|Entrada|Salida|DTO)$", "", sc_nom, flags=re.IGNORECASE)
        tab_match = next(
            (tablas_por_clave[v] for v in _variantes_identificador(base_nom) if v in tablas_por_clave),
            None,
        )
        if not tab_match:
            continue

        cols_sql = {
            str(c["nombre"]).lower(): str(c.get("tipo") or "")
            for c in (tab_match.get("columnas") or [])
            if isinstance(c, dict) and c.get("nombre") and c.get("tipo")
        }
        props_raw = sc.get("propiedades") or []
        if not isinstance(props_raw, list) or not cols_sql:
            continue

        for prop in props_raw:
            if not isinstance(prop, dict) or not prop.get("nombre") or not prop.get("tipo"):
                continue
            p_nom = str(prop["nombre"]).lower()
            if p_nom not in cols_sql:
                continue
            t_sql = cols_sql[p_nom]
            t_oa = str(prop["tipo"])
            campos_verificados += 1
            if not _tipos_compatibles_sql_openapi(t_sql, t_oa):
                clave_e = (tab_match["nombre"], p_nom, t_oa)
                if clave_e not in vistas:
                    vistas.add(clave_e)
                    errores.append(
                        f"Inconsistencia de tipos en `{tab_match['nombre']}.{p_nom}`: SQL declara `{t_sql}` vs esquema OpenAPI `{sc_nom}` declara `{t_oa}`."
                    )

    if campos_verificados == 0:
        return None

    evidencia = (
        f"{campos_verificados} campo(s) coherentes entre SQL y OpenAPI"
        if not errores
        else f"{len(errores)} incompatibilidad(es) de tipo SQL <-> OpenAPI"
    )
    return {
        "id": "coherencia_tipos_sql_openapi",
        "nombre": "Coherencia de tipos SQL <-> OpenAPI",
        "estado": "FALLO" if errores else "OK",
        "evidencia": evidencia,
        "errores": errores,
    }


def _verificar_coherencia_stack(
    modelo: Dict[str, Any],
    stack_declarado: str,
) -> Optional[Dict[str, Any]]:
    """Verifica coherencia entre el stack declarado y dependencias verificadas en manifiestos."""
    stack_mod = modelo.get("stack") if isinstance(modelo.get("stack"), dict) else {}
    st_decl = str(stack_declarado or "").strip()
    if not stack_mod.get("tiene_manifiesto") or not st_decl or st_decl.lower() == "auto" or "no definido" in st_decl.lower():
        return None

    ausentes = [str(d).strip() for d in (stack_mod.get("dependencias_ausentes") or []) if str(d).strip()]
    errores = [
        f"Stack declarado `{st_decl}` referencia dependencia ausente en manifiesto: `{dep}`."
        for dep in ausentes
        if re.search(rf"\b{re.escape(dep.lower())}\b", st_decl.lower())
    ]
    manifiestos = ", ".join(stack_mod.get("manifiestos_leidos") or []) or "manifiesto del proyecto"
    return {
        "id": "coherencia_stack_manifiestos",
        "nombre": "Coherencia de stack contra manifiestos",
        "estado": "FALLO" if errores else "OK",
        "evidencia": f"Validado contra {manifiestos}" if not errores else f"{len(errores)} discrepancia(s) con manifiesto",
        "errores": errores,
    }


_TOKENS_ENVOLTORIO_COMPONENTE = {
    "modulo", "module", "servicio", "service", "servicios", "services",
    "microservicio", "controlador", "controller", "controllers",
    "repositorio", "repository", "repo", "gestor", "manager",
    "motor", "engine", "adaptador", "adapter", "handler",
    "capa", "layer", "base", "core", "api", "app", "apps",
    "pkg", "packages", "paquete", "dto", "dtos", "sql", "db",
    "rest", "http", "web", "ui", "wasm", "clean", "arch", "webapi",
}

_STOPWORDS_COMPONENTE = {
    "de", "del", "la", "las", "el", "los", "en", "con", "por", "para", "y", "o", "a", "al",
}

_RAICES_TRANSVERSALES_INFRA: Set[str] = {
    normalizar_clave_identificador(x)
    for x in (
        "auth", "autenticacion", "autenticar", "login", "ingreso", "acceso",
        "token", "sesion", "sesiones", "seguridad", "permiso", "rol",
        "gateway", "bff", "proxy", "enrutador", "ingesta", "entrada",
        "admin", "administracion", "panel", "perfil", "dashboard",
        "almacenamiento", "storage", "archivo", "archivos",
        "notificacion", "notificador", "alerta", "correo", "mensajeria",
        "reporte", "auditoria", "trazabilidad", "monitoreo", "metrica",
        "configuracion", "config", "comun", "shared", "common", "contrato", "contracts",
        "pantalla", "inicio", "vista", "estado", "local", "cliente", "frontend", "movil",
        "main", "consulta", "tramite", "recurso",
    )
}


def _construir_semillas_trazabilidad_dominio(
    modelo: Dict[str, Any],
    ruta_dir: Optional[Path] = None,
) -> Set[str]:
    """Reúne todas las claves normalizadas de tablas, columnas, entidades, endpoints, reglas y archivos reales."""
    semillas: Set[str] = set()
    for tab in modelo.get("tablas") or []:
        if not isinstance(tab, dict) or not tab.get("nombre"):
            continue
        _registrar_variantes(semillas, [tab["nombre"]])
        for col in tab.get("columnas") or []:
            if isinstance(col, dict) and col.get("nombre"):
                _registrar_variantes(semillas, [col["nombre"]])
    for ent in modelo.get("entidades") or []:
        if not isinstance(ent, dict) or not ent.get("nombre"):
            continue
        _registrar_variantes(semillas, [ent["nombre"]])
        _registrar_variantes(semillas, ent.get("atributos") or [])
    for ep in modelo.get("endpoints") or []:
        if not isinstance(ep, dict) or not ep.get("ruta"):
            continue
        _registrar_variantes(semillas, _segmentos_recurso_ruta(str(ep["ruta"])))
        _registrar_variantes(semillas, ep.get("tags") or [])
        if ep.get("schema_ref"):
            _registrar_variantes(semillas, [ep["schema_ref"]])
        for w_ep in re.findall(r"[A-Za-zÁÉÍÓÚáéíóúÑñ0-9_]{3,}", str(ep.get("resumen") or "")):
            _registrar_variantes(semillas, [w_ep])
    for sc in modelo.get("schemas_api") or []:
        if isinstance(sc, dict) and sc.get("nombre"):
            _registrar_variantes(semillas, [sc["nombre"]])
    for rp in modelo.get("roles_permisos") or []:
        if isinstance(rp, dict) and rp.get("rol"):
            _registrar_variantes(semillas, [rp["rol"]])
            _registrar_variantes(semillas, rp.get("permisos") or [])

    textos_dominio: List[str] = [
        str(modelo.get("nombre_proyecto") or ""),
        str(modelo.get("descripcion") or ""),
        str((modelo.get("stack") or {}).get("verificado") or ""),
    ]
    textos_dominio.extend(str(r) for r in (modelo.get("reglas_negocio") or []) if r)
    for r_det in modelo.get("reglas_negocio_detalle") or []:
        if isinstance(r_det, dict) and r_det.get("texto"):
            textos_dominio.append(str(r_det["texto"]))
    for txt_d in textos_dominio:
        for w_dom in re.findall(r"[A-Za-zÁÉÍÓÚáéíóúÑñ0-9_]{3,}", txt_d):
            _registrar_variantes(semillas, [w_dom])

    if ruta_dir and isinstance(ruta_dir, Path) and ruta_dir.exists() and ruta_dir.is_dir():
        ignorados = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target", "bin", "obj"}
        prefijos_gen = (
            "blueprint_", "modelo_datos_", "contrato_api_", "plan_refactorizacion_",
            "informe_verificacion_", "modelo_proyecto", "estado_diseno", "registro_generaciones",
        )
        try:
            conteo = 0
            for p_item in sorted(ruta_dir.rglob("*")):
                if conteo >= 150:
                    break
                if any(part in ignorados for part in p_item.parts):
                    continue
                stem_low = p_item.stem.lower()
                if stem_low.startswith(prefijos_gen):
                    continue
                _registrar_variantes(semillas, [p_item.stem])
                conteo += 1
        except OSError:
            pass
    return semillas


def componente_tiene_trazabilidad_modelo(
    nombre_comp: str,
    modelo: Optional[Dict[str, Any]],
    ruta_dir: Optional[Path] = None,
    comp_meta: Optional[Dict[str, Any]] = None,
    semillas_precalculadas: Optional[Set[str]] = None,
) -> bool:
    """
    Determina si un componente está respaldado por requisitos explícitos, artefactos de dominio
    (tablas, entidades, endpoints, reglas, archivos reales) o adaptadores transversales legítimos.
    """
    if isinstance(comp_meta, dict):
        if comp_meta.get("aprobado_humano") is True:
            return True
        if comp_meta.get("requisitos"):
            return True

    raw = str(nombre_comp or "").strip()
    if not raw or _es_etiqueta_estructural_neutra(raw):
        return True

    mod = modelo if isinstance(modelo, dict) else {}
    semillas = semillas_precalculadas if semillas_precalculadas is not None else _construir_semillas_trazabilidad_dominio(mod, ruta_dir)
    base_sin_paren = re.sub(r"\s*\([^)]*\)\s*$", "", raw).strip() or raw
    if _identificador_en_indice(base_sin_paren, semillas) or _identificador_en_indice(raw, semillas):
        return True

    limpio = re.sub(
        r"^(?:M[oó]dulo|Microservicio|Frontend\s*/\s*App|Paquete\s+Compartido)\s*:\s*",
        "",
        _ascii_sin_acentos(base_sin_paren),
        flags=re.IGNORECASE,
    )
    subtokens = re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?=[A-Z][a-z]|\b|\d)", limpio)
    tokens_semanticos = [
        t for t in subtokens
        if t.lower() not in _STOPWORDS_COMPONENTE
        and t.lower() not in _TOKENS_ENVOLTORIO_COMPONENTE
        and len(t) >= 3
    ]
    if not tokens_semanticos:
        return True

    for tok in tokens_semanticos:
        if _identificador_en_indice(tok, semillas):
            return True
        if normalizar_clave_identificador(tok) in _RAICES_TRANSVERSALES_INFRA:
            return True
    return False


def _verificar_trazabilidad_componentes(
    modelo: Dict[str, Any],
    ruta_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Detecta componentes huérfanos en el modelo que no tocan tablas, entidades, endpoints, reglas ni archivos."""
    componentes_mod = [c for c in (modelo.get("componentes") or []) if isinstance(c, dict) and c.get("nombre")]
    tiene_dominio = bool(
        modelo.get("tablas")
        or modelo.get("entidades")
        or modelo.get("endpoints")
        or modelo.get("reglas_negocio")
    )
    if not componentes_mod or not tiene_dominio:
        return None

    semillas = _construir_semillas_trazabilidad_dominio(modelo, ruta_dir)
    errores: List[str] = []
    for comp in componentes_mod:
        nom_c = str(comp["nombre"]).strip()
        if not componente_tiene_trazabilidad_modelo(
            nom_c,
            modelo,
            ruta_dir=ruta_dir,
            comp_meta=comp,
            semillas_precalculadas=semillas,
        ):
            errores.append(
                f"Componente huérfano sin trazabilidad a tablas, endpoints, reglas ni archivos del proyecto: `{nom_c}`."
            )

    return {
        "id": "trazabilidad_componentes_modelo",
        "nombre": "Trazabilidad de componentes contra el modelo",
        "estado": "FALLO" if errores else "OK",
        "evidencia": (
            f"{len(componentes_mod)} componente(s) trazados al dominio/repositorio"
            if not errores
            else f"{len(errores)} componente(s) huérfano(s) sin respaldo en dominio"
        ),
        "errores": errores,
    }


def evaluar_consistencia_artefactos(
    modelo: Optional[Dict[str, Any]],
    ruta_dir: Optional[Path] = None,
    stack_declarado: str = "",
) -> Dict[str, Any]:
    """
    Calcula casillas de verificación reales sobre consistencia entre artefactos del proyecto:
    FKs resueltas, contratos OpenAPI/$ref, coherencia de tipos SQL <-> OpenAPI, stack vs manifiestos
    y trazabilidad de componentes contra el modelo.
    Si no existe comprobación aplicable para una dimensión, no la emite.
    """
    mod = modelo if isinstance(modelo, dict) else {}
    tablas_mod = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    entidades_mod = [e for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    endpoints_mod = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    schemas_mod = [s for s in (mod.get("schemas_api") or []) if isinstance(s, dict) and s.get("nombre")]

    esquemas_disco, errs_oa_disco = _extraer_esquemas_disco_con_errores(ruta_dir)

    candidatas = [
        _verificar_fks_sql_y_modelo(ruta_dir, tablas_mod),
        _verificar_contratos_openapi_y_modelo(
            ruta_dir, tablas_mod, entidades_mod, endpoints_mod, schemas_mod, esquemas_disco, errs_oa_disco
        ),
        _verificar_coherencia_tipos_sql_openapi(tablas_mod, schemas_mod, esquemas_disco),
        _verificar_coherencia_stack(mod, stack_declarado),
        _verificar_trazabilidad_componentes(mod, ruta_dir),
    ]
    casillas = [c for c in candidatas if c is not None]

    errores: List[str] = []
    vistos: Set[str] = set()
    for c in casillas:
        for err in c.get("errores") or []:
            if err not in vistos:
                vistos.add(err)
                errores.append(err)

    if casillas:
        filas = [
            f"| **{c['nombre']}** | [{c['estado']}] | {c['evidencia']} |"
            for c in casillas
        ]
        resumen_md = (
            "| Verificación Cruzada | Estado | Evidencia Real |\n"
            "| :--- | :--- | :--- |\n"
            + "\n".join(filas)
        )
    else:
        resumen_md = ""

    return {
        "casillas": casillas,
        "errores": errores,
        "resumen_md": resumen_md,
        "todas_ok": bool(casillas) and all(c["estado"] == "OK" for c in casillas),
    }


def registrar_generacion_jsonl(
    carpeta: Optional[Path],
    *,
    generador: str,
    nombre_proyecto: str,
    estado: str,
    archivos_generados: Optional[List[str]] = None,
    modelo: Optional[Dict[str, Any]] = None,
    identificadores: Optional[Dict[str, List[str]]] = None,
    casillas_consistencia: Optional[List[Dict[str, Any]]] = None,
    errores: Optional[List[str]] = None,
) -> Optional[Path]:
    """
    Registra en `<carpeta>/registro_generaciones.jsonl` cada ejecución relevante de los
    generadores de arquitectura (`aprobado`, `bloqueado`, `incompleto`) con su trazabilidad.
    No escribe fuera de directorios de proyecto válidos ni sobre la raíz Desktop.
    """
    if not carpeta or not isinstance(carpeta, Path) or not carpeta.exists() or not carpeta.is_dir():
        return None
    try:
        if carpeta.resolve() == (Path.home() / "Desktop").resolve():
            return None
    except Exception:
        return None

    mod = modelo if isinstance(modelo, dict) else {}
    fuentes = sorted({
        str(f.get("archivo"))
        for f in (mod.get("registro_fuentes") or [])
        if isinstance(f, dict) and f.get("archivo")
    })
    entrada = {
        "timestamp": datetime.now().isoformat(),
        "generador": str(generador or "").strip(),
        "nombre_proyecto": str(nombre_proyecto or mod.get("nombre_proyecto") or "").strip(),
        "estado": str(estado or "").strip(),
        "archivos_generados": list(archivos_generados or []),
        "fuentes_modelo": fuentes,
        "identificadores_verificados": {
            k: len(v) for k, v in (identificadores or {}).items()
        },
        "casillas_consistencia": [
            {"id": str(c.get("id") or ""), "estado": str(c.get("estado") or "")}
            for c in (casillas_consistencia or [])
            if isinstance(c, dict)
        ],
        "errores": [str(e) for e in (errores or [])[:10]],
    }
    ruta_log = carpeta / NOMBRE_ARCHIVO_REGISTRO_JSONL
    try:
        with ruta_log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
        from core.verificador import _rotar_jsonl_si_excede
        _rotar_jsonl_si_excede(ruta_log, max_lineas=300, conservar_lineas=200)
        return ruta_log
    except OSError:
        return None


def verificar_entrega_generador(
    documento: str,
    modelo: Optional[Dict[str, Any]],
    *,
    generador: str,
    nombre_proyecto: str,
    carpeta_log: Optional[Path] = None,
    extra_permitidos: Optional[Dict[str, Any]] = None,
    spec_openapi: Optional[Dict[str, Any]] = None,
    strict_endpoints_modelo: bool = False,
) -> Tuple[bool, str, Dict[str, List[str]]]:
    """
    Compuerta compartida Capa 3: valida identificadores del documento contra el modelo.
    Si falla, registra evento `bloqueado` en `registro_generaciones.jsonl` (si `carpeta_log` existe)
    y retorna `(False, mensaje_error, extraidos)`.
    """
    ok, errs, extraidos = verificar_documento_contra_modelo(
        documento,
        modelo,
        extra_permitidos=extra_permitidos,
        spec_openapi=spec_openapi,
        strict_endpoints_modelo=strict_endpoints_modelo,
    )
    if not ok:
        registrar_generacion_jsonl(
            carpeta_log,
            generador=generador,
            nombre_proyecto=nombre_proyecto,
            estado="bloqueado",
            archivos_generados=[],
            modelo=modelo,
            identificadores=extraidos,
            errores=errs,
        )
        msg = (
            "[ERROR] [VERIFICACIÓN DE DOCUMENTO BLOQUEADA] El documento contiene identificadores "
            "no respaldados por el modelo del proyecto:\n- " + "\n- ".join(errs[:15])
        )
        return False, msg, extraidos
    return True, "", extraidos


_PALABRAS_TECNICAS_NARRATIVA_PERMITIDAS: Set[str] = {
    "propuesta", "recomendacion", "ok", "fallo", "alerta",
    "uuid", "bigint", "bigserial", "int", "integer", "smallint", "serial",
    "varchar", "text", "string", "numeric", "decimal", "boolean", "bool",
    "date", "time", "timestamp", "timestamptz", "json", "jsonb", "null", "not_null",
    "pk", "fk", "uk", "unique", "primary_key", "foreign_key", "check", "index",
    "on_delete", "restrict", "cascade", "set_null", "no_action", "for_update",
    "http", "https", "rest", "api", "json_schema", "openapi", "sql", "ddl", "dml",
    "jwt", "rbac", "tls", "ack", "idempotency_key", "backoff", "retry", "upsert",
    "200", "201", "204", "400", "401", "403", "404", "409", "422", "500", "503",
    "get", "post", "put", "patch", "delete", "no_definido",
}


def construir_indice_columnas_por_tabla(modelo: Optional[Dict[str, Any]]) -> Dict[str, Set[str]]:
    """Construye un índice {variante_tabla: {variantes_de_sus_columnas}} desde `modelo_proyecto.json`."""
    mod = modelo if isinstance(modelo, dict) else {}
    mapa: Dict[str, Set[str]] = {}
    for tab in mod.get("tablas") or []:
        if not isinstance(tab, dict) or not tab.get("nombre"):
            continue
        vars_tab = _variantes_identificador(str(tab["nombre"]))
        cols_set: Set[str] = set()
        for col in tab.get("columnas") or []:
            if isinstance(col, dict) and col.get("nombre"):
                _registrar_variantes(cols_set, [col["nombre"]])
        fks = tab.get("fks")
        if isinstance(fks, dict):
            _registrar_variantes(cols_set, fks.keys())
        elif isinstance(fks, list):
            _registrar_variantes(cols_set, [fk.get("columna") for fk in fks if isinstance(fk, dict)])
        for vt in vars_tab:
            mapa.setdefault(vt, set()).update(cols_set)

    for ent in mod.get("entidades") or []:
        if not isinstance(ent, dict) or not ent.get("nombre"):
            continue
        vars_ent = _variantes_identificador(str(ent["nombre"]))
        cols_ent: Set[str] = set(_variantes_identificador("id"))
        for attr in ent.get("atributos") or []:
            a_str = str(attr or "").strip().split()[0] if str(attr or "").strip() else ""
            if a_str:
                _registrar_variantes(cols_ent, [a_str])
        for ve in vars_ent:
            mapa.setdefault(ve, set()).update(cols_ent)
    return mapa


def _extraer_citas_narrativa(texto: str) -> Dict[str, List[str]]:
    """Extrae citas técnicas (endpoints, pares tabla.col, tokens backtickeados y snake_case) desde un escenario narrativo."""
    txt = str(texto or "")
    endpoints: List[str] = []
    for m_ep in re.finditer(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+`?(/[A-Za-z0-9_\-/{}]+)", txt):
        endpoints.append(m_ep.group(1).rstrip(").,;:`"))
    for m_rt in re.finditer(r"`((?:/[A-Za-z0-9_\-{}]+)+)`", txt):
        endpoints.append(m_rt.group(1))

    pares_tabla_col: List[Tuple[str, str]] = []
    for m_tc in re.finditer(r"(?<![A-Za-z0-9_/])([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b", txt):
        izq, der = m_tc.group(1), m_tc.group(2)
        if der.lower() in _EXT_ARCHIVOS_IGNORADAS:
            continue
        pares_tabla_col.append((izq, der))

    tokens_backtick: List[str] = []
    for m_bt in re.finditer(r"`([^`\n]+)`", txt):
        tok = m_bt.group(1).strip()
        if not tok:
            continue
        # Dividir flechas FK estilo a.b -> c en tokens individuales
        if "->" in tok:
            for parte in tok.split("->"):
                p_clean = parte.strip()
                if p_clean:
                    tokens_backtick.append(p_clean)
        else:
            tokens_backtick.append(tok)

    tokens_snake: List[str] = [
        m.group(0)
        for m in re.finditer(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", txt)
    ]

    return {
        "endpoints": endpoints,
        "pares_tabla_col": pares_tabla_col,
        "tokens_backtick": tokens_backtick,
        "tokens_snake": tokens_snake,
    }


def verificar_escenario_narrativo(
    escenario: str,
    modelo: Optional[Dict[str, Any]],
    *,
    extra_permitidos: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, List[str], List[str]]:
    """
    Valida un escenario narrativo redactado por el modelo LLM contra `modelo_proyecto.json`.
    Exige al menos una cita verificable del modelo y rechaza cualquier identificador inexistente.
    Retorna `(es_valido, errores, citas_validas)`.
    """
    indice = construir_indice_modelo(modelo, extra_permitidos=extra_permitidos)
    cols_por_tabla = construir_indice_columnas_por_tabla(modelo)
    universo_ids = (
        indice["tablas"]
        | indice["columnas"]
        | indice["schemas"]
        | indice["roles"]
        | indice["componentes"]
        | indice["segmentos_endpoint"]
    )
    palabras_tecnicas_vars: Set[str] = set()
    _registrar_variantes(palabras_tecnicas_vars, _PALABRAS_TECNICAS_NARRATIVA_PERMITIDAS)

    citas = _extraer_citas_narrativa(escenario)
    errores: List[str] = []
    citas_validas: List[str] = []

    permitir_derivados = not indice["tiene_endpoints_modelo"]
    for ruta in citas["endpoints"]:
        ruta_norm = _normalizar_ruta_http(ruta)
        if ruta_norm in indice["endpoints_exactos"]:
            citas_validas.append(ruta)
            continue
        if permitir_derivados:
            segs = _segmentos_recurso_ruta(ruta)
            if segs and any(_identificador_en_indice(s, indice["tablas"]) or _identificador_en_indice(s, indice["componentes"]) for s in segs):
                citas_validas.append(ruta)
                continue
        errores.append(f"Cita de endpoint inexistente en el modelo: '{ruta}'.")

    for tab_nom, col_nom in citas["pares_tabla_col"]:
        if not _identificador_en_indice(tab_nom, indice["tablas"]):
            errores.append(f"Cita de tabla inexistente en el modelo: '{tab_nom}.{col_nom}'.")
            continue
        vars_tab = _variantes_identificador(tab_nom)
        cols_tabla = set()
        for vt in vars_tab:
            cols_tabla.update(cols_por_tabla.get(vt, set()))
        if cols_tabla:
            if not _identificador_en_indice(col_nom, cols_tabla):
                errores.append(f"Cita de columna inexistente en '{tab_nom}': '{tab_nom}.{col_nom}'.")
                continue
        elif not _identificador_en_indice(col_nom, indice["columnas"]):
            errores.append(f"Cita de columna inexistente en el modelo: '{tab_nom}.{col_nom}'.")
            continue
        citas_validas.append(f"{tab_nom}.{col_nom}")

    for tok in citas["tokens_backtick"]:
        if tok.startswith("/") or re.match(r"^(?:GET|POST|PUT|PATCH|DELETE)\s+/", tok):
            continue
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*", tok):
            continue
        if "." in tok and tok.rsplit(".", 1)[-1].lower() in _EXT_ARCHIVOS_IGNORADAS:
            continue
        if " " in tok:
            palabras_bt = [w for w in re.findall(r"[A-Za-z0-9_]+", tok) if len(w) > 1]
            if palabras_bt and all(_identificador_en_indice(w, palabras_tecnicas_vars | universo_ids) for w in palabras_bt):
                continue
            if _identificador_en_indice(tok, indice["roles"] | indice["componentes"]):
                citas_validas.append(tok)
                continue
            errores.append(f"Cita técnica no respaldada por el modelo: '`{tok}`'.")
            continue

        if _identificador_en_indice(tok, universo_ids):
            citas_validas.append(tok)
        elif _identificador_en_indice(tok, palabras_tecnicas_vars):
            continue
        else:
            errores.append(f"Cita de identificador inexistente en el modelo: '`{tok}`'.")

    for tok_s in citas["tokens_snake"]:
        if _identificador_en_indice(tok_s, universo_ids):
            if tok_s not in citas_validas:
                citas_validas.append(tok_s)
        elif _identificador_en_indice(tok_s, palabras_tecnicas_vars):
            continue
        else:
            errores.append(f"Identificador no respaldado por el modelo en narrativa: '{tok_s}'.")

    if not citas_validas and not errores:
        errores.append("El escenario narrativo no cita ningún identificador verificable del modelo.")

    return len(errores) == 0, list(dict.fromkeys(errores)), list(dict.fromkeys(citas_validas))


def verificar_narrativa_riesgos(
    escenarios: List[str],
    modelo: Optional[Dict[str, Any]],
    *,
    nombre_proyecto: str = "",
    carpeta_log: Optional[Path] = None,
    extra_permitidos: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evalúa una lista de escenarios narrativos contra `modelo_proyecto.json`:
    aprueba los que solo citan identificadores válidos y rechaza los que contengan citas inexistentes.
    """
    aprobados: List[str] = []
    rechazados: List[Dict[str, Any]] = []
    errores_globales: List[str] = []

    for esc in escenarios:
        limpio = str(esc or "").strip()
        if not limpio:
            continue
        ok, errs, citas_ok = verificar_escenario_narrativo(
            limpio,
            modelo,
            extra_permitidos=extra_permitidos,
        )
        if ok:
            aprobados.append(limpio)
        else:
            rechazados.append({
                "escenario": limpio,
                "errores": errs,
            })
            errores_globales.extend(errs)

    if rechazados and carpeta_log is not None:
        registrar_generacion_jsonl(
            carpeta_log,
            generador="narrativa_red_team",
            nombre_proyecto=nombre_proyecto,
            estado="bloqueado" if not aprobados else "parcial_rechazado",
            archivos_generados=[],
            modelo=modelo,
            errores=errores_globales,
        )

    return {
        "aprobados": aprobados,
        "rechazados": rechazados,
        "errores": list(dict.fromkeys(errores_globales)),
        "todos_validos": bool(aprobados) and not rechazados,
    }
