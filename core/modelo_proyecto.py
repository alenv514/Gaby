"""
core/modelo_proyecto.py — Capa 2: Modelo del Proyecto (Fuente Única de Verdad en JSON).

Define el esquema versionado (version_esquema = "1.0"), el validador determinista,
el extractor estructurado por fases y la persistencia atómica de `modelo_proyecto.json`
y `estado_diseno.json` junto al proyecto.
"""
from datetime import datetime
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.hechos_proyecto import (
    _calcular_linea,
    es_identificador_rol_valido,
    es_nombre_carpeta_no_entidad,
    extraer_bloques_codigo_md,
    extraer_endpoints_desde_tabla_md,
    extraer_hechos_proyecto,
    extraer_openapi_desde_texto,
    extraer_tablas_desde_mermaid_er,
    extraer_tablas_desde_texto_sql,
    limpiar_nombre_rol,
    parsear_linea_rol_markdown,
)

VERSION_ESQUEMA_MODELO = "1.0"
NOMBRE_ARCHIVO_MODELO = "modelo_proyecto.json"
NOMBRE_ARCHIVO_ESTADO = "estado_diseno.json"
ETIQUETA_NO_DEFINIDO = "No definido en los artefactos del proyecto"

_CLAVES_METADATA_ENTIDAD = {
    "entidad", "entidades", "pk", "fk", "uk", "campo", "campos",
    "atributo", "atributos", "estado", "estados", "unicidad", "ciclo",
    "ciclo_vida", "nota", "notas", "regla", "reglas", "relacion",
    "relaciones", "indice", "indices", "descripcion", "observacion",
    "observaciones", "resumen", "sin", "nombre", "tabla", "tablas",
    "recurso", "recursos", "modelo", "dependencia", "dependencias",
    "ciclo_de_vida", "politica", "politicas", "tipo", "tipos",
}


def es_nombre_entidad_valido(nombre: str) -> bool:
    """Valida estructuralmente que una cadena represente una entidad de modelo y no un metadato o regla."""
    limpio = re.sub(r"[^\w\-]", "_", str(nombre or "").strip()).strip("_")
    if not limpio or len(limpio) > 48:
        return False
    low = limpio.lower()
    if low in _CLAVES_METADATA_ENTIDAD:
        return False
    if re.match(r"^(?:rn|r|req|rf|rnf|hu)_?\d+$", low):
        return False
    if es_nombre_carpeta_no_entidad(low):
        return False
    return True


def crear_drivers_vacios() -> Dict[str, Any]:
    """Retorna el bloque estructurado por defecto de restricciones y drivers arquitectónicos (Fase 0)."""
    return {
        "tamano_equipo": "",
        "escala_concurrencia": "",
        "invariantes_criticos": [],
        "presupuesto_operativo": "",
        "ejes_de_cambio": [],
        "confirmado_humano": False,
    }


def _normalizar_tag_equipo(valor: str) -> str:
    v = (valor or "").strip().lower()
    if not v:
        return ""
    if v == "1_dev" or v.startswith("1_") or "unitario" in v:
        return "1_dev"
    if v.startswith("equipo_pequeno") or re.search(r"\b[2-5][_\-\s]?(?:devs?|personas?|desarrolladores)?\b", v):
        return "equipo_pequeno_2_5"
    if v.startswith("multi_equipo"):
        return "multi_equipo_6_mas"
    return valor.strip()


def _limpiar_clausulas_negadas_drivers(texto: str) -> str:
    """Elimina cláusulas explícitamente negadas ('prohibido ...', 'descartado ...') para evitar falsos positivos."""
    return re.sub(
        r"\b(?:prohibid[oa]s?|descartad[oa]s?|evitar|no\s+repartir|no\s+usar|sin\s+repartir|jam[aá]s\s+repartir)\b[^.;|\n]*",
        " ",
        texto,
        flags=re.IGNORECASE,
    )


def extraer_drivers_desde_texto(contenido: str) -> Dict[str, Any]:
    """
    Extrae de forma determinista restricciones y drivers arquitectónicos (Fase 0)
    desde JSON estructurado o líneas clave-valor / viñetas / tablas en español neutro.
    """
    base = crear_drivers_vacios()
    if not contenido or not str(contenido).strip():
        return base

    raw = str(contenido).strip()
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            src = parsed.get("drivers_arquitectura") if isinstance(parsed.get("drivers_arquitectura"), dict) else parsed
            for k_str in ("tamano_equipo", "escala_concurrencia", "presupuesto_operativo"):
                if isinstance(src.get(k_str), str) and src[k_str].strip():
                    base[k_str] = src[k_str].strip()
            base["tamano_equipo"] = _normalizar_tag_equipo(base["tamano_equipo"])
            for k_lst in ("invariantes_criticos", "ejes_de_cambio"):
                val_l = src.get(k_lst)
                if isinstance(val_l, list):
                    base[k_lst] = [str(x).strip() for x in val_l if str(x).strip()]
                elif isinstance(val_l, str) and val_l.strip():
                    base[k_lst] = [x.strip() for x in val_l.split(",") if x.strip()]
            if isinstance(src.get("confirmado_humano"), bool):
                base["confirmado_humano"] = src["confirmado_humano"]
            if any(base[k] for k in ("tamano_equipo", "escala_concurrencia", "invariantes_criticos", "presupuesto_operativo", "ejes_de_cambio")):
                return base
    except Exception:
        pass

    low = raw.lower()
    low_afirmativo = _limpiar_clausulas_negadas_drivers(low)

    # 1. Tamaño del equipo (evaluado sobre cláusulas afirmativas sin negaciones)
    if re.search(
        r"\b(1_dev|(?:1|un|una)\s+(?:solo\s+|sola\s+|[uú]nico\s+)?(?:desarrollador|dev|persona|programador|ingeniero)|desarrollador\s+[uú]nico|individual|solo\s+dev|equipo\s+unitario)\b",
        low_afirmativo,
    ):
        base["tamano_equipo"] = "1_dev"
    elif re.search(
        r"\b(equipo_pequeno[a-z0-9_]*|equipo\s+peque[nñ]o|[2-5]\s*(?:a\s*[2-5]\s*)?(?:desarrolladores|devs|personas)|2-5)\b",
        low_afirmativo,
    ):
        base["tamano_equipo"] = "equipo_pequeno_2_5"
    elif re.search(
        r"\b(multi_equipo_6_mas|multi[_\-\s]?equipo|m[uú]ltiples\s+equipos|varios\s+equipos|[6-9]\+?\s*desarrolladores|\d{2,}\s*desarrolladores|escuadrones)\b",
        low_afirmativo,
    ):
        base["tamano_equipo"] = "multi_equipo_6_mas"

    # 2. Escala y concurrencia
    if re.search(r"\b(alta_distribuida|alta\s+concurrencia|miles\s+de\s+(?:usuarios|peticiones)|carga\s+masiva|escalado\s+horizontal\s+distribuido|tr[aá]fico\s+masivo)\b", low_afirmativo):
        base["escala_concurrencia"] = "alta_distribuida"
    elif re.search(r"\b(media_transaccional|concurrencia\s+media|carga\s+media|cientos\s+de\s+usuarios|concurrencia\s+moderada)\b", low_afirmativo):
        base["escala_concurrencia"] = "media_transaccional"
    elif re.search(r"\b(baja_local|baja\s+concurrencia|pocos\s+usuarios|uso\s+local|uso\s+interno\s+peque[nñ]o|baja\s+carga|alcance\s+reducido)\b", low_afirmativo):
        base["escala_concurrencia"] = "baja_local"

    # 3. Presupuesto operativo / despliegue
    if re.search(r"\b(minimo_un_proceso|un\s+solo\s+proceso|un\s+[uú]nico\s+proceso|servidor\s+[uú]nico|servidor\s+local|despliegue\s+[uú]nico|presupuesto\s+m[ií]nimo|bajo\s+costo|cero\s+infraestructura\s+compleja)\b", low_afirmativo):
        base["presupuesto_operativo"] = "minimo_un_proceso"
    elif re.search(r"\b(moderado_nube_administrada|nube\s+administrada|presupuesto\s+moderado|servicio\s+administrado)\b", low_afirmativo):
        base["presupuesto_operativo"] = "moderado_nube_administrada"
    elif re.search(r"\b(alto_orquestado|cl[uú]ster\s+distribuido|orquestaci[oó]n\s+distribuida|presupuesto\s+alto|m[uú]ltiples\s+nodos)\b", low_afirmativo):
        base["presupuesto_operativo"] = "alto_orquestado"

    # 4. Invariantes críticos
    patrones_inv = (
        ("transacciones_acid", r"\b(transacciones_acid|\bacid\b|atomicidad|consistencia\s+fuerte|for\s+update|bloqueo\s+pesimista)\b"),
        ("idempotencia", r"\b(idempotencia|idempotente|doble\s+env[ií]o|doble\s+clic|sin\s+duplicados|unicidad\s+estricta)\b"),
        ("aislamiento_tenant", r"\b(aislamiento_tenant|multi[\-\s]?tenant|aislamiento\s+por\s+organizaci[oó]n|\brls\b)\b"),
        ("operacion_offline", r"\b(operacion_offline|offline|sin\s+conexi[oó]n|sincronizaci[oó]n\s+diferida|sincronizaci[oó]n\s+posterior|local[\-\s]first)\b"),
        ("baja_latencia_eventos", r"\b(baja_latencia_eventos|streaming|telemetr[ií]a|eventos\s+as[ií]ncronos|pub\s*/?\s*sub|cola\s+de\s+eventos|tiempo\s+real)\b"),
        ("alcance_crud_simple", r"\b(alcance_crud_simple|crud\s+simple|crud\s+directo|abm\s+simple|formulario\s+directo|alcance\s+acotado)\b"),
        ("aislamiento_dominio", r"\b(aislamiento_dominio|dominio\s+complejo|puertos\s+y\s+adaptadores|independencia\s+de\s+infraestructura|hexagonal)\b"),
    )
    invs: List[str] = []
    for tag_inv, rx_inv in patrones_inv:
        if re.search(rx_inv, low_afirmativo) and tag_inv not in invs:
            invs.append(tag_inv)
    base["invariantes_criticos"] = invs

    # 5. Ejes de cambio probable
    patrones_ejes = (
        ("reglas_dominio", r"\b(reglas_dominio|cambian?\s+(?:seguido\s+)?las?\s+reglas|eje[s]?\s+de\s+cambio[^\n]*reglas\s+de\s+negocio|evoluci[oó]n\s+de\s+reglas|validaciones\s+de\s+negocio|l[oó]gica\s+de\s+dominio)\b"),
        ("integraciones_externas", r"\b(integraciones_externas|adaptadores\s+externos|proveedores\s+externos|servicios\s+externos|cambio\s+de\s+adaptador)\b"),
        ("interfaz_presentacion", r"\b(interfaz_presentacion|cambios?\s+de\s+vistas?|cambian?\s+las?\s+vistas?|nuevas?\s+pantallas?|interfaz\s+de\s+usuario|presentaci[oó]n)\b"),
        ("volumen_eventos", r"\b(volumen_eventos|nuevos?\s+consumidores?|flujos?\s+as[ií]ncronos?|escalado\s+de\s+eventos)\b"),
        ("esquema_datos", r"\b(esquema_datos|nuevos?\s+atributos?|evoluci[oó]n\s+de\s+esquema|campos?\s+adicionales)\b"),
    )
    ejes: List[str] = []
    for tag_eje, rx_eje in patrones_ejes:
        if re.search(rx_eje, low_afirmativo) and tag_eje not in ejes:
            ejes.append(tag_eje)
    base["ejes_de_cambio"] = ejes
    return base


