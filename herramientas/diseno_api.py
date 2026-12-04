# =============================================================================
# herramientas/diseno_api.py — Diseñador y Auditor de Contratos de API (OpenAPI)
# =============================================================================
# Capacidades:
#   1. disenar_contrato_api: Genera OpenAPI 3.1.0, Postman v2.1 y Doc MD. [Nivel 1]
#   2. auditar_contrato_api: Audita buenas prácticas RESTful y seguridad. [Nivel 0]
# =============================================================================
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


_VERBOS_ANTIPATRON = (
    "get", "post", "put", "delete", "create", "update", "remove", "fetch",
    "crear", "obtener", "listar", "borrar", "eliminar", "actualizar", "buscar",
)


def _resolver_destino(ruta_destino: str) -> Path:
    """Resuelve el directorio de destino de forma segura (Desktop por defecto) y unifica subcarpetas /docs."""
    if not ruta_destino or ruta_destino.strip().lower() in ("desktop", "escritorio"):
        return Path.home() / "Desktop"
    try:
        from herramientas.sistema import _resolver_ruta
        cand = Path(_resolver_ruta(ruta_destino.strip()))
        destino = cand if cand.suffix == "" else cand.parent
        if destino.name.lower() in ("docs", "doc", "api", "openapi") and destino.parent != Path.home() / "Desktop":
            return destino.parent
        return destino
    except Exception:
        return Path.home() / "Desktop"


def _frase_crear_recurso(singular: str) -> str:
    """Genera el resumen de creación neutro para un recurso REST."""
    nombre_mostrar = singular.replace("_", " ").strip()
    return f"Crear registro de {nombre_mostrar}"


def _pluralizar_recurso(nombre: str) -> Tuple[str, str]:
    """Devuelve (nombre_plural_url, singular_limpio) mediante morfología neutra sin listas de dominio."""
    norm = re.sub(r"[^a-zA-Z0-9_\-]", "_", nombre.strip().lower()).strip("_-")
    slug_url = norm.replace("_", "-")
    if slug_url.endswith("ces") and len(slug_url) > 4:
        return slug_url, norm[:-3] + "z"
    if slug_url.endswith(("ades", "ones")) and len(slug_url) > 5:
        return slug_url, norm[:-2]
    if slug_url.endswith("es") and len(slug_url) > 4 and slug_url[-3] in "dlrnzd":
        return slug_url, norm[:-2]
    if slug_url.endswith("s") and len(slug_url) > 2:
        return slug_url, norm[:-1]
    if norm.endswith("z"):
        return slug_url[:-1] + "ces", norm
    if norm.endswith(("d", "l", "r", "n")):
        return slug_url + "es", norm
    return slug_url + "s", norm


_RECURSOS_SESION_AUTH = {"auth", "autenticacion", "authentication", "sesion"}
_RECURSOS_SOLO_LECTURA = {
    "reporte", "reportes", "estadistica", "estadisticas",
    "metrica", "metricas", "indicador", "indicadores",
    "bitacora", "bitacoras", "auditoria", "auditorias", "historial",
}


def _parsear_recursos_api(recursos_str: str) -> List[Dict[str, Any]]:
    """Convierte la cadena de recursos en una lista estructurada y neutra sin inyectar recursos ajenos."""
    bloques = [b.strip() for b in re.split(r"[;\n]+", recursos_str) if b.strip()]
    if len(bloques) == 1 and "(" not in bloques[0] and "," in bloques[0]:
        bloques = [b.strip() for b in bloques[0].split(",") if b.strip()]

    recursos: List[Dict[str, Any]] = []
    vistos = set()

    for b in bloques:
        m = re.match(r"^([a-zA-Z0-9_áéíóúñÁÉÍÓÚÑ\s\-]+?)(?:\((.+)\))?$", b.strip())
        if not m:
            continue
        raw_ascii = m.group(1).strip().lower().translate(str.maketrans("áéíóúñ", "aeioun"))
        nombre = re.sub(r"[^\w\-]", "_", raw_ascii).strip("_")
        if not nombre:
            continue

        ops_raw = m.group(2)
        nombre_norm = nombre.replace("-", "_")
        if nombre_norm in _RECURSOS_SESION_AUTH and not ops_raw:
            if "auth" in vistos:
                continue
            vistos.add("auth")
            recursos.append({
                "plural": "auth",
                "singular": "auth",
                "operaciones": ["login", "logout", "me"],
                "tipo": "auth",
                "es_auth": True,
            })
            continue

        es_solo_lectura = nombre_norm in _RECURSOS_SOLO_LECTURA
        if nombre_norm in ("bitacora", "auditoria", "historial"):
            nombre_plural, singular = nombre_norm.replace("_", "-"), nombre_norm
        else:
            nombre_plural, singular = _pluralizar_recurso(nombre)
        if singular in _RECURSOS_SOLO_LECTURA:
            es_solo_lectura = True

        if nombre_plural in vistos:
            continue
        vistos.add(nombre_plural)

        if ops_raw:
            ops = [o.strip().lower() for o in ops_raw.split(",") if o.strip()]
        elif es_solo_lectura:
            ops = ["listar", "obtener"]
        else:
            ops = ["listar", "crear", "obtener", "actualizar", "eliminar"]
        recursos.append({"plural": nombre_plural, "singular": singular, "operaciones": ops, "tipo": nombre})

    return recursos


def _tipo_openapi_desde_columna(tipo_raw: str) -> Dict[str, Any]:
    """Convierte un tipo de columna SQL/modelo a una definición OpenAPI JSON Schema neutra."""
    t_low = re.sub(r"\(.*?\)", "", str(tipo_raw or "").strip().lower()).strip()
    if t_low in ("int", "integer", "bigint", "smallint", "serial"):
        return {"type": "integer"}
    if t_low in ("numeric", "decimal", "number", "float", "double", "double_precision", "real"):
        return {"type": "number"}
    if t_low in ("boolean", "bool"):
        return {"type": "boolean"}
    if t_low in ("timestamptz", "timestamp", "datetime"):
        return {"type": "string", "format": "date-time"}
    if t_low == "date":
        return {"type": "string", "format": "date"}
    if t_low == "uuid":
        return {"type": "string", "format": "uuid"}
    if t_low in ("json", "jsonb", "object"):
        return {"type": "object"}
    if t_low == "array":
        return {"type": "array"}
    return {"type": "string"}


