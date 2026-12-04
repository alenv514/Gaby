# =============================================================================
# herramientas/arquitectura.py — Suite de Arquitecta de Software Senior y Dev
# =============================================================================
# Capacidades:
#   1. auditar_arquitectura_proyecto: Análisis estático y AST de repositorios. [Nivel 0]
#   2. registrar_decision_arquitectura: Guarda ADRs de forma atómica. [Nivel 1]
#   3. consultar_decisiones_arquitectura: Consulta historial de ADRs. [Nivel 0]
#   4. generar_blueprint_arquitectura: Diseño + Mermaid + Trade-offs. [Nivel 1]
#   5. estado_git_proyectos: Vigilante de estado de repositorios Git. [Nivel 0]
# =============================================================================
import ast
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Set, Tuple
from herramientas.persistencia import guardar_json_atomico, cargar_json_seguro

from ._arq_analisis_estatico import (
    _CARPETAS_TERCEROS,
    _DIRECTORIOS_IGNORADOS,
    _EXTENSIONES_CODIGO,
    _PREFIJOS_ARCHIVOS_TERCEROS,
    _RAIZ_GABY,
    _RE_CATCH_DEFAULT,
    _RE_CATCH_VACIO,
    _RE_CONNSTR_PASS,
    _RE_PLACEHOLDER,
    _RE_REPO_INYECTADO,
    _RE_ROLE_EN_PERFIL,
    _RE_SECRETO_JSON,
    _SUFIJOS_GENERADOS,
    _analizar_ast_python,
    _analizar_codigo_angular_ionic,
    _analizar_codigo_csharp,
    _analizar_codigo_flutter_dart,
    _analizar_codigo_java,
    _analizar_codigo_kotlin,
    _analizar_codigo_php,
    _analizar_codigo_ts_js,
    _analizar_metricas_completas_proyecto,
    _auditar_seguridad_e_higiene_repo,
    _calcular_puntaje_auditoria,
    _detectar_ciclos_imports,
    _detectar_stack_proyecto,
    _es_carpeta_desktop_raiz,
    _extraer_dependencias_manifiestos,
    _extraer_imports_poliglota,
    _formatear_reporte_auditoria,
    _inferir_ecosistema_universal,
    _inspeccionar_repo_git,
    _recolectar_archivos_proyecto,
    _resolver_directorio_proyecto,
    auditar_arquitectura_proyecto,
    estado_git_proyectos,
)
from ._arq_diagramas_y_qa import (
    _PLANTILLAS_PATRONES,
    _acortar_texto_mermaid,
    _auditar_contradicciones_entregables_proyecto,
    _construir_estructura_directorios_neutra,
    _construir_matriz_regresion_qa,
    _construir_mermaid_actividades,
    _construir_mermaid_arquitectura,
    _construir_mermaid_er,
    _construir_mermaid_interconexion,
    _construir_mermaid_secuencia,
    _construir_seccion_qa_y_asignacion_equipo,
    _construir_seccion_red_team_contextual,
    _descubrir_componentes_desde_repo,
    _dividir_componentes_respetando_parentesis,
    _etiqueta_db_por_stack,
    _inferir_vectores_dominio_red_team,
    _limpiar_nombre_entidad,
    _normalizar_ascii,
    _normalizar_clave_entidad,
    _normalizar_fks_tabla,
    _perfilar_componente_desde_modelo,
    _perfilar_desarrolladores_github_y_asignar,
    _recopilar_hechos_estructurales_modelo,
    _registrar_exito_generacion,
    _resolver_carpeta_blueprint,
    _roles_validos_desde_modelo,
    _sanear_diagrama_mermaid,
    _sintetizar_entidades_dinamicas,
    _validar_coherencia_documento_arquitectura,
    _verificar_y_bloquear_entrega,
    planificar_qa_y_equipo_arquitectura,
)
from ._arq_hoja_ruta_y_scaffolding import (
    _generar_archivos_base,
    _generar_archivos_clean_architecture,
    _generar_archivos_event_driven,
    _generar_archivos_monolito_modular,
    _generar_archivos_mvc,
    consultar_plantillas_arquitectura,
    generar_hoja_ruta_refactor,
    materializar_proyecto_scaffolding,
)
from ._arq_gobernanza_y_fases import (
    _LECCIONES_SEMILLA,
    _RUTA_ADRS,
    _RUTA_LECCIONES,
    _cargar_estado_diseno,
    _cargar_lecciones_arquitectura,
    _guardar_estado_diseno,
    _ruta_estado_diseno,
    consultar_decisiones_arquitectura,
    ejecutar_red_team_arquitectura,
    gestionar_fase_proyecto_arquitectura,
    razonar_arquitectura_profunda,
    registrar_decision_arquitectura,
    registrar_leccion_arquitectura,
    validar_lista_rechazo_texto,
)