def fusionar_drivers_arquitectura(
    actual: Optional[Dict[str, Any]],
    nuevo: Optional[Dict[str, Any]],
    confirmado_humano: Optional[bool] = None,
) -> Dict[str, Any]:
    """Combina de forma no destructiva dos diccionarios de `drivers_arquitectura`."""
    res = crear_drivers_vacios()
    for fuente in (actual, nuevo):
        if not isinstance(fuente, dict):
            continue
        for k_s in ("tamano_equipo", "escala_concurrencia", "presupuesto_operativo"):
            val_s = str(fuente.get(k_s) or "").strip()
            if val_s:
                res[k_s] = _normalizar_tag_equipo(val_s) if k_s == "tamano_equipo" else val_s
        for k_l in ("invariantes_criticos", "ejes_de_cambio"):
            for item in (fuente.get(k_l) or []):
                it_s = str(item or "").strip()
                if it_s and it_s not in res[k_l]:
                    res[k_l].append(it_s)
        if bool(fuente.get("confirmado_humano")):
            res["confirmado_humano"] = True
    if confirmado_humano is not None:
        res["confirmado_humano"] = bool(confirmado_humano)
    return res


def crear_modelo_vacio(nombre_proyecto: str, descripcion: str = "") -> Dict[str, Any]:
    """Crea una instancia base del Modelo del Proyecto con esquema versionado 1.0."""
    ahora = datetime.now().isoformat()
    return {
        "version_esquema": VERSION_ESQUEMA_MODELO,
        "nombre_proyecto": (nombre_proyecto or "Proyecto").strip(),
        "descripcion": (descripcion or "").strip(),
        "fase_actual": 1,
        "fases_aprobadas": [],
        "drivers_arquitectura": crear_drivers_vacios(),
        "decisiones_adr": [],
        "stack": {
            "verificado": "",
            "dependencias_presentes": [],
            "dependencias_ausentes": [],
            "cliente_datos_label": "",
            "scripts": {},
            "tiene_manifiesto": False,
            "manifiestos_leidos": [],
        },
        "reglas_negocio": [],
        "reglas_negocio_detalle": [],
        "entidades": [],
        "roles_permisos": [],
        "tablas": [],
        "endpoints": [],
        "schemas_api": [],
        "componentes": [],
        "registro_fuentes": [],
        "historial_fases": {},
        "verificaciones": {
            "verificado": [],
            "no_verificado": [],
            "problemas_abiertos": [],
        },
        "iniciado_en": ahora,
        "actualizado_en": ahora,
    }