def _schema_name_desde_nombre(nombre: str) -> str:
    """Normaliza un nombre de tabla o entidad a PascalCase para OpenAPI components.schemas."""
    _, singular = _pluralizar_recurso(nombre)
    return "".join(p.capitalize() for p in re.split(r"[_\-]", singular) if p) or "Recurso"


def _claves_alias_modelo(nombre: str) -> List[str]:
    """Genera claves normalizadas singular/plural por token para emparejar entidades, tablas y recursos."""
    pascal_sep = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(nombre or "").strip())
    norm = re.sub(r"[^a-zA-Z0-9_]", "_", pascal_sep.lower()).strip("_")
    if not norm:
        return []
    tokens = [t for t in norm.split("_") if t]
    sing_tokens: List[str] = []
    for tok in tokens:
        if tok.endswith("ces") and len(tok) > 4:
            sing_tokens.append(tok[:-3] + "z")
        elif tok.endswith(("ades", "ones")) and len(tok) > 5:
            sing_tokens.append(tok[:-2])
        elif tok.endswith("es") and len(tok) > 4 and tok[-3] in "dlrnzd":
            sing_tokens.append(tok[:-2])
        elif tok.endswith("s") and len(tok) > 3 and not tok.endswith(("ss", "us", "is")):
            sing_tokens.append(tok[:-1])
        else:
            sing_tokens.append(tok)
    cands = [norm, "_".join(sing_tokens), "".join(sing_tokens), "".join(tokens)]
    _, sing_full = _pluralizar_recurso(norm)
    cands.append(sing_full)
    vistas: List[str] = []
    for c in cands:
        if c and c not in vistas:
            vistas.append(c)
    return vistas


def _schema_id_desde_entidad(ent: Dict[str, Any]) -> Dict[str, Any]:
    """Deriva el esquema OpenAPI de la clave primaria `id` declarada en una entidad Fase 2."""
    pk_tipo = str(ent.get("pk_tipo") or "").strip().lower()
    if not pk_tipo:
        for attr in ent.get("atributos") or []:
            a_low = str(attr).lower()
            if re.search(r"\b(?:id|pk)\b", a_low) and "uuid" in a_low:
                pk_tipo = "uuid"
                break
    if "uuid" in pk_tipo:
        return {"type": "string", "format": "uuid", "readOnly": True}
    if any(k in pk_tipo for k in ("varchar", "char", "text", "string")):
        return {"type": "string", "readOnly": True}
    return {"type": "integer", "readOnly": True}


def _schema_param_path_desde_schema(param_nombre: str, schema_obj: Optional[Dict[str, Any]], default_tipo: str = "string") -> Dict[str, Any]:
    """Deriva el JSON Schema de un parámetro `{id}` / ruta desde `components.schemas` sin hardcodear tipos."""
    props = (schema_obj or {}).get("properties") if isinstance(schema_obj, dict) else {}
    if isinstance(props, dict) and param_nombre in props and isinstance(props[param_nombre], dict):
        prop_src = props[param_nombre]
        out: Dict[str, Any] = {"type": str(prop_src.get("type") or default_tipo)}
        if prop_src.get("format"):
            out["format"] = str(prop_src["format"])
        return out
    return {"type": default_tipo}