def _seleccionar_patron_arquitectura_inteligente(
    patron: str,
    carpeta: Optional[Path],
    nombre_proyecto: str,
    descripcion: str,
    componentes: str,
    stack: str,
    modelo: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """Selecciona el patrón arquitectónico mediante Matriz Multi-Criterio citando drivers, ADRs y hechos reales del modelo JSON."""
    from core.juicio_arquitectonico import evaluar_matriz_decision_arquitectura

    evaluacion = evaluar_matriz_decision_arquitectura(
        patron=patron,
        carpeta=carpeta,
        nombre_proyecto=nombre_proyecto,
        descripcion=descripcion,
        componentes=componentes,
        stack=stack,
        modelo=modelo,
    )
    return str(evaluacion["patron_elegido"]), str(evaluacion["bloque_decision_md"])


def generar_blueprint_arquitectura(
    nombre_proyecto: str = "",
    patron: str = "auto",
    descripcion: str = "",
    componentes: str = "",
    ruta_destino: str = "",
    stack: str = "auto",
    diagrama_mermaid: str = "",
    estructura_directorios: str = "",
    subir_a_github: bool = False,
    equipo_github: str = "",
    desarrolladores: str = "",
    ruta_proyecto: str = "",
    **kwargs: Any,
) -> str:
    """Nivel de riesgo: Nivel 1 (Reversible; Nivel 2 si publica en GitHub). Genera un Blueprint Markdown
    leyendo el modelo del proyecto (`modelo_proyecto.json`) como fuente única de verdad."""
    equipo_github = equipo_github or desarrolladores or str(kwargs.get("usuarios", ""))
    ruta_destino = ruta_destino or ruta_proyecto or str(kwargs.get("ruta_blueprint_md", ""))
    if (not nombre_proyecto or not nombre_proyecto.strip()) and ruta_destino:
        nombre_proyecto = Path(ruta_destino.strip()).stem.replace("Blueprint_", "")
    if not nombre_proyecto or not nombre_proyecto.strip():
        return "[ERROR] [INFORMACIÓN FALTANTE] No definido: debes proporcionar un nombre para el proyecto."
    nombre_limpio = re.sub(r'[<>:"/\\|?*]', "", nombre_proyecto.strip())
    carpeta, es_repo_local = _resolver_carpeta_blueprint(nombre_proyecto, ruta_destino)
    if not descripcion and carpeta and (carpeta / "README.md").exists():
        try:
            descripcion = (carpeta / "README.md").read_text(encoding="utf-8", errors="ignore")[:600]
        except Exception:
            pass

    from core.hechos_proyecto import extraer_hechos_proyecto
    from core.modelo_proyecto import (
        NOMBRE_ARCHIVO_ESTADO,
        NOMBRE_ARCHIVO_MODELO,
        _guardar_json_atomico_modelo,
        construir_y_guardar_modelo_proyecto,
        crear_modelo_vacio,
        obtener_modelo_para_generador,
        validar_modelo_proyecto,
        verificar_requisitos_generador,
    )
    from core.verificador_documentos import (
        _encontrar_dependencia_ausente,
        componente_tiene_trazabilidad_modelo,
        registrar_generacion_jsonl,
    )

    es_desktop_raiz = False
    try:
        es_desktop_raiz = bool(carpeta and carpeta.resolve() == (Path.home() / "Desktop").resolve())
    except Exception:
        pass

    modelo = (
        obtener_modelo_para_generador(carpeta, nombre_proyecto=nombre_proyecto.strip(), stack_hint=stack)
        if carpeta and not es_desktop_raiz
        else crear_modelo_vacio(nombre_proyecto.strip(), descripcion)
    )
    hechos = extraer_hechos_proyecto(carpeta, nombre_proyecto, descripcion, stack) if carpeta and not es_desktop_raiz else {}

    if hechos.get("tiene_manifiesto") and not (modelo.get("stack") or {}).get("tiene_manifiesto"):
        modelo["stack"] = {
            "verificado": str(hechos.get("stack_verificado") or ""),
            "dependencias_presentes": sorted(list(hechos.get("dependencias_presentes") or [])),
            "dependencias_ausentes": list(hechos.get("dependencias_ausentes") or []),
            "cliente_datos_label": str(hechos.get("cliente_datos_label") or ""),
            "scripts": dict(hechos.get("scripts") or {}),
            "tiene_manifiesto": True,
            "manifiestos_leidos": list(hechos.get("manifiestos_leidos") or []),
        }
    if hechos.get("tablas_bd") and not modelo.get("tablas"):
        modelo["tablas"] = list(hechos.get("tablas_bd") or [])

    ok_req, _, msg_err = verificar_requisitos_generador(
        "blueprint",
        modelo=modelo,
        argumentos={"nombre_proyecto": nombre_proyecto, "componentes": componentes, "descripcion": descripcion},
        carpeta=carpeta,
        hechos=hechos,
    )
    if not ok_req:
        return msg_err

    componentes_arg_lista = _dividir_componentes_respetando_parentesis(componentes)
    if componentes_arg_lista:
        ok_rechazo_comp, fallos_comp = validar_lista_rechazo_texto(componentes)
        if not ok_rechazo_comp:
            registrar_generacion_jsonl(
                carpeta if not es_desktop_raiz else None,
                generador="blueprint",
                nombre_proyecto=nombre_proyecto.strip(),
                estado="bloqueado",
                archivos_generados=[],
                modelo=modelo,
                errores=fallos_comp,
            )
            return (
                "[ERROR] [VERIFICACIÓN DE DOCUMENTO BLOQUEADA] Parámetro 'componentes' rechazado por Lista de Control:\n- "
                + "\n- ".join(fallos_comp)
            )
        deps_aus_bp = list((modelo.get("stack") or {}).get("dependencias_ausentes") or hechos.get("dependencias_ausentes") or [])
        if ((modelo.get("stack") or {}).get("tiene_manifiesto") or hechos.get("tiene_manifiesto")) and deps_aus_bp:
            errores_dep_comp: List[str] = []
            for c_item in componentes_arg_lista:
                dep_bad = _encontrar_dependencia_ausente(c_item, deps_aus_bp)
                if dep_bad:
                    errores_dep_comp.append(
                        f"Componente '{c_item}' referencia tecnología ausente en el manifiesto del proyecto: '{dep_bad}'."
                    )
            if errores_dep_comp:
                registrar_generacion_jsonl(
                    carpeta if not es_desktop_raiz else None,
                    generador="blueprint",
                    nombre_proyecto=nombre_proyecto.strip(),
                    estado="bloqueado",
                    archivos_generados=[],
                    modelo=modelo,
                    errores=errores_dep_comp,
                )
                return (
                    "[ERROR] [VERIFICACIÓN DE DOCUMENTO BLOQUEADA] El documento contiene tecnologías no respaldadas por el manifiesto:\n- "
                    + "\n- ".join(errores_dep_comp)
                )

    from core.juicio_arquitectonico import (
        evaluar_matriz_decision_arquitectura,
        formatear_secciones_juicio_blueprint,
    )

    evaluacion_patron = evaluar_matriz_decision_arquitectura(
        patron=patron,
        carpeta=carpeta,
        nombre_proyecto=nombre_proyecto,
        descripcion=descripcion,
        componentes=componentes,
        stack=stack,
        modelo=modelo,
    )
    patron_key = str(evaluacion_patron["patron_elegido"])
    bloque_decision_patron = str(evaluacion_patron["bloque_decision_md"])
    info = _PLANTILLAS_PATRONES[patron_key]

    stack_mod = modelo.get("stack") if isinstance(modelo.get("stack"), dict) else {}
    st_arg = (stack or "auto").strip()
    if st_arg.lower() not in ("auto", ""):
        nombre_stack = st_arg
    elif (stack_mod.get("tiene_manifiesto") or hechos.get("tiene_manifiesto")) and (
        stack_mod.get("verificado") or hechos.get("stack_verificado")
    ):
        nombre_stack = str(stack_mod.get("verificado") or hechos.get("stack_verificado"))
    elif stack_mod.get("verificado"):
        nombre_stack = str(stack_mod["verificado"])
    else:
        nombre_stack = "No definido en los artefactos del proyecto"

    cliente_datos = str(stack_mod.get("cliente_datos_label") or hechos.get("cliente_datos_label") or "")

    componentes_modelo_previos = [
        str(c.get("nombre"))
        for c in (modelo.get("componentes") or [])
        if isinstance(c, dict) and c.get("nombre")
    ]
    componentes_repo_reales = (
        _descubrir_componentes_desde_repo(carpeta, nombre_proyecto)
        if carpeta and not es_desktop_raiz
        else []
    )
    lista_comp = (
        componentes_arg_lista
        or componentes_modelo_previos
        or componentes_repo_reales
        or [str(t.get("nombre")) for t in (modelo.get("tablas") or [])[:8] if isinstance(t, dict) and t.get("nombre")]
        or [str(e.get("nombre")) for e in (modelo.get("entidades") or [])[:8] if isinstance(e, dict) and e.get("nombre")]
    )
    if not lista_comp:
        return "[ERROR] [INFORMACIÓN FALTANTE] No definido: no se encontraron tablas, entidades ni componentes en el modelo del proyecto. No se generó el Blueprint."

    lista_comp_negocio = (
        [str(t.get("nombre")) for t in (modelo.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
        or [str(e.get("nombre")) for e in (modelo.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
        or lista_comp
    )
    # Prohibido aceptar diagrama_mermaid libre del LLM: siempre construir desde el modelo en Python
    mermaid_code = _sanear_diagrama_mermaid(
        _construir_mermaid_arquitectura(
            nombre_proyecto.strip(),
            patron_key,
            lista_comp,
            nombre_stack=nombre_stack,
            cliente_datos=cliente_datos,
        )
    )
    interconexion_code, tabla_contratos = _construir_mermaid_interconexion(
        nombre_proyecto.strip(),
        patron_key,
        lista_comp,
        nombre_stack=nombre_stack,
        descripcion=descripcion,
        modelo=modelo,
    )
    secuencia_code = _sanear_diagrama_mermaid(
        _construir_mermaid_secuencia(
            nombre_proyecto.strip(),
            patron_key,
            lista_comp_negocio,
            nombre_stack=nombre_stack,
            descripcion=descripcion,
            modelo=modelo,
        )
    )
    er_code = _sanear_diagrama_mermaid(
        _construir_mermaid_er(
            nombre_proyecto.strip(),
            patron_key,
            lista_comp,
            nombre_stack=nombre_stack,
            descripcion=descripcion,
            hechos=hechos,
            modelo=modelo,
        )
    )
    actividades_code = _sanear_diagrama_mermaid(
        _construir_mermaid_actividades(
            nombre_proyecto.strip(),
            patron_key,
            lista_comp_negocio,
            descripcion=descripcion,
            modelo=modelo,
        )
    )

    estructura_code = (
        estructura_directorios.strip()
        if estructura_directorios and estructura_directorios.strip()
        else _construir_estructura_directorios_neutra(nombre_proyecto.strip(), patron_key, lista_comp)
    )

    desc_final = (descripcion or "").strip() or str(modelo.get("descripcion") or "").strip()
    vision_txt = desc_final or f"No definido en los artefactos de `{nombre_proyecto.strip()}`."

    fuentes_bp = sorted({
        str(f.get("archivo"))
        for f in (modelo.get("registro_fuentes") or [])
        if isinstance(f, dict) and f.get("archivo")
    })
    fuentes_txt = ", ".join(f"`{x}`" for x in fuentes_bp) if fuentes_bp else "Parámetros de entrada (sin archivos previos)"

    reglas_mod = list(modelo.get("reglas_negocio") or [])
    roles_mod = [f"`{r}`" for r in _roles_validos_desde_modelo(modelo)]
    bloque_modelo_decl = ""
    if reglas_mod or roles_mod:
        reglas_lines = "\n".join(f"- {r}" for r in reglas_mod) if reglas_mod else "- No definido en los artefactos del proyecto"
        roles_line = ", ".join(roles_mod) if roles_mod else "No definido en los artefactos del proyecto"
        bloque_modelo_decl = (
            f"\n### Reglas y Roles Declarados en el Modelo\n"
            f"- **Roles:** {roles_line}\n"
            f"- **Reglas de negocio ({len(reglas_mod)}):**\n{reglas_lines}\n"
        )

    hechos_validacion = hechos if (hechos and hechos.get("tiene_manifiesto")) else {
        "tiene_manifiesto": bool(stack_mod.get("tiene_manifiesto")),
        "dependencias_ausentes": list(stack_mod.get("dependencias_ausentes") or []),
        "cliente_datos_label": cliente_datos,
        "tiene_manifiesto_node": False,
        "scripts": dict(stack_mod.get("scripts") or {}),
    }

    bloque_drivers_adr_sec1, seccion_8_juicio, seccion_9_juicio = formatear_secciones_juicio_blueprint(
        modelo=modelo,
        evaluacion_patron=evaluacion_patron,
        info_patron=info,
        lista_componentes=lista_comp,
    )

    doc = (
        f"# Blueprint de Arquitectura: {nombre_proyecto.strip()}\n\n"
        f"- **Fecha de diseño:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        f"- **Patrón Seleccionado:** **{info['nombre']}**\n"
        f"- **Stack Tecnológico Principal:** {nombre_stack}\n"
        f"- **Fuentes del Modelo (`modelo_proyecto.json`):** {fuentes_txt}\n\n---\n\n"
        f"## 1. Visión y Contexto del Sistema\n"
        f"{vision_txt}\n"
        f"{bloque_modelo_decl}"
        f"{bloque_drivers_adr_sec1}\n"
        f"### Descripción del Patrón ({info['nombre']})\n{info['descripcion']}\n\n"
        f"{bloque_decision_patron}\n\n---\n\n"
        f"## 2. Diagrama de Arquitectura de Componentes (Mermaid)\n\n```mermaid\n{mermaid_code}\n```\n\n---\n\n"
        f"## 3. Topología de Interconexión y Matriz de Comunicación entre Servicios\n\n"
        f"```mermaid\n{interconexion_code}\n```\n\n"
        f"### Matriz de Contratos y Protocolos de Integración\n\n{tabla_contratos}\n\n---\n\n"
        f"## 4. Ciclo de Vida y Diagrama de Secuencia (Mermaid)\n\n```mermaid\n{secuencia_code}\n```\n\n---\n\n"
        f"## 5. Modelo de Datos y Diagrama Entidad-Relación (Mermaid)\n\n```mermaid\n{er_code}\n```\n\n---\n\n"
        f"## 6. Flujo Operativo y Toma de Decisiones (Mermaid)\n\n```mermaid\n{actividades_code}\n```\n\n---\n\n"
        f"## 7. Estructura de Directorios\n\n```text\n{estructura_code}\n```\n\n---\n\n"
        f"{seccion_8_juicio}"
        f"{seccion_9_juicio}"
        f"{_construir_seccion_red_team_contextual(nombre_proyecto.strip(), nombre_stack, info['nombre'], lista_comp, descripcion, carpeta, modelo=modelo)}"
        f"{_construir_seccion_qa_y_asignacion_equipo(nombre_proyecto.strip(), lista_comp, nombre_stack, descripcion, equipo_github, modelo=modelo)}"
    )
    doc, _ = _validar_coherencia_documento_arquitectura(doc, nombre_stack, hechos=hechos_validacion)
    tiene_dominio_previo = bool(
        modelo.get("tablas")
        or modelo.get("entidades")
        or modelo.get("endpoints")
        or modelo.get("reglas_negocio")
    )
    if componentes_modelo_previos:
        # Domain Map ya establecido en modelo_proyecto.json: prohibido auto-aprobar invenciones nuevas en extra_permitidos
        comp_extra_bp = componentes_modelo_previos + componentes_repo_reales
    elif tiene_dominio_previo and componentes_arg_lista:
        # Proyecto con artefactos de dominio previos: solo autorizar componentes trazables al modelo/repo/capas transversales
        modelo_ctx_traza = {**modelo, "descripcion": desc_final or modelo.get("descripcion", "")}
        trazables_bp = [
            c_it for c_it in componentes_arg_lista
            if componente_tiene_trazabilidad_modelo(
                c_it,
                modelo_ctx_traza,
                ruta_dir=carpeta if not es_desktop_raiz else None,
            )
        ]
        comp_extra_bp = trazables_bp + componentes_repo_reales
    else:
        comp_extra_bp = componentes_arg_lista + componentes_repo_reales

    extra_bp_dict: Dict[str, Any] = {}
    if comp_extra_bp:
        extra_bp_dict["componentes"] = comp_extra_bp
    if cliente_datos:
        extra_bp_dict["cliente_datos_label"] = cliente_datos
    if hechos_validacion.get("tiene_manifiesto") and hechos_validacion.get("dependencias_ausentes"):
        extra_bp_dict["dependencias_ausentes"] = list(hechos_validacion["dependencias_ausentes"])

    err_verif_bp = _verificar_y_bloquear_entrega(
        doc,
        modelo,
        extra_permitidos=extra_bp_dict or None,
        generador="blueprint",
        nombre_proyecto=nombre_proyecto.strip(),
        carpeta_log=carpeta if not es_desktop_raiz else None,
    )
    if err_verif_bp:
        return err_verif_bp

    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_final = carpeta / f"Blueprint_{nombre_limpio.replace(' ', '_')}.md"
    ruta_final.write_text(doc, encoding="utf-8")

    if not es_desktop_raiz:
        nuevos_comps_dm = (
            [
                {"nombre": c_dm, "origen": {"archivo": ruta_final.name, "linea": 1}}
                for c_dm in lista_comp
                if c_dm and c_dm.strip()
            ]
            if not componentes_modelo_previos and lista_comp
            else []
        )
        try:
            ruta_mod_bp = carpeta / NOMBRE_ARCHIVO_MODELO
            if ruta_mod_bp.is_file():
                if nuevos_comps_dm:
                    datos_mod_act = json.loads(ruta_mod_bp.read_text(encoding="utf-8"))
                    datos_mod_act["componentes"] = nuevos_comps_dm
                    datos_mod_act["actualizado_en"] = datetime.now().isoformat()
                    ok_m_act, _ = validar_modelo_proyecto(datos_mod_act)
                    if ok_m_act:
                        _guardar_json_atomico_modelo(ruta_mod_bp, datos_mod_act)
                        if (carpeta / NOMBRE_ARCHIVO_ESTADO).is_file():
                            _guardar_json_atomico_modelo(carpeta / NOMBRE_ARCHIVO_ESTADO, datos_mod_act)
                        modelo["componentes"] = nuevos_comps_dm
            else:
                modelo_guardado = construir_y_guardar_modelo_proyecto(
                    carpeta,
                    nombre_proyecto=nombre_proyecto.strip(),
                    descripcion=desc_final,
                    stack_hint=stack,
                    estado_base={"componentes": nuevos_comps_dm} if nuevos_comps_dm else None,
                )
                modelo["componentes"] = modelo_guardado.get("componentes") or nuevos_comps_dm
        except Exception:
            pass

    _registrar_exito_generacion(
        carpeta if not es_desktop_raiz else None,
        generador="blueprint",
        nombre_proyecto=nombre_proyecto.strip(),
        modelo=modelo,
        documento=doc,
        archivos_generados=[ruta_final.name],
        stack_declarado=nombre_stack,
    )

    linea_publicacion = ""
    if subir_a_github and es_repo_local:
        from herramientas.github_service import publicar_archivo_en_repo_github
        linea_publicacion = f"\n- Publicación en GitHub: {publicar_archivo_en_repo_github(ruta_final)}"
    return (
        f"[OK] Blueprint de arquitectura generado en: {ruta_final}\n"
        f"- Patrón aplicado: {info['nombre']}\n"
        f"- Stack: {nombre_stack}\n"
        f"- Componentes modelados ({len(lista_comp)}): {', '.join(lista_comp)}"
        f"{linea_publicacion}"
    )

TOOLS_MAP: Dict[str, Any] = {
    "auditar_arquitectura_proyecto": auditar_arquitectura_proyecto,
    "registrar_decision_arquitectura": registrar_decision_arquitectura,
    "consultar_decisiones_arquitectura": consultar_decisiones_arquitectura,
    "generar_blueprint_arquitectura": generar_blueprint_arquitectura,
    "generar_hoja_ruta_refactor": generar_hoja_ruta_refactor,
    "estado_git_proyectos": estado_git_proyectos,
    "consultar_plantillas_arquitectura": consultar_plantillas_arquitectura,
    "materializar_proyecto_scaffolding": materializar_proyecto_scaffolding,
    "razonar_arquitectura_profunda": razonar_arquitectura_profunda,
    "registrar_leccion_arquitectura": registrar_leccion_arquitectura,
    "ejecutar_red_team_arquitectura": ejecutar_red_team_arquitectura,
    "planificar_qa_y_equipo_arquitectura": planificar_qa_y_equipo_arquitectura,
    "gestionar_fase_proyecto_arquitectura": gestionar_fase_proyecto_arquitectura,
}
DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "auditar_arquitectura_proyecto",
            "description": "Nivel 0 (Solo lectura). Audita la arquitectura de un proyecto de software (stack, God Objects, complejidad AST, dependencias circulares y puntaje de salud 0-100).",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_proyecto": {"type": "string", "description": "Ruta o nombre del proyecto (usa '.' o 'gaby' para el proyecto actual)."},
                    "umbral_lineas": {"type": "integer", "description": "Umbral de líneas de alerta (por defecto 300)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "registrar_decision_arquitectura",
            "description": "Nivel 1 (Reversible). Registra una Decisión de Arquitectura (ADR) con contexto, alternativas, patrón recomendado y sincronización opcional con modelo_proyecto.json.",
            "parameters": {
                "type": "object",
                "properties": {
                    "proyecto": {"type": "string", "description": "Nombre del proyecto."},
                    "titulo": {"type": "string", "description": "Título breve de la decisión."},
                    "decision": {"type": "string", "description": "Explicación de la decisión tomada."},
                    "contexto": {"type": "string", "description": "Problema o contexto que motivó la decisión."},
                    "alternativas": {"type": "string", "description": "Alternativas evaluadas o descartadas."},
                    "consecuencias": {"type": "string", "description": "Impacto positivo y trade-offs."},
                    "patron_recomendado": {"type": "string", "description": "Patrón arquitectónico asociado al ADR (ej. mvc, monolito_modular, clean_architecture, event_driven)."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta opcional del proyecto para sincronizar el ADR en su modelo_proyecto.json."},
                },
                "required": ["proyecto", "titulo", "decision"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_decisiones_arquitectura",
            "description": "Nivel 0 (Solo lectura). Consulta las Decisiones de Arquitectura (ADRs) guardadas de un proyecto o lista todos los proyectos.",
            "parameters": {
                "type": "object",
                "properties": {
                    "proyecto": {"type": "string", "description": "Nombre del proyecto (vacío para listar todos)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generar_blueprint_arquitectura",
            "description": "Nivel 1 (Reversible). Crea un documento Markdown de Diseño de Arquitectura (Blueprint) adaptado al stack real del proyecto (TypeScript/Node.js o Python) con diagrama Mermaid multicapa y matriz de trade-offs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_proyecto": {"type": "string", "description": "Nombre del proyecto a diseñar."},
                    "patron": {
                        "type": "string",
                        "description": "Patrón arquitectónico a aplicar. Usa 'auto' (por defecto) cuando Alen no obligue un patrón específico para que Gaby evalúe el repositorio, stack y dominio y elija el mejor de los 6 patrones automáticamente.",
                        "enum": [
                            "auto",
                            "monolito_modular",
                            "monorepo_microservicios_bff",
                            "clean_architecture",
                            "mvc",
                            "event_driven",
                            "microservicios",
                        ],
                    },
                    "descripcion": {"type": "string", "description": "Propósito y requerimientos del sistema (solo con tecnologías reales verificadas)."},
                    "componentes": {"type": "string", "description": "Componentes principales separados por comas."},
                    "ruta_destino": {"type": "string", "description": "Carpeta destino del Blueprint. Si se omite y existe el repositorio local del proyecto, se guarda en su raíz; si no, en el escritorio del usuario."},
                    "stack": {
                        "type": "string",
                        "description": "Stack tecnológico del proyecto (por defecto 'auto', deducido desde los manifiestos del proyecto).",
                    },
                    "subir_a_github": {"type": "boolean", "description": "Si el destino es un repositorio Git con remoto de GitHub, publica el .md generado (commit + push) previa confirmación de seguridad Nivel 2 (por defecto false)."},
                    "equipo_github": {"type": "string", "description": "Lista opcional de usuarios de GitHub del equipo separados por coma para analizar sus repositorios y repartir tareas."},
                },
                "required": ["nombre_proyecto"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generar_hoja_ruta_refactor",
            "description": "Nivel 1 (Reversible; Nivel 2 si publica en GitHub). Audita el proyecto con métricas reales y genera un documento Markdown formal con la Hoja de Ruta de Refactorización Profesional estructurada en 6 fases por severidad estricta (Seguridad, Integridad de Negocio, Higiene Git, Tests, Desacoplamiento de Capas y Modularización UI), Criterios de Aceptación (DoD), riesgos, rollback y publicación automática opcional en GitHub.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_proyecto": {"type": "string", "description": "Ruta del proyecto a auditar y planificar (por defecto '.')."},
                    "nombre_archivo": {"type": "string", "description": "Nombre del archivo Markdown a generar (por defecto 'PLAN_REFACTORIZACION_PROFESIONAL.md')."},
                    "subir_a_github": {"type": "boolean", "description": "Si el proyecto es un repositorio Git con remoto de GitHub, publica el .md generado previa confirmación de seguridad Nivel 2 (por defecto false)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "estado_git_proyectos",
            "description": "Nivel 0 (Solo lectura). Revisa el estado de Git de un proyecto o carpeta de proyectos (rama, cambios sin guardar y commits pendientes de push).",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta_proyecto": {"type": "string", "description": "Ruta o nombre del proyecto (por defecto '.')."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "consultar_plantillas_arquitectura",
            "description": "Nivel 0 (Solo lectura). Consulta el catálogo de plantillas arquitectónicas disponibles para scaffolding (monolito_modular, clean_architecture, mvc, event_driven).",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "materializar_proyecto_scaffolding",
            "description": "Nivel 1 (Reversible). Materializa el scaffolding completo de un proyecto en disco con estructura de carpetas, código ejecutable, Fitness Functions arquitectónicas (test_fitness_arquitectura.py) y repositorio Git inicializado.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_proyecto": {"type": "string", "description": "Nombre del proyecto a crear."},
                    "patron": {
                        "type": "string",
                        "description": "Patrón arquitectónico a aplicar ('auto' deduce el mejor patrón desde modelo_proyecto.json y drivers Fase 0).",
                        "enum": ["auto", "monolito_modular", "clean_architecture", "mvc", "event_driven"],
                    },
                    "stack": {"type": "string", "description": "Stack de tecnologías declarado para el proyecto."},
                    "ruta_destino": {"type": "string", "description": "Directorio donde crear el proyecto (por defecto el escritorio del usuario)."},
                    "componentes": {"type": "string", "description": "Módulos o componentes principales separados por coma."},
                    "inicializar_git": {"type": "boolean", "description": "Si inicializa un repositorio Git (.git) en la raíz (por defecto true)."},
                },
                "required": ["nombre_proyecto"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "razonar_arquitectura_profunda",
            "description": "Nivel 1 (Reversible cuando persistir_adr=true; Nivel 0 en consulta). Ejecuta un análisis de Primeros Principios (deepseek-reasoner / Chain-of-Architecture + Auto-Crítica Red Team) cruzando métricas en disco, drivers Fase 0, ADRs, lecciones aprendidas y matriz de 3 alternativas con trade-offs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "problema_o_dilema": {"type": "string", "description": "Dilema arquitectónico, decisión de diseño o problema complejo a razonar paso a paso."},
                    "ruta_proyecto": {"type": "string", "description": "Ruta o nombre del proyecto (por defecto '.')."},
                    "persistir_adr": {"type": "boolean", "description": "Si es true, persiste el dictamen como ADR oficial en modelo_proyecto.json para que el Blueprint y scaffolding hereden la decisión."},
                },
                "required": ["problema_o_dilema"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "registrar_leccion_arquitectura",
            "description": "Nivel 1 (Reversible). Registra permanentemente una Lección Aprendida o heurística arquitectónica (Post-Mortem) para no repetir errores contextuales o de diseño en futuros proyectos.",
            "parameters": {
                "type": "object",
                "properties": {
                    "titulo": {"type": "string", "description": "Título corto de la lección aprendida."},
                    "error_evitado": {"type": "string", "description": "Qué error o antipatrón se evita con esta lección."},
                    "regla_aprendida": {"type": "string", "description": "Regla concreta que Gaby aplicará siempre a partir de ahora."},
                    "stack": {"type": "string", "description": "Ámbito al que aplica (por defecto 'general')."},
                },
                "required": ["titulo", "error_evitado", "regla_aprendida"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ejecutar_red_team_arquitectura",
            "description": "Nivel 0 (Solo lectura). Ejecuta una Auditoría Adversarial Red Team y Matriz ATAM a partir de los artefactos declarados del proyecto (.md, .sql, .json).",
            "parameters": {
                "type": "object",
                "properties": {
                    "objetivo_o_ruta": {"type": "string", "description": "Ruta del proyecto/carpeta de entregables o nombre del sistema a auditar."},
                    "descripcion_contexto": {"type": "string", "description": "Contexto funcional o reglas del proyecto."},
                    "componentes": {"type": "string", "description": "Componentes o módulos principales separados por coma."},
                    "stack": {"type": "string", "description": "Stack tecnológico del proyecto (por defecto 'auto')."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "planificar_qa_y_equipo_arquitectura",
            "description": "Nivel 1 (Reversible). Genera la Matriz de Pruebas de Regresión y la asignación de módulos para el equipo indicado, actualizando el Blueprint .md.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_proyecto": {"type": "string", "description": "Nombre del proyecto."},
                    "componentes": {"type": "string", "description": "Componentes o módulos del proyecto separados por coma."},
                    "equipo_github": {"type": "string", "description": "Usuarios de GitHub de los desarrolladores separados por coma."},
                    "stack": {"type": "string", "description": "Stack tecnológico del proyecto (por defecto 'auto')."},
                    "ruta_blueprint_md": {"type": "string", "description": "Ruta del archivo o carpeta del Blueprint .md para actualizarlo en disco."},
                },
                "required": ["nombre_proyecto"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gestionar_fase_proyecto_arquitectura",
            "description": "Nivel 1 (Reversible). Gestiona de forma modular y persistente las fases (Fase 0 de Drivers + 10 fases de diseño y verificación) del protocolo maestro de arquitectura en Desktop/<NombreProyecto>/estado_diseno.json y modelo_proyecto.json.",
            "parameters": {
                "type": "object",
                "properties": {
                    "nombre_proyecto": {"type": "string", "description": "Nombre del proyecto a diseñar o auditar."},
                    "accion": {
                        "type": "string",
                        "description": "Acción a ejecutar: 'iniciar', 'registrar_drivers', 'aprobar_fase', 'aprobar_componentes', 'avanzar', 'consultar', 'validar_lista_rechazo', 'validar_consistencia', 'generar_informe'.",
                        "enum": ["iniciar", "registrar_drivers", "aprobar_fase", "aprobar_componentes", "avanzar", "consultar", "validar_lista_rechazo", "validar_consistencia", "generar_informe"]
                    },
                    "fase": {"type": "integer", "description": "Número de fase (0 al 10; 0 corresponde a Drivers Arquitectónicos)."},
                    "contenido": {"type": "string", "description": "Contenido Markdown, drivers Fase 0, reglas, tablas o notas de la fase."},
                    "ruta_destino": {"type": "string", "description": "Directorio personalizado para guardar estado_diseno.json (opcional)."}
                },
                "required": ["nombre_proyecto", "accion"]
            }
        }
    },
]