def validar_modelo_proyecto(modelo: Any) -> Tuple[bool, List[str]]:
    """
    Valida determinísticamente que un diccionario cumpla con el esquema versionado 1.0
    del Modelo del Proyecto (Capa 2).
    Retorna (es_valido, lista_de_errores).
    """
    errores: List[str] = []
    if not isinstance(modelo, dict):
        return False, ["El modelo del proyecto debe ser un objeto JSON (dict)."]

    if modelo.get("version_esquema") != VERSION_ESQUEMA_MODELO:
        errores.append(
            f"version_esquema inválida o ausente: se esperaba '{VERSION_ESQUEMA_MODELO}', "
            f"se recibió '{modelo.get('version_esquema')}'."
        )

    nombre = modelo.get("nombre_proyecto")
    if not isinstance(nombre, str) or not nombre.strip():
        errores.append("nombre_proyecto debe ser una cadena no vacía.")

    if not isinstance(modelo.get("fase_actual"), int) or int(modelo.get("fase_actual", -1)) < 0:
        errores.append("fase_actual debe ser un entero >= 0.")

    if not isinstance(modelo.get("fases_aprobadas"), list) or not all(
        isinstance(x, int) for x in modelo.get("fases_aprobadas", [])
    ):
        errores.append("fases_aprobadas debe ser una lista de enteros.")

    drivers = modelo.get("drivers_arquitectura")
    if drivers is not None:
        if not isinstance(drivers, dict):
            errores.append("drivers_arquitectura debe ser un objeto JSON.")
        else:
            for k_ds in ("tamano_equipo", "escala_concurrencia", "presupuesto_operativo"):
                if k_ds in drivers and not isinstance(drivers.get(k_ds), str):
                    errores.append(f"drivers_arquitectura.{k_ds} debe ser de tipo str.")
            for k_dl in ("invariantes_criticos", "ejes_de_cambio"):
                if k_dl in drivers and not isinstance(drivers.get(k_dl), list):
                    errores.append(f"drivers_arquitectura.{k_dl} debe ser de tipo list.")
            if "confirmado_humano" in drivers and not isinstance(drivers.get("confirmado_humano"), bool):
                errores.append("drivers_arquitectura.confirmado_humano debe ser de tipo bool.")

    adrs_mod = modelo.get("decisiones_adr")
    if adrs_mod is not None:
        if not isinstance(adrs_mod, list):
            errores.append("decisiones_adr debe ser una lista.")
        else:
            for idx_a, adr_it in enumerate(adrs_mod):
                if not isinstance(adr_it, dict) or not str(adr_it.get("id") or "").strip() or not str(adr_it.get("decision") or "").strip():
                    errores.append(f"decisiones_adr[{idx_a}] requiere 'id' y 'decision' no vacíos.")

    stack = modelo.get("stack")
    if not isinstance(stack, dict):
        errores.append("stack debe ser un objeto JSON.")
    else:
        for k_st, tipo_esp in (
            ("verificado", str),
            ("dependencias_presentes", list),
            ("dependencias_ausentes", list),
            ("cliente_datos_label", str),
            ("scripts", dict),
            ("tiene_manifiesto", bool),
            ("manifiestos_leidos", list),
        ):
            if not isinstance(stack.get(k_st), tipo_esp):
                errores.append(f"stack.{k_st} debe ser de tipo {tipo_esp.__name__}.")

    for clave_lista in (
        "reglas_negocio",
        "reglas_negocio_detalle",
        "entidades",
        "roles_permisos",
        "tablas",
        "endpoints",
        "schemas_api",
        "componentes",
        "registro_fuentes",
    ):
        if not isinstance(modelo.get(clave_lista), list):
            errores.append(f"La sección '{clave_lista}' debe ser una lista.")

    # Validar estructura interna de tablas y columnas
    for idx_t, tab in enumerate(modelo.get("tablas") if isinstance(modelo.get("tablas"), list) else []):
        if not isinstance(tab, dict) or not str(tab.get("nombre") or "").strip():
            errores.append(f"tablas[{idx_t}] carece de 'nombre' válido.")
            continue
        if not isinstance(tab.get("columnas"), list):
            errores.append(f"tablas[{idx_t}] ('{tab['nombre']}') debe tener lista 'columnas'.")
        else:
            for idx_c, col in enumerate(tab["columnas"]):
                if not isinstance(col, dict) or not str(col.get("nombre") or "").strip():
                    errores.append(f"tablas[{idx_t}].columnas[{idx_c}] carece de 'nombre'.")
                if not isinstance(col.get("origen"), dict) or not col["origen"].get("archivo"):
                    errores.append(f"tablas[{idx_t}].columnas[{idx_c}] carece de 'origen.archivo'.")
        if not isinstance(tab.get("origen"), dict) or not tab["origen"].get("archivo"):
            errores.append(f"tablas[{idx_t}] ('{tab['nombre']}') carece de 'origen.archivo'.")

    # Validar estructura interna de endpoints
    for idx_e, ep in enumerate(modelo.get("endpoints") if isinstance(modelo.get("endpoints"), list) else []):
        if not isinstance(ep, dict):
            errores.append(f"endpoints[{idx_e}] debe ser un objeto.")
            continue
        if not str(ep.get("metodo") or "").strip() or not str(ep.get("ruta") or "").startswith("/"):
            errores.append(f"endpoints[{idx_e}] requiere 'metodo' y 'ruta' iniciando con '/'.")
        if not isinstance(ep.get("origen"), dict) or not ep["origen"].get("archivo"):
            errores.append(f"endpoints[{idx_e}] carece de 'origen.archivo'.")

    # Validar estructura interna de entidades
    for idx_en, ent in enumerate(modelo.get("entidades") if isinstance(modelo.get("entidades"), list) else []):
        if not isinstance(ent, dict) or not str(ent.get("nombre") or "").strip():
            errores.append(f"entidades[{idx_en}] carece de 'nombre'.")
            continue
        if not isinstance(ent.get("origen"), dict) or not ent["origen"].get("archivo"):
            errores.append(f"entidades[{idx_en}] ('{ent.get('nombre')}') carece de 'origen.archivo'.")

    # Validar estructura interna de roles_permisos
    for idx_r, rp in enumerate(modelo.get("roles_permisos") if isinstance(modelo.get("roles_permisos"), list) else []):
        if not isinstance(rp, dict) or not str(rp.get("rol") or "").strip():
            errores.append(f"roles_permisos[{idx_r}] carece de 'rol'.")
            continue
        if not isinstance(rp.get("origen"), dict) or not rp["origen"].get("archivo"):
            errores.append(f"roles_permisos[{idx_r}] ('{rp.get('rol')}') carece de 'origen.archivo'.")

    return len(errores) == 0, errores