def _construir_schemas_desde_modelo(modelo: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """
    Construye `components.schemas` determinísticamente a partir de `schemas_api`, `tablas`
    y `entidades` declarados en `modelo_proyecto.json`.
    Retorna `(schemas_dict, alias_a_schema_map)`.
    """
    from core.modelo_proyecto import es_nombre_entidad_valido

    schemas: Dict[str, Any] = {
        "ErrorEnvelope": {
            "type": "object",
            "required": ["exito", "error", "timestamp"],
            "properties": {
                "exito": {"type": "boolean", "example": False},
                "error": {
                    "type": "object",
                    "required": ["codigo", "mensaje"],
                    "properties": {
                        "codigo": {"type": "string", "example": "CONFLICTO_ESTADO"},
                        "mensaje": {"type": "string", "example": "Conflicto de estado o restricción al procesar la solicitud."},
                        "detalles": {"type": "object", "example": {"recurso": "id"}},
                    },
                },
                "timestamp": {"type": "string", "format": "date-time", "example": "2026-01-01T00:00:00Z"},
            },
        }
    }
    mapa_nombre: Dict[str, str] = {}
    if not modelo:
        return schemas, mapa_nombre

    def _registrar_aliases(nombre_base: str, sc_nom: str) -> None:
        for alias in _claves_alias_modelo(nombre_base) + [nombre_base.lower(), sc_nom.lower()]:
            mapa_nombre.setdefault(alias, sc_nom)

    for sc in modelo.get("schemas_api") or []:
        if not isinstance(sc, dict) or not sc.get("nombre"):
            continue
        sc_nom = str(sc["nombre"]).strip()
        if sc_nom != "ErrorEnvelope" and not es_nombre_entidad_valido(sc_nom):
            continue
        props_out: Dict[str, Any] = {}
        for pr in sc.get("propiedades") or []:
            if isinstance(pr, dict) and pr.get("nombre"):
                props_out[str(pr["nombre"])] = _tipo_openapi_desde_columna(str(pr.get("tipo") or "string"))
        schemas[sc_nom] = {
            "type": "object",
            "required": list(sc.get("requeridos") or []),
            "properties": props_out,
        }
        _registrar_aliases(sc_nom, sc_nom)

    for tab in modelo.get("tablas") or []:
        if not isinstance(tab, dict) or not tab.get("nombre"):
            continue
        t_nom = str(tab["nombre"]).strip()
        sc_nom = _schema_name_desde_nombre(t_nom)
        aliases_t = set(_claves_alias_modelo(t_nom) + [t_nom.lower(), sc_nom.lower()])

        # Purgar schemas placeholder vacíos (`{id, estado}`) cuyo alias coincide con esta tabla SQL
        for k_exist in list(schemas.keys()):
            if k_exist in ("ErrorEnvelope", sc_nom):
                continue
            aliases_k = set(_claves_alias_modelo(k_exist))
            if aliases_k & aliases_t:
                ex_props = (schemas[k_exist].get("properties") or {}) if isinstance(schemas[k_exist], dict) else {}
                if set(ex_props.keys()).issubset({"id", "estado"}):
                    schemas.pop(k_exist, None)
                    for mk, mv in list(mapa_nombre.items()):
                        if mv == k_exist:
                            mapa_nombre[mk] = sc_nom

        for al in aliases_t:
            mapa_nombre[al] = sc_nom

        props_t: Dict[str, Any] = {}
        req_t: List[str] = []
        for col in tab.get("columnas") or []:
            if not isinstance(col, dict) or not col.get("nombre"):
                continue
            c_nom = str(col["nombre"]).strip()
            tag = str(col.get("tag") or "").upper()
            es_pk = bool(col.get("pk")) or tag == "PK"
            prop_def = _tipo_openapi_desde_columna(str(col.get("tipo") or "string"))
            if es_pk:
                prop_def["readOnly"] = True
            elif col.get("nullable") is not True:
                req_t.append(c_nom)
            props_t[c_nom] = prop_def

        # Si el esquema previo solo era un placeholder vacío sin columnas SQL reales, prevalece la tabla SQL
        prev_sc = schemas.get(sc_nom)
        prev_props = (prev_sc.get("properties") or {}) if isinstance(prev_sc, dict) else {}
        es_stub_vacio = isinstance(prev_sc, dict) and set(prev_props.keys()).issubset({"id", "estado"})
        if sc_nom not in schemas or es_stub_vacio:
            schemas[sc_nom] = {
                "type": "object",
                "required": req_t,
                "properties": props_t,
            }

    for ent in modelo.get("entidades") or []:
        if not isinstance(ent, dict) or not ent.get("nombre"):
            continue
        e_nom = str(ent["nombre"]).strip()
        if not es_nombre_entidad_valido(e_nom):
            continue
        aliases_e = _claves_alias_modelo(e_nom)
        sc_existente = next((mapa_nombre[a] for a in aliases_e if a in mapa_nombre), "")
        sc_nom = sc_existente or _schema_name_desde_nombre(e_nom)
        _registrar_aliases(e_nom, sc_nom)
        estados = [str(s).strip() for s in (ent.get("estados") or []) if str(s).strip()]

        if sc_nom in schemas:
            if estados and "estado" not in (schemas[sc_nom].get("properties") or {}):
                schemas[sc_nom].setdefault("properties", {})["estado"] = {"type": "string", "enum": estados}
            continue

        props_e: Dict[str, Any] = {"id": _schema_id_desde_entidad(ent)}
        req_e: List[str] = []
        for attr in ent.get("atributos") or []:
            a_str = str(attr).strip()
            if a_str and a_str.lower() != "id":
                props_e[a_str] = {"type": "string"}
                req_e.append(a_str)
        if estados:
            props_e["estado"] = {"type": "string", "enum": estados}
        schemas[sc_nom] = {
            "type": "object",
            "required": req_e,
            "properties": props_e,
        }

    return schemas, mapa_nombre


def _construir_openapi_desde_endpoints_modelo(
    nombre_api: str,
    version: str,
    modelo: Dict[str, Any],
) -> Dict[str, Any]:
    """Construye la especificación OpenAPI 3.1.0 leyendo exclusivamente los endpoints y schemas de `modelo_proyecto.json`."""
    schemas, mapa_nombre = _construir_schemas_desde_modelo(modelo)
    paths: Dict[str, Any] = {}
    err_ref = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}}}

    desc_default = {
        "200": "Operación exitosa",
        "201": "Recurso creado",
        "204": "Sin contenido",
        "400": "Solicitud inválida",
        "401": "No autenticado",
        "403": "Acceso denegado",
        "404": "Recurso no encontrado",
        "409": "Conflicto de estado",
        "422": "Error de validación",
    }

    for ep in modelo.get("endpoints") or []:
        if not isinstance(ep, dict):
            continue
        metodo = str(ep.get("metodo") or "").strip().lower()
        ruta = str(ep.get("ruta") or "").strip()
        if not metodo or not ruta.startswith("/"):
            continue

        segmentos = [s for s in ruta.split("/") if s and not s.startswith("{") and s not in ("api", "v1", "v2", "v3")]
        recurso_seg = segmentos[0] if segmentos else "recurso"
        tags = list(ep.get("tags") or []) or [recurso_seg.replace("-", " ").title()]
        resumen = str(ep.get("resumen") or ep.get("descripcion") or f"{metodo.upper()} {ruta}").strip()

        sc_ref = str(ep.get("schema_ref") or "").strip()
        if sc_ref and sc_ref not in schemas:
            for al in _claves_alias_modelo(sc_ref):
                if al in mapa_nombre:
                    sc_ref = mapa_nombre[al]
                    break
        if not sc_ref or sc_ref not in schemas:
            for al in _claves_alias_modelo(recurso_seg):
                if al in mapa_nombre:
                    sc_ref = mapa_nombre[al]
                    break
        schema_obj_ep = schemas.get(sc_ref) if sc_ref else None

        params_out: List[Dict[str, Any]] = []
        params_vistos = set()
        for p_path in re.findall(r"\{([A-Za-z0-9_]+)\}", ruta):
            params_vistos.add(p_path)
            params_out.append({
                "name": p_path,
                "in": "path",
                "required": True,
                "schema": _schema_param_path_desde_schema(p_path, schema_obj_ep, default_tipo="string"),
            })
        for p_ep in ep.get("parametros") or []:
            p_nom = str(p_ep).strip()
            if p_nom and p_nom not in params_vistos:
                params_vistos.add(p_nom)
                params_out.append({"name": p_nom, "in": "query", "required": False, "schema": {"type": "string"}})

        resps_out: Dict[str, Any] = {}
        codigos = [str(c) for c in (ep.get("codigos_respuesta") or []) if str(c).strip()]
        if not codigos:
            codigos = ["201", "400", "401", "403", "409", "422"] if metodo == "post" else (
                ["204", "401", "403", "404"] if metodo == "delete" else ["200", "401", "403"]
            )
        for cod in codigos:
            if cod.startswith("2"):
                resps_out[cod] = {"description": desc_default.get(cod, "Respuesta exitosa")}
            else:
                resps_out[cod] = {"description": desc_default.get(cod, f"Error {cod}"), **err_ref}

        op_obj: Dict[str, Any] = {
            "tags": tags,
            "summary": resumen,
            "responses": resps_out,
        }
        if params_out:
            op_obj["parameters"] = params_out

        if metodo in ("post", "put", "patch") and sc_ref and sc_ref in schemas:
            op_obj["requestBody"] = {
                "required": True,
                "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{sc_ref}"}}},
            }

        paths.setdefault(ruta, {})[metodo] = op_obj

    return {
        "openapi": "3.1.0",
        "info": {
            "title": f"API {nombre_api.strip()}",
            "version": f"{version}.0.0",
            "description": f"Especificación OpenAPI generada determinísticamente desde el modelo de {nombre_api.strip()}.",
        },
        "servers": [{"url": "http://localhost:8000", "description": "Entorno Local"}],
        "security": [{"BearerAuth": []}],
        "paths": paths,
        "components": {
            "securitySchemes": {"BearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}},
            "schemas": schemas,
        },
    }


def _construir_openapi_spec(
    nombre_api: str,
    version: str,
    recursos: List[Dict[str, Any]],
    modelo: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Genera una especificación OpenAPI 3.1.0 determinista a partir de recursos y esquemas del modelo."""
    paths: Dict[str, Any] = {}
    schemas, mapa_nombre = _construir_schemas_desde_modelo(modelo)
    prefijo = f"/api/{version.strip('/')}"
    err_ref = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}}}
    params_paginacion_cursor = [
        {"name": "cursor", "in": "query", "required": False, "schema": {"type": "string"}, "description": "Cursor para paginación"},
        {"name": "limit", "in": "query", "required": False, "schema": {"type": "integer", "default": 20}},
    ]

    for rec in recursos:
        if rec.get("es_auth"):
            schemas.setdefault(
                "Auth",
                {
                    "type": "object",
                    "required": ["identificador", "secreto"],
                    "properties": {
                        "identificador": {"type": "string"},
                        "secreto": {"type": "string"},
                    },
                },
            )
            paths[f"{prefijo}/auth/login"] = {
                "post": {
                    "tags": ["Auth"],
                    "summary": "Iniciar sesión autenticada",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Auth"}}},
                    },
                    "responses": {
                        "201": {"description": "Sesión emitida exitosamente"},
                        "400": {"description": "Solicitud inválida", **err_ref},
                        "401": {"description": "Credenciales inválidas", **err_ref},
                        "422": {"description": "Error de validación de esquema", **err_ref},
                    },
                }
            }
            paths[f"{prefijo}/auth/logout"] = {
                "post": {
                    "tags": ["Auth"],
                    "summary": "Cerrar sesión activa",
                    "responses": {
                        "201": {"description": "Sesión revocada exitosamente"},
                        "400": {"description": "Solicitud inválida", **err_ref},
                        "401": {"description": "No autenticado", **err_ref},
                    },
                }
            }
            paths[f"{prefijo}/auth/me"] = {
                "get": {
                    "tags": ["Auth"],
                    "summary": "Consultar identidad de la sesión actual",
                    "responses": {
                        "200": {"description": "Perfil de sesión activa"},
                        "401": {"description": "No autenticado", **err_ref},
                    },
                }
            }
            continue

        plural = rec["plural"]
        singular = rec["singular"]
        ops = set(rec.get("operaciones") or ["listar", "crear", "obtener", "actualizar", "eliminar"])
        tag_name = plural.replace("-", " ").title()
        tipo_key = str(rec.get("tipo") or singular).lower()
        cands_alias = _claves_alias_modelo(tipo_key) + _claves_alias_modelo(singular) + _claves_alias_modelo(plural)
        schema_name = (
            next((mapa_nombre[al] for al in cands_alias if al in mapa_nombre), "")
            or _schema_name_desde_nombre(singular)
        )
        if schema_name not in schemas:
            schemas[schema_name] = {
                "type": "object",
                "required": [],
                "properties": {
                    "id": {"type": "integer", "readOnly": True},
                },
            }
        param_id_rec = [{"name": "id", "in": "path", "required": True, "schema": _schema_param_path_desde_schema("id", schemas.get(schema_name), default_tipo="integer")}]

        ruta_col = f"{prefijo}/{plural}"
        ruta_item = f"{prefijo}/{plural}/{{id}}"
        paths[ruta_col] = {}

        if "listar" in ops or "get" in ops or not ops:
            paths[ruta_col]["get"] = {
                "tags": [tag_name],
                "summary": f"Listar {plural.replace('-', ' ')}",
                "parameters": params_paginacion_cursor,
                "responses": {
                    "200": {"description": f"Lista paginada de {plural.replace('-', ' ')}"},
                    "401": {"description": "No autenticado", **err_ref},
                    "403": {"description": "Acceso denegado", **err_ref},
                },
            }
        if "crear" in ops or "post" in ops or not ops:
            paths[ruta_col]["post"] = {
                "tags": [tag_name],
                "summary": _frase_crear_recurso(singular),
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{schema_name}"}}},
                },
                "responses": {
                    "201": {"description": f"{schema_name} registrado exitosamente"},
                    "400": {"description": "Datos de entrada inválidos", **err_ref},
                    "401": {"description": "No autenticado", **err_ref},
                    "403": {"description": "Permisos insuficientes", **err_ref},
                    "409": {"description": "Conflicto de integridad o estado", **err_ref},
                    "422": {"description": "Error de validación de esquema", **err_ref},
                },
            }

        item_ops: Dict[str, Any] = {}
        if "obtener" in ops or "get" in ops or not ops:
            item_ops["get"] = {
                "tags": [tag_name],
                "summary": f"Obtener {singular.replace('_', ' ')} por ID",
                "parameters": param_id_rec,
                "responses": {
                    "200": {"description": "Detalle del recurso"},
                    "401": {"description": "No autenticado", **err_ref},
                    "403": {"description": "Acceso denegado", **err_ref},
                    "404": {"description": "Recurso no encontrado", **err_ref},
                },
            }
        if "actualizar" in ops or "put" in ops or not ops:
            item_ops["put"] = {
                "tags": [tag_name],
                "summary": f"Actualizar {singular.replace('_', ' ')}",
                "parameters": param_id_rec,
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{schema_name}"}}},
                },
                "responses": {
                    "200": {"description": "Recurso actualizado exitosamente"},
                    "400": {"description": "Solicitud inválida", **err_ref},
                    "401": {"description": "No autenticado", **err_ref},
                    "403": {"description": "Acceso denegado", **err_ref},
                    "404": {"description": "No encontrado", **err_ref},
                    "409": {"description": "Conflicto de estado", **err_ref},
                },
            }
        if "eliminar" in ops or "delete" in ops or not ops:
            item_ops["delete"] = {
                "tags": [tag_name],
                "summary": f"Eliminar o desactivar {singular.replace('_', ' ')}",
                "parameters": param_id_rec,
                "responses": {
                    "204": {"description": "Operación completada sin contenido"},
                    "401": {"description": "No autenticado", **err_ref},
                    "403": {"description": "Acción restringida", **err_ref},
                    "404": {"description": "No encontrado", **err_ref},
                    "409": {"description": "Conflicto referencial activo", **err_ref},
                },
            }
        if item_ops:
            paths[ruta_item] = item_ops

    return {
        "openapi": "3.1.0",
        "info": {
            "title": f"API {nombre_api.strip()}",
            "version": f"{version}.0.0",
            "description": f"Especificación RESTful generada desde el modelo del proyecto para {nombre_api.strip()}.",
        },
        "servers": [{"url": "http://localhost:8000", "description": "Entorno Local"}],
        "security": [{"BearerAuth": []}],
        "paths": paths,
        "components": {
            "securitySchemes": {"BearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}},
            "schemas": schemas,
        },
    }


def _construir_postman_collection(nombre_api: str, version: str, spec_oa: Dict[str, Any]) -> Dict[str, Any]:
    """Construye una colección Postman v2.1.0 sincronizada al 100% con los paths reales de OpenAPI."""
    grupos_por_tag: Dict[str, List[Dict[str, Any]]] = {}

    for ruta, metodos in spec_oa.get("paths", {}).items():
        ruta_pm = re.sub(r"\{[^}]+\}", "1", ruta.lstrip("/"))
        for metodo, meta in metodos.items():
            metodo_up = metodo.upper()
            tags = meta.get("tags") or ["General"]
            tag = tags[0]
            resumen = meta.get("summary", f"{metodo_up} {ruta}")
            req_obj: Dict[str, Any] = {
                "method": metodo_up,
                "header": [{"key": "Authorization", "value": "Bearer {{token}}"}],
                "url": {"raw": f"{{{{base_url}}}}/{ruta_pm}"},
            }
            if metodo_up in ("POST", "PUT", "PATCH"):
                req_obj["header"].insert(0, {"key": "Content-Type", "value": "application/json"})
                req_obj["body"] = {"mode": "raw", "raw": json.dumps({"ejemplo": True}, indent=2)}
            grupos_por_tag.setdefault(tag, []).append({"name": resumen, "request": req_obj})

    carpetas = [{"name": tag, "item": items} for tag, items in grupos_por_tag.items()]
    return {
        "info": {
            "name": f"API {nombre_api.strip()} ({version})",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "variable": [
            {"key": "base_url", "value": "http://localhost:8000"},
            {"key": "token", "value": "jwt_token_desarrollo"},
        ],
        "item": carpetas,
    }


def _generar_markdown_contrato(
    nombre_api: str,
    version: str,
    spec_oa: Dict[str, Any],
    nombre_oa: str,
    nombre_pm: str,
    modelo: Optional[Dict[str, Any]] = None,
) -> str:
    """Construye la documentación en Markdown sincronizada al 100% con spec_oa['paths'] y el modelo del proyecto."""
    prefijo = f"/api/{version.strip('/')}"
    filas_tabla: List[str] = []

    etiquetas_codigos = {
        "200": "`200 OK`",
        "201": "`201 Created`",
        "204": "`204 No Content`",
        "400": "`400 Bad Request`",
        "401": "`401 Unauthorized`",
        "403": "`403 Forbidden`",
        "404": "`404 Not Found`",
        "409": "`409 Conflict`",
        "422": "`422 Unprocessable`",
        "429": "`429 Rate Limit`",
    }

    for ruta, metodos in spec_oa.get("paths", {}).items():
        for metodo, meta in metodos.items():
            metodo_up = metodo.upper()
            resumen = meta.get("summary", "")
            codigos = [etiquetas_codigos.get(str(c), f"`{c}`") for c in meta.get("responses", {}).keys()]
            codigos_str = ", ".join(codigos)
            filas_tabla.append(f"| `{metodo_up}` | `{ruta}` | {resumen} | {codigos_str} |")

    tabla_md = "\n".join(filas_tabla) or "| - | No definido | Sin endpoints declarados | - |"
    ts_ejemplo = datetime.now().isoformat()
    primer_path = next(iter(spec_oa.get("paths", {}).keys()), "/no-definido")
    primer_metodo = next(iter(spec_oa.get("paths", {}).get(primer_path, {"get": {}}).keys()), "GET").upper()

    roles_decl = [
        str(r.get("rol")).strip()
        for r in ((modelo or {}).get("roles_permisos") or [])
        if isinstance(r, dict) and r.get("rol")
    ]
    roles_txt = ", ".join(f"`{r}`" for r in roles_decl) if roles_decl else "No definidos roles específicos en el modelo"

    fuentes = sorted({
        str(f.get("archivo"))
        for f in ((modelo or {}).get("registro_fuentes") or [])
        if isinstance(f, dict) and f.get("tipo") in ("endpoint", "schema_api", "tabla", "entidad", "rol") and f.get("archivo")
    })
    fuente_txt = ", ".join(f"`{f}`" for f in fuentes) if fuentes else "Especificación directa"

    schemas_decl = [k for k in (spec_oa.get("components", {}).get("schemas") or {}).keys() if k != "ErrorEnvelope"]
    schemas_md = ""
    if schemas_decl:
        filas_sc = []
        all_schemas = spec_oa["components"]["schemas"]
        for sc_name in schemas_decl:
            props = list((all_schemas[sc_name].get("properties") or {}).keys())
            reqs = list(all_schemas[sc_name].get("required") or [])
            filas_sc.append(
                f"| `{sc_name}` | {', '.join(f'`{p}`' for p in props) or 'No definido'} | {', '.join(f'`{r}`' for r in reqs) or '-'} |"
            )
        schemas_md = (
            "\n## 4. Esquemas de Datos (`components.schemas`)\n\n"
            "| Esquema | Propiedades | Requeridos |\n| :--- | :--- | :--- |\n"
            + "\n".join(filas_sc)
            + "\n"
        )

    secuencia_md = (
        "```mermaid\nsequenceDiagram\n"
        "    autonumber\n"
        "    participant C as Cliente\n"
        f"    participant A as API ({prefijo})\n"
        "    participant S as Servicio\n"
        "    participant DB as Persistencia\n\n"
        f"    C->>A: {primer_metodo} {primer_path}\n"
        "    A->>S: Validar esquema de entrada y contexto\n"
        "    S->>DB: Ejecutar operación sobre el modelo del proyecto\n"
        "    DB-->>S: Resultado\n"
        "    S-->>C: Respuesta según contrato OpenAPI\n```"
    )
    error_409_json = (
        f'{{\n  "exito": false,\n  "error": {{\n'
        f'    "codigo": "CONFLICTO_ESTADO",\n'
        f'    "mensaje": "Conflicto de estado o restricción al procesar el recurso.",\n'
        f'    "detalles": {{ "ruta": "{primer_path}" }}\n'
        f'  }},\n  "timestamp": "{ts_ejemplo}"\n}}'
    )
    error_403_json = (
        f'{{\n  "exito": false,\n  "error": {{\n'
        f'    "codigo": "ACCESO_DENEGADO",\n'
        f'    "mensaje": "Credenciales insuficientes o acceso no autorizado.",\n'
        f'    "detalles": {{ "ruta": "{primer_path}" }}\n'
        f'  }},\n  "timestamp": "{ts_ejemplo}"\n}}'
    )

    return (
        f"# Contrato de API RESTful: {nombre_api.strip()} ({version})\n\n"
        f"- **Estándar:** OpenAPI 3.1.0\n"
        f"- **Autenticación / Roles:** `BearerAuth` ({roles_txt})\n"
        f"- **Fuente del Modelo:** {fuente_txt}\n"
        f"- **Archivos adjuntos:** `{nombre_oa}` (OpenAPI) y `{nombre_pm}` (Postman v2.1)\n\n"
        f"## 1. Flujo Estructural de Contrato (Diagrama de Secuencia)\n\n"
        f"{secuencia_md}\n\n"
        f"## 2. Catálogo de Endpoints ({len(filas_tabla)} rutas)\n\n"
        f"| Método | Ruta | Caso de Uso / Descripción | Códigos HTTP Documentados |\n"
        f"| :--- | :--- | :--- | :--- |\n"
        f"{tabla_md}\n\n"
        f"## 3. Formato Estructural de Respuestas (`ErrorEnvelope`)\n\n"
        f"### 3.1 Respuesta Exitosa (`200 OK` / `201 Created`)\n"
        f"```json\n{{\n  \"exito\": true,\n  \"datos\": {{ \"id\": 1 }},\n"
        f"  \"meta\": {{ \"limit\": 20, \"timestamp\": \"{ts_ejemplo}\" }}\n}}\n```\n\n"
        f"### 3.2 Error de Conflicto (`409 Conflict`)\n"
        f"```json\n{error_409_json}\n```\n\n"
        f"### 3.3 Error de Autorización (`401 Unauthorized` / `403 Forbidden`)\n"
        f"```json\n{error_403_json}\n```\n"
        f"{schemas_md}"
    )


def disenar_contrato_api(
    nombre_api: str,
    recursos: str = "",
    version: str = "v1",
    ruta_destino: str = "Desktop",
    incluir_postman: bool = True,
) -> str:
    """Nivel de riesgo: Nivel 1 (Reversible). Diseña especificación OpenAPI 3.1.0, Postman y guía Markdown desde el modelo del proyecto."""
    from core.modelo_proyecto import (
        NOMBRE_ARCHIVO_MODELO,
        construir_y_guardar_modelo_proyecto,
        obtener_modelo_para_generador,
        verificar_requisitos_generador,
    )

    if not nombre_api or not nombre_api.strip():
        return "[ERROR] [INFORMACIÓN FALTANTE] No definido: debes indicar el nombre de la API o sistema."

    carpeta = _resolver_destino(ruta_destino)
    es_desktop_raiz = False
    try:
        es_desktop_raiz = carpeta.resolve() == (Path.home() / "Desktop").resolve()
    except Exception:
        pass

    modelo = (
        obtener_modelo_para_generador(carpeta, nombre_proyecto=nombre_api.strip())
        if not es_desktop_raiz and carpeta.exists()
        else {}
    )

    from core.verificador_documentos import (
        evaluar_consistencia_artefactos,
        registrar_generacion_jsonl,
        verificar_entrega_generador,
    )

    ok_req, _, msg_err = verificar_requisitos_generador(
        "contrato_api",
        modelo=modelo,
        argumentos={"nombre_api": nombre_api, "recursos": recursos},
        carpeta=carpeta,
    )
    if not ok_req:
        if not es_desktop_raiz:
            registrar_generacion_jsonl(
                carpeta,
                generador="contrato_api",
                nombre_proyecto=nombre_api.strip(),
                estado="incompleto",
                modelo=modelo,
                errores=[msg_err],
            )
        return msg_err

    recursos_arg = (recursos or "").strip()
    endpoints_modelo = list(modelo.get("endpoints") or [])
    tablas_modelo = list(modelo.get("tablas") or [])
    entidades_modelo = list(modelo.get("entidades") or [])

    slug_raw = re.sub(r"[^\w\-]", "_", nombre_api.strip().lower()).strip("_")
    slug = re.sub(r"_api$", "", slug_raw) or slug_raw
    carpeta.mkdir(parents=True, exist_ok=True)

    ruta_oa = carpeta / f"openapi_{slug}.json"
    ruta_pm = carpeta / f"postman_{slug}.json"
    ruta_md = carpeta / f"Contrato_API_{slug}.md"

    nombres_rec_resumen: List[str] = []
    if not recursos_arg and endpoints_modelo:
        spec_oa = _construir_openapi_desde_endpoints_modelo(nombre_api, version, modelo)
        nombres_rec_resumen = sorted({
            s
            for r_path in spec_oa.get("paths", {}).keys()
            for s in [next(
                (seg for seg in r_path.split("/") if seg and not seg.startswith("{") and seg not in ("api", "v1", "v2", "v3")),
                "",
            )]
            if s
        })
    else:
        recursos_efectivos = recursos_arg
        if not recursos_efectivos and tablas_modelo:
            recursos_efectivos = ", ".join(t["nombre"] for t in tablas_modelo if t.get("nombre"))
        elif not recursos_efectivos and entidades_modelo:
            recursos_efectivos = ", ".join(e["nombre"] for e in entidades_modelo if e.get("nombre"))

        if not recursos_efectivos:
            return "[ERROR] [INFORMACIÓN FALTANTE] No definido: debes especificar al menos un recurso o módulo en los argumentos o en el modelo del proyecto."

        lista_rec = _parsear_recursos_api(recursos_efectivos)
        if not lista_rec:
            return "[ERROR] [INFORMACIÓN FALTANTE] No definido: no se pudieron interpretar los recursos indicados."
        spec_oa = _construir_openapi_spec(nombre_api, version, lista_rec, modelo=modelo)
        nombres_rec_resumen = [r["plural"] for r in lista_rec]

    doc_md = _generar_markdown_contrato(nombre_api, version, spec_oa, ruta_oa.name, ruta_pm.name, modelo=modelo)
    extra_perm = (
        {
            "recursos": [r["plural"] for r in lista_rec] + [r["singular"] for r in lista_rec],
            "tablas": [r["plural"] for r in lista_rec] + [r["singular"] for r in lista_rec],
        }
        if recursos_arg
        else None
    )
    ok_verif, msg_bloqueo, extraidos_api = verificar_entrega_generador(
        doc_md,
        modelo,
        generador="contrato_api",
        nombre_proyecto=nombre_api.strip(),
        carpeta_log=carpeta if not es_desktop_raiz else None,
        extra_permitidos=extra_perm,
        spec_openapi=spec_oa,
        strict_endpoints_modelo=bool(not recursos_arg and endpoints_modelo),
    )
    if not ok_verif:
        return msg_bloqueo

    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_oa.write_text(json.dumps(spec_oa, indent=2, ensure_ascii=False), encoding="utf-8")

    archivos_api_gen = [ruta_oa.name]
    if incluir_postman:
        spec_pm = _construir_postman_collection(nombre_api, version, spec_oa)
        ruta_pm.write_text(json.dumps(spec_pm, indent=2, ensure_ascii=False), encoding="utf-8")
        archivos_api_gen.append(ruta_pm.name)

    ruta_md.write_text(doc_md, encoding="utf-8")
    archivos_api_gen.append(ruta_md.name)

    if not es_desktop_raiz and not (carpeta / NOMBRE_ARCHIVO_MODELO).is_file():
        try:
            construir_y_guardar_modelo_proyecto(carpeta, nombre_proyecto=nombre_api.strip())
        except Exception:
            pass

    if not es_desktop_raiz:
        eval_api = evaluar_consistencia_artefactos(modelo, ruta_dir=carpeta)
        registrar_generacion_jsonl(
            carpeta,
            generador="contrato_api",
            nombre_proyecto=nombre_api.strip(),
            estado="aprobado",
            archivos_generados=archivos_api_gen,
            modelo=modelo,
            identificadores=extraidos_api,
            casillas_consistencia=eval_api["casillas"],
            errores=eval_api["errores"],
        )

    total_endpoints = sum(len(m) for m in spec_oa.get("paths", {}).values())
    nombres_r = ", ".join(nombres_rec_resumen) or "según modelo"
    pm_txt = f"\n- Colección Postman v2.1: {ruta_pm}" if incluir_postman else ""
    return (
        f"[OK] Contrato de API RESTful generado exitosamente:\n"
        f"- Documentación Técnica (Mermaid + Rutas): {ruta_md}\n"
        f"- Especificación OpenAPI 3.1.0: {ruta_oa}{pm_txt}\n"
        f"- Recursos REST modelados ({len(nombres_rec_resumen)}): {nombres_r} ({total_endpoints} endpoints)"
    )


def auditar_contrato_api(ruta_o_especificacion: str) -> str:
    """Nivel de riesgo: Nivel 0 (Solo lectura). Audita un contrato OpenAPI o lista de rutas REST."""
    if not ruta_o_especificacion or not ruta_o_especificacion.strip():
        return "[ERROR] Especifica la ruta de un archivo OpenAPI JSON o las rutas a evaluar."

    limpio = ruta_o_especificacion.strip().strip('"\' ')
    parece_archivo = bool(
        re.search(r"\.(json|ya?ml)$", limpio, re.IGNORECASE)
        or re.match(r"^[a-zA-Z]:[\\/]", limpio)
        or ("\\" in limpio and "\n" not in limpio and not limpio.lstrip().startswith("{"))
    )
    cand = Path(limpio)
    if not cand.exists():
        try:
            from herramientas.sistema import _resolver_ruta
            cand = Path(_resolver_ruta(limpio))
        except Exception:
            pass

    if parece_archivo and not (cand.exists() and cand.is_file()):
        return f"[ERROR] El archivo de contrato API no existe: '{limpio}'."

    texto = cand.read_text(encoding="utf-8", errors="ignore") if (cand.exists() and cand.is_file()) else limpio
    alertas: List[str] = []
    rutas_evaluadas: List[str] = []

    try:
        data = json.loads(texto)
        paths_dict = data.get("paths", {})
        rutas_evaluadas = list(paths_dict.keys())
        if not data.get("security") and not data.get("components", {}).get("securitySchemes"):
            alertas.append("[SEGURIDAD] La especificación no define esquema de autenticación (ej. Bearer JWT).")
        for r_path, metodos in paths_dict.items():
            post_op = metodos.get("post", {})
            if post_op:
                resps = post_op.get("responses", {})
                if "201" not in resps:
                    alertas.append(f"[ESTÁNDAR HTTP] POST '{r_path}' no declara código '201 Created'.")
                if "400" not in resps and "422" not in resps:
                    alertas.append(f"[VALIDACIÓN] POST '{r_path}' no declara códigos de error de validación (400/422).")
    except Exception:
        rutas_evaluadas = re.findall(r"(/[a-zA-Z0-9_\-/{}]+)", texto)

    if not rutas_evaluadas:
        return "[INFO] No se detectaron rutas de API ('/...') para auditar."

    for ruta in rutas_evaluadas:
        segmentos = [s for s in ruta.split("/") if s and not s.startswith("{") and s not in ("api", "v1", "v2", "v3")]
        for seg in segmentos:
            seg_l = seg.lower()
            if any(seg_l.startswith(v) and (len(seg_l) == len(v) or seg[len(v):len(v)+1].isupper() or "_" in seg_l) for v in _VERBOS_ANTIPATRON):
                alertas.append(f"[ANTIPATRÓN REST] La ruta '{ruta}' contiene verbo de acción ('{seg}'). Usa sustantivos plurales + verbos HTTP.")
            elif not seg_l.endswith("s") and seg_l not in (
                "auth", "login", "logout", "refresh", "health", "status", "me", "bitacora", "auditoria", "historial"
            ):
                alertas.append(f"[CONVENCIÓN REST] El recurso '{seg}' en '{ruta}' está en singular; se recomienda pluralizarlo.")

    puntaje = max(0, 100 - len(alertas) * 12)
    estado = "EXCELENTE" if puntaje >= 85 else ("ACEPTABLE" if puntaje >= 65 else "REQUIERE CORRECCIONES")
    hallazgos = "\n".join(f"  - {a}" for a in alertas) if alertas else "  - [OK] Contrato 100% RESTful, semántica HTTP correcta y seguro."

    return (
        f"[AUDITORÍA DE CONTRATO API]\n"
        f"- Puntaje de Calidad REST: {puntaje}/100 ({estado})\n"
        f"- Rutas analizadas: {len(rutas_evaluadas)}\n\n"
        f"Hallazgos Arquitectónicos:\n{hallazgos}"
    )


TOOLS_MAP: Dict[str, Any] = {
    "disenar_contrato_api": disenar_contrato_api,
    "auditar_contrato_api": auditar_contrato_api,
}

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "disenar_contrato_api",
            "description": "Nivel 1 (Reversible). Diseña el contrato formal de una API REST generando especificación OpenAPI 3.1.0 (Swagger), colección Postman v2.1 y documentación técnica Markdown con diagrama de secuencia Mermaid.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_api": {"type": "string", "description": "Nombre del proyecto o API."},
                    "recursos": {"type": "string", "description": "Recursos de la API separados por coma o punto y coma (ej. 'recurso_a, recurso_b')."},
                    "version": {"type": "string", "description": "Versión de la API (por defecto 'v1')."},
                    "ruta_destino": {"type": "string", "description": "Carpeta donde guardar los archivos (por defecto 'Desktop')."},
                    "incluir_postman": {"type": "boolean", "description": "Si genera además la colección Postman v2.1.0 (por defecto true)."},
                },
                "required": ["nombre_api"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "auditar_contrato_api",
            "description": "Nivel 0 (Solo lectura). Audita un archivo OpenAPI JSON o lista de rutas REST buscando antipatrones (verbos en URLs, recursos en singular, falta de códigos HTTP 201/400/422 o falta de autenticación).",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_o_especificacion": {"type": "string", "description": "Ruta al archivo OpenAPI .json o texto con las rutas de la API."},
                },
                "required": ["ruta_o_especificacion"],
            },
        },
    },
]