def _guardar_json_atomico_modelo(ruta: Path, datos: Dict[str, Any]) -> None:
    """Persiste un diccionario JSON de forma atómica usando archivo temporal .tmp y replace()."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temp_path = ruta.with_suffix(ruta.suffix + ".tmp")
    temp_path.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    temp_path.replace(ruta)


def extraer_datos_estructurados_de_fase(
    fase_num: int,
    contenido: str,
    archivo_origen: str = NOMBRE_ARCHIVO_ESTADO,
) -> Dict[str, Any]:
    """
    Parsea de forma determinista el contenido registrado en una fase de diseño (1..10)
    y extrae reglas de negocio, entidades, roles y permisos, tablas SQL, endpoints OpenAPI
    y componentes, adjuntando su origen exacto.
    """
    extraido: Dict[str, Any] = {
        "reglas_negocio": [],
        "reglas_negocio_detalle": [],
        "entidades": [],
        "roles_permisos": [],
        "tablas": [],
        "endpoints": [],
        "schemas_api": [],
        "componentes": [],
    }
    if not contenido or not contenido.strip():
        return extraido

    etiqueta_origen = f"{archivo_origen}#fase_{fase_num}"
    lineas = contenido.splitlines()

    # 1. Extraer bloques fenced si el contenido de la fase incluye ```sql, ```yaml, ```json, ```mermaid
    bloques = extraer_bloques_codigo_md(contenido, archivo_origen=etiqueta_origen)
    for b in bloques:
        lang = b["lenguaje"]
        cont = b["contenido"]
        l_ini = b["linea_inicio"]
        if lang == "sql" or (not lang and re.search(r"\bCREATE\s+TABLE\b", cont, re.IGNORECASE)):
            tabs, roles_sql = extraer_tablas_desde_texto_sql(cont, archivo_origen=etiqueta_origen, linea_base=l_ini)
            extraido["tablas"].extend(tabs)
            for r_sql in roles_sql:
                extraido["roles_permisos"].append({
                    "rol": r_sql,
                    "permisos": [],
                    "origen": {"archivo": etiqueta_origen, "linea": l_ini},
                })
        elif lang in ("json", "yaml", "yml", "openapi", "swagger") or (
            not lang and "paths" in cont and any(k in cont for k in ("openapi", "swagger"))
        ):
            eps, scs = extraer_openapi_desde_texto(cont, archivo_origen=etiqueta_origen, linea_base=l_ini)
            extraido["endpoints"].extend(eps)
            extraido["schemas_api"].extend(scs)
        elif lang == "mermaid" and "erdiagram" in cont.lower():
            tabs_er = extraer_tablas_desde_mermaid_er(cont, archivo_origen=etiqueta_origen, linea_base=l_ini)
            extraido["tablas"].extend(tabs_er)

    # También soportar SQL o OpenAPI directo sin fences en fases 4 y 5
    if not extraido["tablas"] and re.search(r"\bCREATE\s+TABLE\b", contenido, re.IGNORECASE):
        tabs_dir, roles_dir = extraer_tablas_desde_texto_sql(contenido, archivo_origen=etiqueta_origen, linea_base=1)
        extraido["tablas"].extend(tabs_dir)
        for r_sql in roles_dir:
            extraido["roles_permisos"].append({
                "rol": r_sql,
                "permisos": [],
                "origen": {"archivo": etiqueta_origen, "linea": 1},
            })

    if not extraido["endpoints"] and "paths" in contenido and any(k in contenido for k in ("openapi", "swagger")):
        eps_dir, scs_dir = extraer_openapi_desde_texto(contenido, archivo_origen=etiqueta_origen, linea_base=1)
        extraido["endpoints"].extend(eps_dir)
        extraido["schemas_api"].extend(scs_dir)

    eps_tabla_md = extraer_endpoints_desde_tabla_md(contenido, archivo_origen=etiqueta_origen)
    if eps_tabla_md:
        extraido["endpoints"].extend(eps_tabla_md)

    # 2. Fase 1: Reglas de negocio
    if fase_num == 1:
        reglas_txt: List[str] = []
        reglas_det: List[Dict[str, Any]] = []
        for num_l, raw_l in enumerate(lineas, 1):
            l_s = raw_l.strip()
            if not l_s or l_s.startswith("#"):
                continue
            if re.match(r"^(\d+[\.\)]|\-|\*)\s+", l_s):
                reglas_txt.append(l_s)
                reglas_det.append({
                    "id": f"R-{len(reglas_det) + 1:02d}",
                    "texto": l_s,
                    "origen": {"archivo": etiqueta_origen, "linea": num_l},
                })
        if not reglas_txt:
            for num_l, raw_l in enumerate(lineas, 1):
                l_s = raw_l.strip()
                if l_s and not l_s.startswith("#"):
                    reglas_txt.append(l_s)
                    reglas_det.append({
                        "id": f"R-{len(reglas_det) + 1:02d}",
                        "texto": l_s,
                        "origen": {"archivo": etiqueta_origen, "linea": num_l},
                    })
        extraido["reglas_negocio"] = reglas_txt
        extraido["reglas_negocio_detalle"] = reglas_det

    # 3. Fase 2: Entidades y Ciclo de Vida (tablas Markdown, DSL `entidad(a,b)` o listas)
    elif fase_num == 2:
        vistas_ent: set = set()
        for num_l, raw_l in enumerate(lineas, 1):
            l_s = raw_l.strip()
            if not l_s or l_s.startswith("#"):
                continue
            if l_s.startswith("|") and l_s.endswith("|"):
                celdas = [c.strip().strip("*`") for c in l_s.strip("|").split("|")]
                if not celdas or not celdas[0]:
                    continue
                c0_low = celdas[0].lower()
                if re.match(r"^[:\-]+$", c0_low) or c0_low in _CLAVES_METADATA_ENTIDAD:
                    continue
                nom_ent = re.sub(r"[^\w\-]", "_", celdas[0]).strip("_")
                if es_nombre_entidad_valido(nom_ent) and nom_ent.lower() not in vistas_ent:
                    vistas_ent.add(nom_ent.lower())
                    atributos = [x.strip() for x in celdas[1].split(",") if x.strip()] if len(celdas) > 1 else []
                    estados = [x.strip() for x in celdas[2].split(",") if x.strip()] if len(celdas) > 2 else []
                    extraido["entidades"].append({
                        "nombre": nom_ent,
                        "atributos": atributos,
                        "estados": estados,
                        "origen": {"archivo": etiqueta_origen, "linea": num_l},
                    })
            else:
                l_limpia = re.sub(r"^(\d+[\.\)]|\-|\*)\s*", "", l_s).strip()
                m_kv = re.match(r"^\*{0,2}`?([A-Za-z_áéíóúñÁÉÍÓÚÑ\s]{1,35}?)`?\*{0,2}\s*:\s*(.+)$", l_limpia)
                if m_kv:
                    clave_kv = re.sub(r"[^\w]", "_", m_kv.group(1).strip().lower()).strip("_")
                    if clave_kv in ("entidad", "entidades"):
                        for tok_bt in re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", m_kv.group(2)):
                            if es_nombre_entidad_valido(tok_bt) and tok_bt.lower() not in vistas_ent:
                                vistas_ent.add(tok_bt.lower())
                                extraido["entidades"].append({
                                    "nombre": tok_bt,
                                    "atributos": [],
                                    "estados": [],
                                    "origen": {"archivo": etiqueta_origen, "linea": num_l},
                                })
                        continue
                    if clave_kv in _CLAVES_METADATA_ENTIDAD:
                        continue
                m_dsl = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(([^)]+)\))?(?:\s*:\s*(.+))?$", l_limpia)
                if m_dsl:
                    nom_ent = m_dsl.group(1).strip()
                    if es_nombre_entidad_valido(nom_ent) and nom_ent.lower() not in vistas_ent:
                        vistas_ent.add(nom_ent.lower())
                        attrs = [x.strip() for x in (m_dsl.group(2) or "").split(",") if x.strip()]
                        ests = [x.strip() for x in (m_dsl.group(3) or "").split(",") if x.strip()]
                        extraido["entidades"].append({
                            "nombre": nom_ent,
                            "atributos": attrs,
                            "estados": ests,
                            "origen": {"archivo": etiqueta_origen, "linea": num_l},
                        })

    # 4. Fase 3: Roles y Permisos
    elif fase_num == 3:
        vistos_roles: set = set()
        en_seccion_roles = True
        en_bloque_cod = False
        indent_rol_actual: Optional[int] = None
        rol_actual_obj: Optional[Dict[str, Any]] = None
        nombres_tab_f3 = {str(t.get("nombre")).lower() for t in extraido["tablas"] if isinstance(t, dict) and t.get("nombre")}

        for num_l, raw_l in enumerate(lineas, 1):
            l_s = raw_l.strip()
            if l_s.startswith("```"):
                en_bloque_cod = not en_bloque_cod
                continue
            if en_bloque_cod or not l_s:
                continue
            if l_s.startswith("#"):
                hdr_low = l_s.lstrip("#").strip().lower()
                indent_rol_actual = None
                rol_actual_obj = None
                if re.search(r"\b(?:rol|roles|actor|actores|perfil|perfiles)\b", hdr_low) and not any(
                    k in hdr_low for k in ("matriz", "entidad", "tabla", "recurso", "permiso por", "regla")
                ):
                    en_seccion_roles = True
                else:
                    en_seccion_roles = False
                continue
            if not en_seccion_roles:
                continue
            indent_l = len(raw_l) - len(raw_l.lstrip())
            if l_s.startswith("|") and l_s.endswith("|"):
                celdas = [c.strip().strip("*`") for c in l_s.strip("|").split("|")]
                if not celdas or not celdas[0]:
                    continue
                rol_nom = limpiar_nombre_rol(celdas[0])
                if re.match(r"^[:\-]+$", rol_nom) or not es_identificador_rol_valido(rol_nom, nombres_tab_f3):
                    continue
                if rol_nom.lower() not in vistos_roles:
                    vistos_roles.add(rol_nom.lower())
                    permisos = [c for c in celdas[1:] if c]
                    rol_actual_obj = {
                        "rol": rol_nom,
                        "permisos": permisos,
                        "origen": {"archivo": etiqueta_origen, "linea": num_l},
                    }
                    indent_rol_actual = None
                    extraido["roles_permisos"].append(rol_actual_obj)
            elif re.match(r"^(?:\d+[\.\)]|\-|\*)\s+", l_s):
                l_limpia = re.sub(r"^(?:\d+[\.\)]|\-|\*)\s+", "", l_s).strip()
                if rol_actual_obj is not None and indent_rol_actual is not None and indent_l > indent_rol_actual:
                    if l_limpia:
                        rol_actual_obj["permisos"].append(l_limpia.strip("*` "))
                    continue
                rol_nom, permisos = parsear_linea_rol_markdown(l_limpia)
                if rol_nom and es_identificador_rol_valido(rol_nom, nombres_tab_f3):
                    if rol_nom.lower() not in vistos_roles:
                        vistos_roles.add(rol_nom.lower())
                        rol_actual_obj = {
                            "rol": rol_nom,
                            "permisos": permisos,
                            "origen": {"archivo": etiqueta_origen, "linea": num_l},
                        }
                        indent_rol_actual = indent_l
                        extraido["roles_permisos"].append(rol_actual_obj)
                    else:
                        rol_actual_obj = next(
                            (x for x in extraido["roles_permisos"] if x["rol"].lower() == rol_nom.lower()),
                            None,
                        )
                        indent_rol_actual = indent_l

    # 5. Fase 6 o 7: Componentes / Módulos
    elif fase_num in (6, 7):
        vistos_comp: set = set()
        en_bloque_comp = True
        for num_l, raw_l in enumerate(lineas, 1):
            l_s = raw_l.strip()
            if not l_s or l_s.startswith("```"):
                continue
            if l_s.startswith("#"):
                hdr_c = l_s.lstrip("#").strip().lower()
                en_bloque_comp = not any(k in hdr_c for k in ("regla", "pantalla", "compuerta", "flujo", "no negociable"))
                continue
            if not en_bloque_comp:
                continue
            l_limpia = re.sub(r"^(\d+[\.\)]|\-|\*)\s*", "", l_s).strip().strip("*`")
            if not l_limpia or re.search(r"\b(?:GET|POST|PUT|PATCH|DELETE)\s+/", l_limpia, re.IGNORECASE):
                continue
            if ":" in l_limpia and len(l_limpia) > 45:
                cand_pre = l_limpia.split(":", 1)[0].strip().strip("*`")
                if cand_pre and len(cand_pre) <= 40 and not cand_pre.lower().startswith(("artefacto", "stack", "nota")):
                    l_limpia = cand_pre
                else:
                    continue
            if len(l_limpia) <= 55 and l_limpia.lower() not in vistos_comp and not l_limpia.endswith((".", ":")):
                vistos_comp.add(l_limpia.lower())
                extraido["componentes"].append({
                    "nombre": l_limpia,
                    "origen": {"archivo": etiqueta_origen, "linea": num_l},
                })

    return extraido


def construir_y_guardar_modelo_proyecto(
    carpeta: Path,
    nombre_proyecto: str = "",
    descripcion: str = "",
    stack_hint: str = "auto",
    estado_base: Optional[Dict[str, Any]] = None,
    persistir: bool = True,
) -> Dict[str, Any]:
    """
    Construye, sincroniza, valida y persiste atómicamente el Modelo del Proyecto (Capa 2)
    en `<carpeta>/modelo_proyecto.json` y `<carpeta>/estado_diseno.json`.
    Combina de forma determinista el estado por fases con los artefactos reales en disco.
    """
    if persistir:
        carpeta.mkdir(parents=True, exist_ok=True)
    ruta_estado = carpeta / NOMBRE_ARCHIVO_ESTADO
    ruta_modelo = carpeta / NOMBRE_ARCHIVO_MODELO

    existente: Dict[str, Any] = {}
    if isinstance(estado_base, dict):
        existente = dict(estado_base)
    elif ruta_modelo.is_file():
        try:
            existente = json.loads(ruta_modelo.read_text(encoding="utf-8"))
        except Exception:
            existente = {}
    elif ruta_estado.is_file():
        try:
            existente = json.loads(ruta_estado.read_text(encoding="utf-8"))
        except Exception:
            existente = {}

    nom_final = (
        (nombre_proyecto or "").strip()
        or str(existente.get("nombre_proyecto") or "").strip()
        or carpeta.name
        or "Proyecto"
    )
    desc_final = (descripcion or "").strip() or str(existente.get("descripcion") or "").strip()

    modelo = crear_modelo_vacio(nom_final, desc_final)
    modelo["iniciado_en"] = str(existente.get("iniciado_en") or modelo["iniciado_en"])
    modelo["actualizado_en"] = datetime.now().isoformat()
    fase_act_raw = existente.get("fase_actual")
    modelo["fase_actual"] = int(fase_act_raw) if isinstance(fase_act_raw, int) and fase_act_raw >= 0 else 1
    modelo["fases_aprobadas"] = sorted({
        int(x) for x in (existente.get("fases_aprobadas") or []) if isinstance(x, (int, str)) and str(x).isdigit()
    })
    modelo["historial_fases"] = dict(existente.get("historial_fases") or {})
    if isinstance(existente.get("verificaciones"), dict):
        modelo["verificaciones"] = dict(existente["verificaciones"])

    meta_f0 = modelo["historial_fases"].get("fase_0")
    drivers_f0 = (
        extraer_drivers_desde_texto(str(meta_f0.get("contenido") or ""))
        if isinstance(meta_f0, dict) and str(meta_f0.get("contenido") or "").strip()
        else crear_drivers_vacios()
    )
    drivers_json_prev = existente.get("drivers_arquitectura") if isinstance(existente.get("drivers_arquitectura"), dict) else None
    drivers_base = fusionar_drivers_arquitectura(
        drivers_f0,
        drivers_json_prev,
        confirmado_humano=bool(
            (drivers_json_prev or {}).get("confirmado_humano")
            or (isinstance(meta_f0, dict) and meta_f0.get("aprobada"))
            or 0 in modelo["fases_aprobadas"]
        ),
    )
    modelo["drivers_arquitectura"] = drivers_base

    adrs_map: Dict[str, Dict[str, Any]] = {}
    for adr_prev in existente.get("decisiones_adr") or []:
        if isinstance(adr_prev, dict) and str(adr_prev.get("id") or "").strip() and str(adr_prev.get("decision") or "").strip():
            adrs_map[str(adr_prev["id"]).strip()] = dict(adr_prev)
    modelo["decisiones_adr"] = list(adrs_map.values())

    # 1. Extraer hechos desde artefactos en disco (.sql, .json/.yaml OpenAPI, bloques en .md, manifiestos)
    hechos = extraer_hechos_proyecto(
        carpeta,
        nombre_proyecto=nom_final,
        descripcion=desc_final,
        stack_hint=stack_hint,
    )

    modelo["stack"] = {
        "verificado": str(hechos.get("stack_verificado") or ""),
        "dependencias_presentes": sorted(list(hechos.get("dependencias_presentes") or [])),
        "dependencias_ausentes": list(hechos.get("dependencias_ausentes") or []),
        "cliente_datos_label": str(hechos.get("cliente_datos_label") or ""),
        "scripts": dict(hechos.get("scripts") or {}),
        "tiene_manifiesto": bool(hechos.get("tiene_manifiesto")),
        "manifiestos_leidos": list(hechos.get("manifiestos_leidos") or []),
    }

    tablas_map: Dict[str, Dict[str, Any]] = {}
    endpoints_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    schemas_map: Dict[str, Dict[str, Any]] = {}
    entidades_map: Dict[str, Dict[str, Any]] = {}
    roles_map: Dict[str, Dict[str, Any]] = {}
    componentes_map: Dict[str, Dict[str, Any]] = {}
    reglas_txt_list: List[str] = []
    reglas_det_list: List[Dict[str, Any]] = []
    fuentes_list: List[Dict[str, Any]] = list(hechos.get("registro_fuentes") or [])
    fuentes_vistas: Set[Tuple[str, str, str]] = {
        (f["tipo"], f["identificador"], f["archivo"]) for f in fuentes_list
    }

    def _add_fuente(tipo: str, ident: str, orig: Dict[str, Any]) -> None:
        arch = str(orig.get("archivo") or NOMBRE_ARCHIVO_ESTADO)
        lin = max(1, int(orig.get("linea") or 1))
        clave = (tipo, ident, arch)
        if clave not in fuentes_vistas:
            fuentes_vistas.add(clave)
            fuentes_list.append({"tipo": tipo, "identificador": ident, "archivo": arch, "linea": lin})

    # 2. Poblar desde lo ya existente en el estado y desde historial_fases
    for reg_raw in existente.get("reglas_negocio") or []:
        if isinstance(reg_raw, dict):
            txt_r = str(reg_raw.get("texto") or "").strip()
            orig_r = reg_raw.get("origen") if isinstance(reg_raw.get("origen"), dict) else {"archivo": NOMBRE_ARCHIVO_ESTADO, "linea": 1}
        else:
            txt_r = str(reg_raw).strip()
            orig_r = {"archivo": NOMBRE_ARCHIVO_ESTADO, "linea": 1}
        if txt_r and txt_r not in reglas_txt_list:
            reglas_txt_list.append(txt_r)
            rid = f"R-{len(reglas_det_list) + 1:02d}"
            reglas_det_list.append({"id": rid, "texto": txt_r, "origen": orig_r})
            _add_fuente("regla_negocio", rid, orig_r)

    tiene_f2_hist = any(re.search(r"(?:^|_)2$", str(k)) for k in modelo["historial_fases"])
    tiene_f3_hist = any(re.search(r"(?:^|_)3$", str(k)) for k in modelo["historial_fases"])

    for ent_prev in existente.get("entidades") or []:
        if isinstance(ent_prev, dict) and ent_prev.get("nombre") and es_nombre_entidad_valido(str(ent_prev["nombre"])):
            orig_e = ent_prev.get("origen") if isinstance(ent_prev.get("origen"), dict) else {"archivo": NOMBRE_ARCHIVO_ESTADO, "linea": 1}
            if tiene_f2_hist and orig_e.get("archivo") == f"{NOMBRE_ARCHIVO_ESTADO}#fase_2":
                continue
            k_e = str(ent_prev["nombre"]).lower()
            ent_copia = dict(ent_prev)
            ent_copia["nombre"] = str(ent_prev["nombre"])
            ent_copia["atributos"] = list(ent_prev.get("atributos") or [])
            ent_copia["estados"] = list(ent_prev.get("estados") or [])
            ent_copia["origen"] = orig_e
            entidades_map[k_e] = ent_copia
            _add_fuente("entidad", str(ent_prev["nombre"]), orig_e)

    for rp_prev in existente.get("roles_permisos") or []:
        if isinstance(rp_prev, dict) and rp_prev.get("rol"):
            orig_r = rp_prev.get("origen") if isinstance(rp_prev.get("origen"), dict) else {"archivo": NOMBRE_ARCHIVO_ESTADO, "linea": 1}
            if tiene_f3_hist and orig_r.get("archivo") == f"{NOMBRE_ARCHIVO_ESTADO}#fase_3":
                continue
            rol_lim = limpiar_nombre_rol(str(rp_prev["rol"]))
            if not es_identificador_rol_valido(rol_lim):
                continue
            k_r = rol_lim.lower()
            roles_map[k_r] = {
                "rol": rol_lim,
                "permisos": list(rp_prev.get("permisos") or []),
                "origen": orig_r,
            }
            _add_fuente("rol", rol_lim, orig_r)

    for t_prev in existente.get("tablas") or []:
        if isinstance(t_prev, dict) and t_prev.get("nombre"):
            tablas_map[str(t_prev["nombre"]).lower()] = t_prev

    for ep_prev in existente.get("endpoints") or []:
        if isinstance(ep_prev, dict) and ep_prev.get("metodo") and ep_prev.get("ruta"):
            endpoints_map[(str(ep_prev["metodo"]).upper(), str(ep_prev["ruta"]))] = ep_prev

    for sc_prev in existente.get("schemas_api") or []:
        if isinstance(sc_prev, dict) and sc_prev.get("nombre"):
            sc_p_nom = str(sc_prev["nombre"]).strip()
            if sc_p_nom != "ErrorEnvelope" and not es_nombre_entidad_valido(sc_p_nom):
                continue
            schemas_map[sc_p_nom.lower()] = sc_prev

    tiene_f6_o_7_hist = any(re.search(r"(?:^|_)[67]$", str(k)) for k in modelo["historial_fases"])
    for comp_prev in existente.get("componentes") or []:
        if isinstance(comp_prev, dict) and comp_prev.get("nombre"):
            orig_c = comp_prev.get("origen") if isinstance(comp_prev.get("origen"), dict) else {}
            arch_c = str(orig_c.get("archivo") or "")
            if tiene_f6_o_7_hist and arch_c in (f"{NOMBRE_ARCHIVO_ESTADO}#fase_6", f"{NOMBRE_ARCHIVO_ESTADO}#fase_7"):
                continue
            componentes_map[str(comp_prev["nombre"]).lower()] = comp_prev

    # 3. Extraer datos estructurados de cada fase registrada en historial_fases
    for clave_fase, meta_fase in sorted(modelo["historial_fases"].items()):
        if not isinstance(meta_fase, dict):
            continue
        m_num = re.search(r"(\d+)", str(clave_fase))
        num_f = int(m_num.group(1)) if m_num else 1
        if num_f == 0:
            continue
        cont_f = str(meta_fase.get("contenido") or "")
        datos_f = extraer_datos_estructurados_de_fase(num_f, cont_f, archivo_origen=NOMBRE_ARCHIVO_ESTADO)

        for r_txt, r_det in zip(datos_f["reglas_negocio"], datos_f["reglas_negocio_detalle"]):
            if r_txt not in reglas_txt_list:
                reglas_txt_list.append(r_txt)
                rid = f"R-{len(reglas_det_list) + 1:02d}"
                r_det["id"] = rid
                reglas_det_list.append(r_det)
                _add_fuente("regla_negocio", rid, r_det["origen"])

        for ent in datos_f["entidades"]:
            k_e = ent["nombre"].lower()
            entidades_map[k_e] = ent
            _add_fuente("entidad", ent["nombre"], ent["origen"])

        for rp in datos_f["roles_permisos"]:
            k_r = rp["rol"].lower()
            roles_map[k_r] = rp
            _add_fuente("rol", rp["rol"], rp["origen"])

        for tab in datos_f["tablas"]:
            k_t = tab["nombre"].lower()
            tablas_map[k_t] = tab
            _add_fuente("tabla", tab["nombre"], tab["origen"])
            for col in tab.get("columnas") or []:
                _add_fuente("columna", f"{tab['nombre']}.{col['nombre']}", col.get("origen") or tab["origen"])

        for ep in datos_f["endpoints"]:
            endpoints_map[(ep["metodo"].upper(), ep["ruta"])] = ep
            _add_fuente("endpoint", f"{ep['metodo']} {ep['ruta']}", ep["origen"])

        for sc in datos_f["schemas_api"]:
            schemas_map[sc["nombre"].lower()] = sc
            _add_fuente("schema_api", sc["nombre"], sc["origen"])

        for comp in datos_f["componentes"]:
            componentes_map[comp["nombre"].lower()] = comp
            _add_fuente("componente", comp["nombre"], comp["origen"])

    # 4. Incorporar hechos extraídos de archivos del disco (tienen prioridad por ser artefactos físicos)
    for tab in hechos.get("tablas_bd") or []:
        k_t = tab["nombre"].lower()
        tablas_map[k_t] = tab
        if not es_nombre_carpeta_no_entidad(tab["nombre"]) and es_nombre_entidad_valido(tab["nombre"]):
            if k_t not in entidades_map:
                entidades_map[k_t] = {
                    "nombre": tab["nombre"],
                    "atributos": [c["nombre"] for c in (tab.get("columnas") or [])],
                    "estados": [],
                    "origen": tab.get("origen") or {"archivo": NOMBRE_ARCHIVO_ESTADO, "linea": 1},
                }
            elif not entidades_map[k_t].get("atributos"):
                entidades_map[k_t]["atributos"] = [c["nombre"] for c in (tab.get("columnas") or [])]

    for ep in hechos.get("endpoints_api") or []:
        endpoints_map[(ep["metodo"].upper(), ep["ruta"])] = ep

    for sc in hechos.get("schemas_api") or []:
        schemas_map[sc["nombre"].lower()] = sc

    for r_det in hechos.get("roles_detalle") or []:
        rol_lim_h = limpiar_nombre_rol(r_det["rol"])
        k_r = rol_lim_h.lower()
        if es_identificador_rol_valido(rol_lim_h) and k_r not in roles_map:
            roles_map[k_r] = {
                "rol": rol_lim_h,
                "permisos": list(r_det.get("permisos") or []),
                "origen": r_det["origen"],
            }

    nombres_datos_modelo = set(tablas_map.keys()) | set(entidades_map.keys())
    roles_filtrados = [
        rp for rp in roles_map.values()
        if es_identificador_rol_valido(rp.get("rol", ""), nombres_datos_modelo)
    ]

    for reg_h in hechos.get("reglas_negocio") or []:
        if not isinstance(reg_h, dict):
            continue
        txt_rh = str(reg_h.get("texto") or "").strip()
        if txt_rh and txt_rh not in reglas_txt_list:
            reglas_txt_list.append(txt_rh)
            rid_rh = f"R-{len(reglas_det_list) + 1:02d}"
            orig_rh = reg_h.get("origen") if isinstance(reg_h.get("origen"), dict) else {"archivo": NOMBRE_ARCHIVO_ESTADO, "linea": 1}
            reglas_det_list.append({"id": rid_rh, "texto": txt_rh, "origen": orig_rh})
            _add_fuente("regla_negocio", rid_rh, orig_rh)

    modelo["reglas_negocio"] = reglas_txt_list
    modelo["reglas_negocio_detalle"] = reglas_det_list
    modelo["entidades"] = list(entidades_map.values())
    modelo["roles_permisos"] = roles_filtrados
    modelo["tablas"] = list(tablas_map.values())
    modelo["endpoints"] = list(endpoints_map.values())

    # Purgar stubs heredados de schemas_api (`{id, estado}`) cuyo archivo origen no existe en disco
    # ÚNICAMENTE cuando ya existen tablas SQL físicas equivalentes, sin borrar otros esquemas ni fallos reales.
    archivos_oa_reales = {str(a).lower() for a in (hechos.get("archivos_openapi") or [])}
    tablas_claves_compact = {re.sub(r"[^a-z0-9]", "", k.lower()).rstrip("s") for k in tablas_map.keys()} | {
        re.sub(r"[^a-z0-9]", "", k.lower()) for k in tablas_map.keys()
    }
    schemas_limpios: List[Dict[str, Any]] = []
    for sc in schemas_map.values():
        props_sc = [
            str(p.get("nombre")).lower()
            for p in (sc.get("propiedades") or [])
            if isinstance(p, dict) and p.get("nombre")
        ]
        orig_sc = str((sc.get("origen") or {}).get("archivo") or "").lower()
        sc_compact = re.sub(r"[^a-z0-9]", "", str(sc.get("nombre") or "").lower())
        cands_sc = {sc_compact, sc_compact.rstrip("s")}
        es_stub_huerfano = (
            set(props_sc).issubset({"id", "estado"})
            and orig_sc.endswith(".json")
            and orig_sc not in archivos_oa_reales
            and bool(cands_sc & tablas_claves_compact)
        )
        if es_stub_huerfano:
            continue
        schemas_limpios.append(sc)
    for adr_item in modelo.get("decisiones_adr") or []:
        orig_adr = adr_item.get("origen") if isinstance(adr_item.get("origen"), dict) else {"archivo": NOMBRE_ARCHIVO_MODELO, "linea": 1}
        _add_fuente("adr", str(adr_item["id"]), orig_adr)

    modelo["schemas_api"] = schemas_limpios
    modelo["componentes"] = list(componentes_map.values())
    modelo["registro_fuentes"] = fuentes_list

    es_valido, errs = validar_modelo_proyecto(modelo)
    if not es_valido:
        raise ValueError(f"Modelo del proyecto inválido: {'; '.join(errs)}")

    if persistir:
        _guardar_json_atomico_modelo(ruta_modelo, modelo)
        _guardar_json_atomico_modelo(ruta_estado, modelo)
    return modelo


def cargar_modelo_proyecto(
    carpeta: Path,
    nombre_proyecto: str = "",
    actualizar_desde_disco: bool = True,
) -> Dict[str, Any]:
    """
    Carga el Modelo del Proyecto desde `<carpeta>/modelo_proyecto.json` (o `estado_diseno.json`).
    Si `actualizar_desde_disco` es True o el archivo aún no existe, lo construye/sincroniza
    con los artefactos reales en disco y valida su esquema versionado.
    """
    ruta_modelo = carpeta / NOMBRE_ARCHIVO_MODELO
    ruta_estado = carpeta / NOMBRE_ARCHIVO_ESTADO
    if not actualizar_desde_disco and ruta_modelo.is_file():
        datos = json.loads(ruta_modelo.read_text(encoding="utf-8"))
        ok, errs = validar_modelo_proyecto(datos)
        if ok:
            datos.setdefault("drivers_arquitectura", crear_drivers_vacios())
            datos.setdefault("decisiones_adr", [])
            return datos
    if not actualizar_desde_disco and ruta_estado.is_file():
        datos = json.loads(ruta_estado.read_text(encoding="utf-8"))
        ok, _ = validar_modelo_proyecto(datos)
        if ok:
            datos.setdefault("drivers_arquitectura", crear_drivers_vacios())
            datos.setdefault("decisiones_adr", [])
            return datos
    return construir_y_guardar_modelo_proyecto(carpeta, nombre_proyecto=nombre_proyecto)


def obtener_modelo_para_generador(
    carpeta: Optional[Path],
    nombre_proyecto: str = "",
    stack_hint: str = "auto",
    persistir: bool = True,
) -> Dict[str, Any]:
    """
    Devuelve el Modelo del Proyecto (Capa 2) para cualquier generador:
    1. Si `<carpeta>/modelo_proyecto.json` existe y ya contiene datos estructurados, lo carga sin alterarlo.
    2. Si existen artefactos de diseño en disco sin modelo JSON poblado, construye el modelo (y lo persiste si `persistir=True`).
    3. Caso contrario devuelve un modelo vacío válido (sin inventar datos).
    """
    if not carpeta or not carpeta.exists() or not carpeta.is_dir():
        return crear_modelo_vacio(nombre_proyecto or "Proyecto")

    ruta_modelo = carpeta / NOMBRE_ARCHIVO_MODELO
    if ruta_modelo.is_file():
        try:
            modelo_existente = cargar_modelo_proyecto(
                carpeta,
                nombre_proyecto=nombre_proyecto,
                actualizar_desde_disco=False,
            )
            if any(
                modelo_existente.get(k)
                for k in ("tablas", "endpoints", "entidades", "componentes", "reglas_negocio", "schemas_api")
            ):
                return modelo_existente
        except Exception:
            pass

    if tiene_artefactos_diseno_en_disco(carpeta):
        try:
            return construir_y_guardar_modelo_proyecto(
                carpeta,
                nombre_proyecto=nombre_proyecto,
                stack_hint=stack_hint,
                persistir=persistir,
            )
        except Exception:
            pass

    if (carpeta / NOMBRE_ARCHIVO_ESTADO).is_file():
        try:
            return cargar_modelo_proyecto(
                carpeta,
                nombre_proyecto=nombre_proyecto,
                actualizar_desde_disco=False,
            )
        except Exception:
            pass

    return crear_modelo_vacio(nombre_proyecto or carpeta.name)


def obtener_valor_o_no_definido(valor: Any, etiqueta: str = ETIQUETA_NO_DEFINIDO) -> str:
    """Devuelve el valor limpio si existe en el modelo o la declaración explícita de no definido."""
    if valor is None:
        return etiqueta
    if isinstance(valor, str):
        return valor.strip() if valor.strip() else etiqueta
    if isinstance(valor, (list, tuple, set)):
        items = [str(x).strip() for x in valor if str(x).strip()]
        return ", ".join(items) if items else etiqueta
    return str(valor)


def tiene_artefactos_diseno_en_disco(carpeta: Optional[Path]) -> bool:
    """
    Determina si un directorio contiene artefactos de diseño previos en disco
    (modelo_proyecto.json, estado_diseno.json, archivos .sql, OpenAPI .json/.yaml
    o especificaciones .md distintas de los documentos de salida).
    """
    if not carpeta or not carpeta.exists() or not carpeta.is_dir():
        return False
    try:
        # Si es el Escritorio raíz del usuario, no tratarlo como carpeta de fixture aislada
        if carpeta.resolve() == (Path.home() / "Desktop").resolve():
            return False
    except Exception:
        pass

    if (carpeta / NOMBRE_ARCHIVO_MODELO).is_file() or (carpeta / NOMBRE_ARCHIVO_ESTADO).is_file():
        return True
    if any(carpeta.glob("*.sql")):
        return True
    for f_api in list(carpeta.glob("*.yaml")) + list(carpeta.glob("*.yml")) + list(carpeta.glob("openapi*.json")) + list(carpeta.glob("swagger*.json")):
        if f_api.is_file():
            return True
    prefijos_salida = ("blueprint_", "plan_refactorizacion_", "modelo_datos_", "contrato_api_", "informe_verificacion_")
    for f_md in carpeta.glob("*.md"):
        nom_low = f_md.name.lower()
        if nom_low == "readme.md":
            continue
        if not nom_low.startswith(prefijos_salida):
            return True
    return False


def verificar_requisitos_generador(
    tipo_generador: str,
    modelo: Optional[Dict[str, Any]] = None,
    argumentos: Optional[Dict[str, Any]] = None,
    carpeta: Optional[Path] = None,
    hechos: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, List[str], str]:
    """
    Contrato de 'Información Faltante' (Cambio C / Regla 3):
    Comprueba las entradas mínimas que necesita cada generador antes de producir un documento.
    Si faltan datos obligatorios (como el modelo de datos en un proyecto en diseño),
    devuelve (False, lista_faltantes, mensaje_error_explicito) para detener el generador
    sin caer en plantillas de dominio.
    """
    args = argumentos or {}
    mod = modelo or {}
    h = hechos or {}

    tablas = list(mod.get("tablas") or h.get("tablas_bd") or [])
    entidades = list(mod.get("entidades") or [])
    endpoints = list(mod.get("endpoints") or h.get("endpoints_api") or [])
    componentes_mod = list(mod.get("componentes") or [])
    tiene_modelo_datos = bool(tablas or entidades)
    es_fixture_diseno = tiene_artefactos_diseno_en_disco(carpeta)
    tiene_codigo_repo = bool(
        h.get("archivos_codigo")
        or (h.get("tiene_manifiesto") and h.get("manifiestos_leidos"))
        or (mod.get("stack", {}).get("tiene_manifiesto") and mod.get("stack", {}).get("manifiestos_leidos"))
    )

    faltantes: List[str] = []

    if tipo_generador == "modelo_er":
        nombre_sis = str(args.get("nombre_sistema") or mod.get("nombre_proyecto") or "").strip()
        ent_arg = str(args.get("entidades") or "").strip()
        if not nombre_sis:
            faltantes.append("nombre_sistema")
        if not ent_arg and not tiene_modelo_datos:
            faltantes.append("modelo_datos (tablas o entidades)")
        if faltantes:
            return (
                False,
                faltantes,
                f"[ERROR] [INFORMACIÓN FALTANTE] No definido: faltan {', '.join(faltantes)} en los argumentos y en el modelo del proyecto. No se generó el Modelo ER.",
            )
        return True, [], ""

    if tipo_generador == "contrato_api":
        nombre_api = str(args.get("nombre_api") or mod.get("nombre_proyecto") or "").strip()
        rec_arg = str(args.get("recursos") or "").strip()
        if not nombre_api:
            faltantes.append("nombre_api")
        if es_fixture_diseno and not rec_arg and not tiene_modelo_datos:
            faltantes.append("modelo_datos (tablas o entidades)")
        elif not rec_arg and not endpoints and not tiene_modelo_datos:
            faltantes.append("recursos o endpoints o modelo_datos")
        if faltantes:
            return (
                False,
                faltantes,
                f"[ERROR] [INFORMACIÓN FALTANTE] No definido: faltan {', '.join(faltantes)} en los argumentos y en el modelo del proyecto. No se generó el Contrato de API.",
            )
        return True, [], ""

    if tipo_generador == "blueprint":
        nombre_proy = str(args.get("nombre_proyecto") or mod.get("nombre_proyecto") or "").strip()
        comp_arg = str(args.get("componentes") or "").strip()
        if not nombre_proy:
            faltantes.append("nombre_proyecto")
        # Si hay artefactos de diseño en disco (ej. fixture o proyecto por fases) pero NO hay modelo de datos, detenerse
        if es_fixture_diseno and not tiene_modelo_datos and not tiene_codigo_repo:
            faltantes.append("modelo_datos (tablas o entidades en los artefactos del proyecto)")
        elif not tiene_modelo_datos and not comp_arg and not componentes_mod and not tiene_codigo_repo:
            faltantes.append("modelo_datos (tablas/entidades) o componentes")

        if faltantes:
            return (
                False,
                faltantes,
                f"[ERROR] [INFORMACIÓN FALTANTE] No definido: faltan {', '.join(faltantes)}. El generador se detuvo sin emitir documento.",
            )
        return True, [], ""

    if tipo_generador == "hoja_ruta":
        if args.get("directorio_inexistente"):
            return (
                False,
                ["directorio_proyecto"],
                f"[ERROR] [INFORMACIÓN FALTANTE] No definido: no existe el directorio del proyecto.",
            )
        if args.get("vacio"):
            return (
                False,
                ["archivos_codigo_fuente"],
                f"[ERROR] [INFORMACIÓN FALTANTE] No definido: el directorio no contiene archivos de código fuente reconocibles ni artefactos auditables.",
            )
        return True, [], ""

    if tipo_generador == "red_team":
        comp_arg = str(args.get("componentes") or "").strip()
        desc_arg = str(args.get("descripcion_contexto") or "").strip()
        if es_fixture_diseno and not tiene_modelo_datos and not comp_arg:
            faltantes.append("modelo_datos (tablas o entidades)")
        elif not tiene_modelo_datos and not endpoints and not comp_arg and not desc_arg and not tiene_codigo_repo:
            faltantes.append("modelo_datos, endpoints o componentes")
        if faltantes:
            return (
                False,
                faltantes,
                f"[ERROR] [INFORMACIÓN FALTANTE] No definido: faltan {', '.join(faltantes)} para ejecutar la auditoría Red Team.",
            )
        return True, [], ""

    if tipo_generador == "qa_equipo":
        nombre_proy = str(args.get("nombre_proyecto") or mod.get("nombre_proyecto") or "").strip()
        comp_arg = str(args.get("componentes") or "").strip()
        if not nombre_proy:
            faltantes.append("nombre_proyecto")
        if es_fixture_diseno and not tiene_modelo_datos and not comp_arg:
            faltantes.append("modelo_datos (tablas o entidades)")
        elif not comp_arg and not componentes_mod and not tiene_modelo_datos and not endpoints and not tiene_codigo_repo:
            faltantes.append("componentes o modelo_datos")
        if faltantes:
            return (
                False,
                faltantes,
                f"[ERROR] [INFORMACIÓN FALTANTE] No definido: faltan {', '.join(faltantes)} para planificar la matriz QA y de equipo.",
            )
        return True, [], ""

    return True, [], ""

