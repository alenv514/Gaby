"""
core/juicio_arquitectonico.py — Motor determinista de Juicio Arquitectónico (Nivel Principal Architect).

Conecta el Modelo del Proyecto (Capa 2: `drivers_arquitectura`, `decisiones_adr`, tablas, FKs, UKs,
endpoints, roles y componentes) con:
  1. Diagnóstico de restricciones faltantes (Fase 0: Descubrimiento de Drivers).
  2. Matriz de Decisión Multi-Criterio real sobre los 6 patrones arquitectónicos soportados.
  3. Escenarios de Calidad Medibles (ATAM cuantitativo trazable al modelo).
  4. Prueba de Localidad del Cambio (Modificabilidad e impacto por módulo).
  5. Selección de Walking Skeleton (flujo vertical crítico #1) y Fitness Functions verificables.

100% determinista, sin dependencias externas y libre de términos de dominio o tecnologías ajenas.
"""
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from core.modelo_proyecto import (
    ETIQUETA_NO_DEFINIDO,
    crear_drivers_vacios,
    extraer_drivers_desde_texto,
    fusionar_drivers_arquitectura,
)
from core.verificador_documentos import normalizar_clave_identificador

PATRONES_CATALOGO: Tuple[Tuple[str, str, str, str], ...] = (
    (
        "monolito_modular",
        "Monolito Modular",
        "Módulos con fronteras internas claras desplegados en un único proceso transaccional.",
        "Exige disciplina de importaciones para impedir acoplamiento directo entre módulos internos.",
    ),
    (
        "mvc",
        "Capas / MVC",
        "Separación lineal entre entrada, lógica de aplicación y persistencia para alcance directo.",
        "La capa de servicios tiende a concentrar acoplamiento cuando crecen los subdominios.",
    ),
    (
        "clean_architecture",
        "Arquitectura Limpia / Hexagonal",
        "Núcleo de dominio y casos de uso aislados de adaptadores externos mediante puertos explícitos.",
        "Introduce sobrecarga de mapeo e interfaces adicionales en operaciones elementales.",
    ),
    (
        "event_driven",
        "Orientada a Eventos",
        "Productores y consumidores desacoplados mediante bus de eventos y procesamiento asíncrono.",
        "Implica consistencia eventual, manejo de duplicados (idempotencia) y trazabilidad distribuida.",
    ),
    (
        "monorepo_microservicios_bff",
        "Monorepo / Servicios con BFF",
        "Múltiples servicios y clientes coordinados en un repositorio unificado tras puerta de enlace.",
        "Requiere sincronización de contratos compartidos y orquestación local de múltiples procesos.",
    ),
    (
        "microservicios",
        "Microservicios Independientes",
        "Servicios autónomos con ciclo de despliegue y almacenamiento físicamente aislados.",
        "Alto costo operativo de red, observabilidad distribuida y ausencia de transacciones locales entre servicios.",
    ),
)

_NOMBRES_PATRONES = {clave: titulo for clave, titulo, _, _ in PATRONES_CATALOGO}

_ETIQUETAS_DRIVERS_HUMANAS = {
    "1_dev": "1 desarrollador (equipo unitario)",
    "equipo_pequeno_2_5": "Equipo pequeño (2 a 5 desarrolladores)",
    "multi_equipo_6_mas": "Múltiples equipos autónomos (6+ desarrolladores)",
    "baja_local": "Baja / local o departamental",
    "media_transaccional": "Media transaccional sostenida",
    "alta_distribuida": "Alta concurrencia distribuida",
    "minimo_un_proceso": "Mínimo (despliegue en un único proceso/nodo)",
    "moderado_nube_administrada": "Moderado (servicio administrado)",
    "alto_orquestado": "Alto (clúster multi-nodo orquestado)",
}


def normalizar_patron_explicito(texto_patron: str) -> str:
    """Convierte un alias textual en una clave canónica de patrón si fue indicado explícitamente."""
    pk_raw = (texto_patron or "").strip().lower().replace(" ", "_").replace("-", "_")
    if not pk_raw or pk_raw == "auto":
        return ""
    if pk_raw == "monolito_modular" or "monolito" in pk_raw:
        return "monolito_modular"
    if any(k in pk_raw for k in ("monorepo", "bff", "workspaces")):
        return "monorepo_microservicios_bff"
    if any(k in pk_raw for k in ("clean", "hexagonal", "puerto")):
        return "clean_architecture"
    if any(k in pk_raw for k in ("evento", "event", "pubsub")):
        return "event_driven"
    if "micro" in pk_raw:
        return "microservicios"
    if any(k in pk_raw for k in ("mvc", "capa", "service_layer")):
        return "mvc"
    return ""


def extraer_patron_desde_texto_adr(texto: str) -> str:
    """Extrae el patrón arquitectónico recomendado desde un dictamen o decisión ADR."""
    if not texto or not texto.strip():
        return ""
    segmento = texto
    m_dictamen = re.search(r"(?:4\.\s*DICTAMEN|DICTAMEN\s+ARQUITECT[OÓ]NICO|DECISI[OÓ]N)([\s\S]+)$", texto, re.IGNORECASE)
    if m_dictamen:
        segmento = m_dictamen.group(1)

    low = segmento.lower()
    patrones_busqueda = (
        ("monorepo_microservicios_bff", r"\b(monorepo_microservicios_bff|monorepo\s+con\s+bff|monorepo\s+de\s+servicios)\b"),
        ("clean_architecture", r"\b(clean_architecture|clean\s+architecture|arquitectura\s+limpia|arquitectura\s+hexagonal|puertos\s+y\s+adaptadores)\b"),
        ("event_driven", r"\b(event_driven|event[\-\s]driven|orientada\s+a\s+eventos)\b"),
        ("monolito_modular", r"\b(monolito_modular|monolito\s+modular|modular\s+monolith)\b"),
        ("microservicios", r"\b(microservicios\s+independientes|arquitectura\s+de\s+microservicios|\bmicroservicios\b)\b"),
        ("mvc", r"\b(\bmvc\b|arquitectura\s+en\s+capas|modelo[\-\s]vista[\-\s]controlador)\b"),
    )
    for clave, rx in patrones_busqueda:
        if re.search(rx, low):
            return clave
    return ""


def diagnosticar_drivers_faltantes(modelo: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Evalúa qué restricciones del mundo real (`drivers_arquitectura`) están definidas
    y formula las preguntas concisas de Arquitecta Principal para Fase 0 si faltan datos.
    """
    mod = modelo if isinstance(modelo, dict) else {}
    drv = fusionar_drivers_arquitectura(crear_drivers_vacios(), mod.get("drivers_arquitectura"))

    faltantes: List[str] = []
    preguntas: List[str] = []

    if not drv["tamano_equipo"]:
        faltantes.append("tamano_equipo")
        preguntas.append(
            "1. **Equipo y mantenimiento:** ¿Lo desarrollarás y mantendrás tú solo (`1_dev`), un equipo pequeño (`2-5`) o múltiples equipos independientes?"
        )
    if not drv["escala_concurrencia"]:
        faltantes.append("escala_concurrencia")
        preguntas.append(
            "2. **Escala y concurrencia real:** ¿Esperas carga local/moderada o picos simultáneos intensivos sobre los mismos registros?"
        )
    if not drv["invariantes_criticos"]:
        faltantes.append("invariantes_criticos")
        preguntas.append(
            "3. **Invariantes no negociables:** ¿Qué fallo está prohibido en este sistema (ej. pérdida de consistencia ACID, duplicados por doble envío, fuga entre organizaciones, operación sin red o latencia de eventos)?"
        )
    if not drv["presupuesto_operativo"] or not drv["ejes_de_cambio"]:
        if not drv["presupuesto_operativo"]:
            faltantes.append("presupuesto_operativo")
        if not drv["ejes_de_cambio"]:
            faltantes.append("ejes_de_cambio")
        preguntas.append(
            "4. **Despliegue y evolución:** ¿Prefieres operar un único proceso simple de bajo costo y qué parte cambiará más seguido (reglas de negocio, adaptadores externos, vistas o volumen de eventos)?"
        )

    declarados_md: List[str] = []
    if drv["tamano_equipo"]:
        declarados_md.append(f"**Equipo:** {_ETIQUETAS_DRIVERS_HUMANAS.get(drv['tamano_equipo'], drv['tamano_equipo'])}")
    if drv["escala_concurrencia"]:
        declarados_md.append(f"**Escala / Concurrencia:** {_ETIQUETAS_DRIVERS_HUMANAS.get(drv['escala_concurrencia'], drv['escala_concurrencia'])}")
    if drv["invariantes_criticos"]:
        declarados_md.append(f"**Invariantes críticos:** {', '.join(f'`{x}`' for x in drv['invariantes_criticos'])}")
    if drv["presupuesto_operativo"]:
        declarados_md.append(f"**Presupuesto operativo:** {_ETIQUETAS_DRIVERS_HUMANAS.get(drv['presupuesto_operativo'], drv['presupuesto_operativo'])}")
    if drv["ejes_de_cambio"]:
        declarados_md.append(f"**Ejes de cambio probable:** {', '.join(f'`{x}`' for x in drv['ejes_de_cambio'])}")

    return {
        "drivers": drv,
        "faltantes": faltantes,
        "completo": len(faltantes) == 0,
        "preguntas": preguntas[:4],
        "declarados_md": declarados_md,
    }


def _detectar_monorepo_en_disco(carpeta: Optional[Path]) -> bool:
    if not carpeta or not carpeta.exists() or not carpeta.is_dir():
        return False
    try:
        if (carpeta / "services").is_dir() and ((carpeta / "apps").is_dir() or (carpeta / "packages").is_dir()):
            return True
        if any((carpeta / f_w).exists() for f_w in ("pnpm-workspace.yaml", "nx.json", "turbo.json")):
            return True
    except Exception:
        return False
    return False


def _contar_fks_modelo(tablas: List[Dict[str, Any]]) -> List[Tuple[str, str, str]]:
    aristas: List[Tuple[str, str, str]] = []
    for tab in tablas:
        if not isinstance(tab, dict) or not tab.get("nombre"):
            continue
        t_nom = str(tab["nombre"])
        fks = tab.get("fks")
        if isinstance(fks, dict):
            for col_fk, dest in fks.items():
                if col_fk and dest:
                    aristas.append((t_nom, str(col_fk), str(dest)))
        elif isinstance(fks, list):
            for fk in fks:
                if isinstance(fk, dict) and fk.get("columna") and fk.get("tabla_destino"):
                    aristas.append((t_nom, str(fk["columna"]), str(fk["tabla_destino"])))
    return aristas


def evaluar_matriz_decision_arquitectura(
    patron: str = "auto",
    carpeta: Optional[Path] = None,
    nombre_proyecto: str = "",
    descripcion: str = "",
    componentes: str = "",
    stack: str = "auto",
    modelo: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evalúa los 6 patrones arquitectónicos soportados cruzando `drivers_arquitectura`,
    `decisiones_adr`, artefactos reales en `modelo_proyecto.json` y topología física en disco.
    """
    mod = modelo if isinstance(modelo, dict) else {}
    pk_raw = (patron or "auto").strip().lower().replace(" ", "_").replace("-", "_")
    # Preservar compatibilidad con llamadas donde `patron` es explícito salvo `auto`
    patron_explicito = ""
    if pk_raw not in ("", "auto"):
        patron_explicito = normalizar_patron_explicito(pk_raw)

    tiene_monorepo_disco = _detectar_monorepo_en_disco(carpeta)

    # Combinar drivers persistidos con señales explícitas no destructivas en `descripcion`
    drv_modelo = mod.get("drivers_arquitectura") if isinstance(mod.get("drivers_arquitectura"), dict) else {}
    drv_hint = extraer_drivers_desde_texto(descripcion) if descripcion else crear_drivers_vacios()
    drv = fusionar_drivers_arquitectura(drv_hint, drv_modelo)

    tablas = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    entidades = [e for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    endpoints = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    reglas = list(mod.get("reglas_negocio") or [])
    roles = [str(r.get("rol")) for r in (mod.get("roles_permisos") or []) if isinstance(r, dict) and r.get("rol")]
    stack_ver = str((mod.get("stack") or {}).get("verificado") or "").strip()
    fuentes_mod = sorted({
        str(f.get("archivo"))
        for f in (mod.get("registro_fuentes") or [])
        if isinstance(f, dict) and f.get("archivo")
    })
    comps_lista = [c.strip() for c in re.split(r"[,\n]+", componentes or "") if c.strip()] or [
        str(c.get("nombre")) for c in (mod.get("componentes") or []) if isinstance(c, dict) and c.get("nombre")
    ]
    aristas_fk = _contar_fks_modelo(tablas)

    tablas_nom = [str(t["nombre"]) for t in tablas]
    ent_nom = [str(e["nombre"]) for e in entidades]
    ep_rutas = [f"{str(ep.get('metodo', 'GET')).upper()} {ep.get('ruta')}" for ep in endpoints]

    hechos_citados: List[str] = []
    if tablas_nom:
        hechos_citados.append(f"{len(tablas_nom)} tabla(s) ({', '.join(tablas_nom[:6])})")
    elif ent_nom:
        hechos_citados.append(f"{len(ent_nom)} entidad(es) ({', '.join(ent_nom[:6])})")
    if aristas_fk:
        hechos_citados.append(f"{len(aristas_fk)} relación(es) FK verificada(s)")
    if ep_rutas:
        hechos_citados.append(f"{len(ep_rutas)} endpoint(s) ({', '.join(ep_rutas[:4])})")
    if reglas:
        hechos_citados.append(f"{len(reglas)} regla(s) de negocio")
    if roles:
        hechos_citados.append(f"{len(roles)} rol(es) ({', '.join(roles[:4])})")
    if stack_ver:
        hechos_citados.append(f"stack verificado `{stack_ver}`")
    if drv["tamano_equipo"]:
        hechos_citados.append(f"equipo `{drv['tamano_equipo']}`")
    if drv["escala_concurrencia"]:
        hechos_citados.append(f"concurrencia `{drv['escala_concurrencia']}`")
    if drv["invariantes_criticos"]:
        hechos_citados.append(f"invariantes `{', '.join(drv['invariantes_criticos'][:4])}`")
    if fuentes_mod:
        hechos_citados.append(f"fuentes: {', '.join(fuentes_mod[:4])}")

    resumen_hechos = "; ".join(hechos_citados) if hechos_citados else "solo parámetros de llamada (sin artefactos previos en el modelo)"

    # Puntajes multi-criterio transparentes
    num_datos = max(len(tablas_nom), len(ent_nom))
    num_comps = len(comps_lista)
    invs = set(drv.get("invariantes_criticos") or [])
    ejes = set(drv.get("ejes_de_cambio") or [])
    equipo = drv.get("tamano_equipo") or ""
    escala = drv.get("escala_concurrencia") or ""
    presupuesto = drv.get("presupuesto_operativo") or ""

    puntajes: Dict[str, int] = {
        "monolito_modular": 62,
        "mvc": 46,
        "clean_architecture": 48,
        "event_driven": 36,
        "monorepo_microservicios_bff": 34,
        "microservicios": 22,
    }
    razones_puntaje: Dict[str, List[str]] = {k: [] for k in puntajes}

    # 1. Topología física en disco
    if tiene_monorepo_disco:
        puntajes["monorepo_microservicios_bff"] += 65
        razones_puntaje["monorepo_microservicios_bff"].append("estructura física multi-paquete/servicios detectada en disco")

    # 2. Evaluación por tamaño de equipo y presupuesto operativo (Principio KISS)
    if equipo == "1_dev" or presupuesto == "minimo_un_proceso":
        puntajes["microservicios"] -= 35
        razones_puntaje["microservicios"].append("penalizado por sobrecarga operativa desproporcionada para equipo unitario o proceso único")
        puntajes["monolito_modular"] += 10
        razones_puntaje["monolito_modular"].append("óptimo costo operativo en un solo proceso desplegable")
        if not tiene_monorepo_disco:
            puntajes["monorepo_microservicios_bff"] -= 18
        if "baja_latencia_eventos" not in invs and "volumen_eventos" not in ejes:
            puntajes["event_driven"] -= 18
            razones_puntaje["event_driven"].append("consistencia eventual innecesaria sin flujo asíncrono requerido")

    if equipo == "multi_equipo_6_mas":
        puntajes["microservicios"] += 35
        razones_puntaje["microservicios"].append("múltiples equipos requieren despliegues autónomos sin bloqueo cruzado")
        puntajes["monorepo_microservicios_bff"] += 20

    if escala == "alta_distribuida":
        puntajes["microservicios"] += 30
        puntajes["event_driven"] += 15
        razones_puntaje["microservicios"].append("escala distribuida demanda escalado horizontal selectivo")
    elif escala == "baja_local":
        puntajes["mvc"] += 14
        puntajes["microservicios"] -= 20

    if presupuesto == "alto_orquestado":
        puntajes["microservicios"] += 25
        razones_puntaje["microservicios"].append("presupuesto operativo soporta orquestación y observabilidad distribuida")

    # 3. Evaluación por invariantes críticos y complejidad de modelo
    if "alcance_crud_simple" in invs or (
        equipo == "1_dev"
        and escala == "baja_local"
        and 0 < num_datos <= 3
        and len(aristas_fk) <= 1
        and "aislamiento_dominio" not in invs
        and "operacion_offline" not in invs
        and "baja_latencia_eventos" not in invs
    ):
        puntajes["mvc"] += 34
        razones_puntaje["mvc"].append("alcance CRUD directo con baja densidad relacional favorece capas simples sin sobre-ingeniería")

    if num_datos >= 5 or len(reglas) >= 5:
        puntajes["mvc"] -= 15
        puntajes["monolito_modular"] += 10
        razones_puntaje["mvc"].append("múltiples entidades y reglas degradan una capa de servicios plana")

    if "transacciones_acid" in invs or len(aristas_fk) >= 2:
        puntajes["monolito_modular"] += 14
        razones_puntaje["monolito_modular"].append("integridad transaccional ACID inmediata en memoria sin latencia de red")
        if len(aristas_fk) >= 3:
            puntajes["microservicios"] -= 15
            razones_puntaje["microservicios"].append("alta densidad de FKs obligaría a sagas distribuidas costosas")

    if "aislamiento_dominio" in invs:
        puntajes["clean_architecture"] += 28
        razones_puntaje["clean_architecture"].append("requiere aislar reglas críticas del dominio frente a infraestructura")
    if "operacion_offline" in invs:
        puntajes["clean_architecture"] += 22
        razones_puntaje["clean_architecture"].append("operación desconectada exige desacoplar casos de uso de adaptadores remotos")
    if "integraciones_externas" in ejes:
        puntajes["clean_architecture"] += 20
        razones_puntaje["clean_architecture"].append("alta rotación de adaptadores externos justifica inversión de dependencias")
    if "reglas_dominio" in ejes and len(reglas) >= 3:
        puntajes["clean_architecture"] += 12
        puntajes["monolito_modular"] += 6

    if "baja_latencia_eventos" in invs:
        puntajes["event_driven"] += 42
        razones_puntaje["event_driven"].append("ingesta o reacción asíncrona de eventos exige desacoplamiento por bus")
    if "volumen_eventos" in ejes:
        puntajes["event_driven"] += 24
        razones_puntaje["event_driven"].append("crecimiento de consumidores asíncronos favorece publicación/suscripción")

    if num_comps >= 2 and puntajes["monolito_modular"] == 62:
        razones_puntaje["monolito_modular"].append("múltiples módulos cohesionados bajo un despliegue simple")

    # 4. Consultar ADR oficial vigente en el modelo del proyecto
    adr_activo: Optional[Dict[str, Any]] = None
    for adr_cand in reversed(mod.get("decisiones_adr") or []):
        if not isinstance(adr_cand, dict):
            continue
        if str(adr_cand.get("estado") or "Aceptado").lower() not in ("aceptado", "aprobado", "vigente"):
            continue
        pat_adr = normalizar_patron_explicito(str(adr_cand.get("patron_recomendado") or "")) or extraer_patron_desde_texto_adr(
            f"{adr_cand.get('titulo', '')} {adr_cand.get('decision', '')}"
        )
        if pat_adr:
            adr_activo = {**adr_cand, "patron_resuelto": pat_adr}
            break

    ranking = sorted(puntajes.items(), key=lambda par: par[1], reverse=True)
    ganador_matriz = ranking[0][0]
    advertencia_tradeoff = ""

    if patron_explicito:
        elegido = patron_explicito
        motivo_eleccion = f"Patrón seleccionado explícitamente (`{elegido}`) sobre los hechos del modelo: {resumen_hechos}."
        if elegido != ganador_matriz and (puntajes[ganador_matriz] - puntajes[elegido]) >= 25:
            advertencia_tradeoff = (
                f"[ADVERTENCIA DE TRADE-OFF ARQUITECTÓNICO] El patrón solicitado (`{elegido}`, {puntajes[elegido]} pts) "
                f"presenta menor ajuste frente a `{ganador_matriz}` ({puntajes[ganador_matriz]} pts) según las restricciones actuales. "
                f"Revisa los costos operativos asumidos en la Sección 8."
            )
    elif adr_activo:
        elegido = str(adr_activo["patron_resuelto"])
        puntajes[elegido] = max(puntajes[elegido], ranking[0][1] + 5)
        ranking = sorted(puntajes.items(), key=lambda par: par[1], reverse=True)
        motivo_eleccion = (
            f"Patrón regido por decisión arquitectónica vigente `[{adr_activo.get('id', 'ADR')}] {adr_activo.get('titulo', '')}` "
            f"(`{elegido}`) sobre los hechos del modelo: {resumen_hechos}."
        )
    else:
        elegido = ganador_matriz
        razones_ganador = "; ".join(razones_puntaje.get(elegido) or ["mejor equilibrio simplicidad/modularidad sobre los artefactos declarados"])
        motivo_eleccion = (
            f"Patrón seleccionado por Matriz Multi-Criterio (`{elegido}`, {puntajes[elegido]} pts: {razones_ganador}) "
            f"sobre los hechos del modelo: {resumen_hechos}."
        )

    filas_comp: List[str] = []
    for clave, titulo, cuando_si, costo_base in PATRONES_CATALOGO:
        pts = puntajes.get(clave, 0)
        razones_especificas = "; ".join(razones_puntaje.get(clave) or [])
        if clave == elegido:
            estado = f"**Seleccionado ({pts} pts)**"
            razon = motivo_eleccion
        else:
            estado = f"Descartado ({pts} pts)"
            detalle = razones_especificas if razones_especificas else costo_base
            razon = f"{detalle} (Ideal cuando: {cuando_si})"
        filas_comp.append(f"| **{titulo}** | {estado} | {razon} |")

    bloque_hechos_md = (
        "\n".join(f"- {h}" for h in hechos_citados)
        if hechos_citados
        else f"- {ETIQUETA_NO_DEFINIDO}"
    )
    linea_adv = f"\n> {advertencia_tradeoff}\n" if advertencia_tradeoff else ""
    bloque_decision = (
        f"### Matriz de Decisión Arquitectónica\n\n"
        f"- **Criterio aplicado:** {motivo_eleccion}\n"
        f"{linea_adv}\n"
        f"#### Hechos del Modelo Citados\n"
        f"{bloque_hechos_md}\n\n"
        f"| Arquitectura Evaluada | Decisión y Puntaje | Justificación Contextual |\n"
        f"| :--- | :--- | :--- |\n"
        + "\n".join(filas_comp)
    )

    # Construir sacrificios conscientes y gatillo de evolución contextualizados
    ref_datos = f"las {len(tablas_nom)} tabla(s) (`{', '.join(tablas_nom[:4])}`)" if tablas_nom else (
        f"las {len(ent_nom)} entidad(es) (`{', '.join(ent_nom[:4])}`)" if ent_nom else "los datos del proyecto"
    )
    sacrificios_map = {
        "monolito_modular": (
            f"Se renuncia al escalado y despliegue independiente por módulo: todos los componentes comparten ciclo de vida "
            f"y recursos de proceso sobre {ref_datos} a cambio de transacciones locales inmediatas y mínima complejidad operativa."
        ),
        "mvc": (
            f"Se acepta menor aislamiento entre lógica de aplicación y persistencia sobre {ref_datos} a cambio de "
            f"velocidad de entrega directa y cero capas intermedias innecesarias."
        ),
        "clean_architecture": (
            f"Se asume mayor volumen de contratos, puertos y mapeadores entre capas para proteger las reglas del modelo "
            f"({len(reglas)} regla(s) declarada(s)) frente a cambios de adaptadores externos."
        ),
        "event_driven": (
            f"Se sacrifica consistencia inmediata entre emisores y consumidores sobre {ref_datos}, exigiendo claves de "
            f"idempotencia y manejo explícito de reintentos."
        ),
        "monorepo_microservicios_bff": (
            f"Se asume coordinación de compilación y versionado de contratos compartidos entre clientes y servicios internos sobre {ref_datos}."
        ),
        "microservicios": (
            f"Se sacrifica atomicidad transaccional local entre servicios y simplicidad de despliegue sobre {ref_datos}, "
            f"exigiendo trazabilidad de red, tolerancia a fallos parciales y reconciliación asíncrona."
        ),
    }
    gatillos_map = {
        "mvc": (
            f"Migrar hacia **Monolito Modular** si el modelo supera 6 entidades acopladas o si las reglas ({len(reglas)} actuales) "
            f"empiezan a duplicarse entre controladores."
        ),
        "monolito_modular": (
            f"Extraer únicamente el módulo cuello de botella a proceso separado cuando métricas reales demuestren contención sostenida "
            f"o ciclos de despliegue incompatibles entre equipos sobre {ref_datos}."
        ),
        "clean_architecture": (
            f"Separar adaptadores pesados a procesos autónomos únicamente si la carga de integración externa bloquea el hilo principal del dominio."
        ),
        "event_driven": (
            f"Particionar colas y consumidores por clave de dominio cuando la latencia de procesamiento supere el umbral operativo esperado."
        ),
        "monorepo_microservicios_bff": (
            f"Separar repositorios solo si equipos distintos requieren políticas de seguridad o ciclos de lanzamiento completamente aislados."
        ),
        "microservicios": (
            f"Consolidar servicios con chatarrería de red síncrona en un **Monolito Modular** si las llamadas cruzadas degradan la latencia extremo a extremo."
        ),
    }

    sacrificios_txt = (
        str(adr_activo.get("consecuencias_tradeoffs") or "").strip()
        if adr_activo and str(adr_activo.get("consecuencias_tradeoffs") or "").strip()
        else sacrificios_map.get(elegido, sacrificios_map["monolito_modular"])
    )

    return {
        "patron_elegido": elegido,
        "titulo_patron": _NOMBRES_PATRONES.get(elegido, elegido),
        "bloque_decision_md": bloque_decision,
        "puntajes": puntajes,
        "ranking": ranking,
        "adr_activo": adr_activo,
        "drivers_efectivos": drv,
        "advertencia_tradeoff": advertencia_tradeoff,
        "sacrificios_conscientes": sacrificios_txt,
        "gatillo_evolucion": gatillos_map.get(elegido, gatillos_map["monolito_modular"]),
        "hechos_citados": hechos_citados,
    }


def generar_escenarios_calidad_atam(
    modelo: Optional[Dict[str, Any]],
    patron_elegido: str,
) -> List[Dict[str, str]]:
    """
    Construye escenarios de atributos de calidad ATAM cuantitativos y verificables
    usando exclusivamente identificadores respaldados en `modelo_proyecto.json`.
    """
    mod = modelo if isinstance(modelo, dict) else {}
    tablas = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    entidades = [e for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    endpoints = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    roles = [str(r.get("rol")) for r in (mod.get("roles_permisos") or []) if isinstance(r, dict) and r.get("rol")]
    reglas = list(mod.get("reglas_negocio") or [])
    aristas_fk = _contar_fks_modelo(tablas)

    uks: List[Tuple[str, str]] = []
    tablas_ordenadas = sorted(
        tablas,
        key=lambda t: (
            len(t.get("fks") or {}) * 3
            + sum(1 for c in (t.get("columnas") or []) if isinstance(c, dict) and (c.get("unique") or str(c.get("tag") or "").upper() == "UK")) * 2
            + len(t.get("columnas") or [])
        ),
        reverse=True,
    )
    for t in tablas_ordenadas:
        t_nom = str(t["nombre"])
        for c in t.get("columnas") or []:
            if isinstance(c, dict) and (c.get("unique") or str(c.get("tag") or "").upper() == "UK"):
                uks.append((t_nom, str(c["nombre"])))

    eps_mutantes_todos = [ep for ep in endpoints if str(ep.get("metodo") or "").upper() in {"POST", "PUT", "PATCH", "DELETE"}]
    eps_mutantes = [
        ep for ep in eps_mutantes_todos
        if not any(s in ("auth", "auths", "login", "logout") for s in str(ep.get("ruta") or "").lower().split("/"))
    ] or eps_mutantes_todos
    eps_lectura_dom = [
        ep for ep in endpoints
        if not any(s in ("auth", "auths", "login", "logout") for s in str(ep.get("ruta") or "").lower().split("/"))
    ] or endpoints
    aristas_inter_tabla = [(th, cf, tp) for th, cf, tp in aristas_fk if th.lower() != tp.lower()] or aristas_fk

    escenarios: List[Dict[str, str]] = []

    # Escenario 1: Concurrencia / Unicidad e Idempotencia
    if uks or eps_mutantes:
        recurso_uk = f"`{uks[0][0]}.{uks[0][1]}`" if uks else f"`{tablas_ordenadas[0]['nombre']}`" if tablas_ordenadas else "registro del modelo"
        ep_ref = f"`{eps_mutantes[0]['metodo'].upper()} {eps_mutantes[0]['ruta']}`" if eps_mutantes else "operación mutante declarada"
        escenarios.append({
            "id": "ATAM-01",
            "atributo": "Integridad Concurrente e Idempotencia",
            "estimulo": f"Solicitudes simultáneas o reintento duplicado sobre {ep_ref}",
            "entorno": f"Operación normal bajo concurrencia sobre {recurso_uk}",
            "respuesta": "Transacción atómica y validación de restricción única en persistencia antes de confirmar",
            "metrica": "0 registros duplicados; conflicto concurrente rechazado con código HTTP 409",
        })

    # Escenario 2: Integridad Referencial ante Fallo Parcial
    if aristas_inter_tabla:
        t_hija, col_fk, t_padre = aristas_inter_tabla[0]
        escenarios.append({
            "id": f"ATAM-0{len(escenarios) + 1}",
            "atributo": "Consistencia Referencial y Recuperación",
            "estimulo": f"Intento de mutación huérfana o interrupción a mitad de transacción entre `{t_hija}.{col_fk}` y `{t_padre}`",
            "entorno": "Fallo de validación o desconexión temporal de persistencia",
            "respuesta": f"Reversión transaccional completa (`ROLLBACK`) y política referencial explícita hacia `{t_padre}`",
            "metrica": f"0 registros huérfanos en `{t_hija}`; 100% de referencias válidas verificables",
        })
    elif tablas_ordenadas or entidades:
        nom_base = f"`{tablas_ordenadas[0]['nombre']}`" if tablas_ordenadas else f"`{entidades[0]['nombre']}`"
        escenarios.append({
            "id": f"ATAM-0{len(escenarios) + 1}",
            "atributo": "Atomicidad de Datos",
            "estimulo": f"Excepción inesperada durante actualización de estado en {nom_base}",
            "entorno": "Ejecución transaccional estándar",
            "respuesta": "Reversión íntegra de la unidad de trabajo sin cambios parciales",
            "metrica": f"0 estados corruptos o incompletos en {nom_base}",
        })

    # Escenario 3: Control de Acceso por Roles Declarados
    if roles:
        ep_sec = f"`{eps_lectura_dom[0]['metodo'].upper()} {eps_lectura_dom[0]['ruta']}`" if eps_lectura_dom else "puntos de entrada protegidos"
        roles_txt = ", ".join(f"`{r}`" for r in roles[:3])
        escenarios.append({
            "id": f"ATAM-0{len(escenarios) + 1}",
            "atributo": "Seguridad y Autorización",
            "estimulo": f"Petición sin credenciales o fuera del alcance permitido para los roles ({roles_txt}) sobre {ep_sec}",
            "entorno": "Exposición en red con datos activos",
            "respuesta": "Verificación de identidad y permisos en frontera de entrada previa a ejecutar lógica de negocio",
            "metrica": "100% de accesos no autorizados bloqueados con HTTP 401/403 y 0 mutaciones indebidas",
        })

    # Escenario 4: Cumplimiento de Reglas del Dominio y Aislamiento Estructural
    titulo_pat = _NOMBRES_PATRONES.get(patron_elegido, patron_elegido)
    regla_cita = f" ({len(reglas)} regla(s) activa(s))" if reglas else ""
    escenarios.append({
        "id": f"ATAM-0{len(escenarios) + 1}",
        "atributo": "Mantenibilidad y Aislamiento Estructural",
        "estimulo": f"Modificación evolutiva de una regla de validación{regla_cita} dentro de {titulo_pat}",
        "entorno": "Evolución continua del código fuente",
        "respuesta": "Cambio encapsulado en el módulo propietario sin alterar esquemas ajenos ni crear ciclos",
        "metrica": "0 ciclos de importación entre paquetes y 100% de pruebas de contrato en verde",
    })

    return escenarios


def evaluar_localidad_cambio(
    modelo: Optional[Dict[str, Any]],
    lista_componentes: List[str],
    patron_elegido: str,
) -> Dict[str, Any]:
    """
    Simula los 3 cambios evolutivos más probables sobre los artefactos reales del modelo
    y mide cuántos componentes impacta cada uno (Prueba de Localidad del Cambio).
    """
    mod = modelo if isinstance(modelo, dict) else {}
    comps = [c.strip() for c in (lista_componentes or []) if c and c.strip()]
    tablas = [str(t["nombre"]) for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    entidades = [str(e["nombre"]) for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    endpoints = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    aristas_fk = _contar_fks_modelo([t for t in (mod.get("tablas") or []) if isinstance(t, dict)])

    def _buscar_comps_afectados(identificadores: List[str], max_fallback: int = 1) -> List[str]:
        if not comps:
            return []
        claves_id = {normalizar_clave_identificador(x) for x in identificadores if x}
        claves_id.discard("")
        impactados: List[str] = []
        for comp in comps:
            c_norm = normalizar_clave_identificador(comp)
            subtokens = {
                normalizar_clave_identificador(tok)
                for tok in re.findall(r"[A-Za-z0-9]+", comp)
                if len(tok) >= 3
            }
            if (c_norm and c_norm in claves_id) or (subtokens & claves_id):
                impactados.append(comp)
        if not impactados:
            impactados = comps[:max_fallback]
        return impactados

    tablas_objs_loc = sorted(
        [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")],
        key=lambda t: len(t.get("fks") or {}) * 3 + len(t.get("columnas") or []),
        reverse=True,
    )
    foco_principal = str(tablas_objs_loc[0]["nombre"]) if tablas_objs_loc else (entidades[0] if entidades else (comps[0] if comps else ""))
    eps_dom_loc = [
        ep for ep in endpoints
        if not any(s in ("auth", "auths", "login", "logout") for s in str(ep.get("ruta") or "").lower().split("/"))
    ] or endpoints
    ep_principal = f"{eps_dom_loc[0]['metodo'].upper()} {eps_dom_loc[0]['ruta']}" if eps_dom_loc else ""
    aristas_loc = [(th, cf, tp) for th, cf, tp in aristas_fk if th.lower() != tp.lower()] or aristas_fk

    simulaciones: List[Dict[str, str]] = []

    # Cambio 1: Regla / validación interna de negocio
    imp_1 = _buscar_comps_afectados([foco_principal], max_fallback=1)
    lbl_foco_1 = f"`{foco_principal}`" if foco_principal else "el módulo principal"
    simulaciones.append({
        "cambio": f"Ajuste en regla de validación o estado interno sobre {lbl_foco_1}",
        "impactados": ", ".join(f"`{c}`" for c in imp_1) if imp_1 else ETIQUETA_NO_DEFINIDO,
        "indice": "Alta (1 módulo)" if len(imp_1) <= 1 else f"Media ({len(imp_1)} módulos)",
        "regla_aislamiento": "Mantener invariantes encapsulados en el servicio/dominio propietario sin filtrarlos a vistas o clientes.",
    })

    # Cambio 2: Evolución de contrato de entrada / API
    seg_ep = [s for s in (eps_dom_loc[0]["ruta"].split("/") if eps_dom_loc else []) if s and not s.startswith("{") and s.lower() not in ("api", "v1", "v2")]
    imp_2 = _buscar_comps_afectados(seg_ep or [foco_principal], max_fallback=1)
    lbl_ep = f"`{ep_principal}`" if ep_principal else f"la entrada de {lbl_foco_1}"
    simulaciones.append({
        "cambio": f"Extensión de campos opcionales o filtros de consulta en {lbl_ep}",
        "impactados": ", ".join(f"`{c}`" for c in imp_2) if imp_2 else ETIQUETA_NO_DEFINIDO,
        "indice": "Alta (1 módulo)" if len(imp_2) <= 1 else f"Media ({len(imp_2)} módulos)",
        "regla_aislamiento": "Versionar o extender DTO/esquema de entrada sin exponer directamente las columnas físicas de persistencia.",
    })

    # Cambio 3: Relación cruzada / adaptador de persistencia
    if aristas_loc:
        t_h, col_fk, t_p = aristas_loc[0]
        imp_3 = _buscar_comps_afectados([t_h, t_p], max_fallback=min(2, len(comps) or 1))
        indice_3 = (
            "Alta (1 módulo)"
            if len(imp_3) <= 1
            else ("Media (2 módulos coordinados)" if len(imp_3) == 2 else f"Alerta de Acoplamiento ({len(imp_3)} módulos)")
        )
        simulaciones.append({
            "cambio": f"Evolución de política referencial o consulta cruzada entre `{t_h}.{col_fk}` y `{t_p}`",
            "impactados": ", ".join(f"`{c}`" for c in imp_3) if imp_3 else ETIQUETA_NO_DEFINIDO,
            "indice": indice_3,
            "regla_aislamiento": f"Comunicar `{t_h}` y `{t_p}` mediante interfaz de servicio o puerto explícito, prohibiendo mutaciones cruzadas sin control.",
        })
    else:
        imp_3 = comps[:1]
        simulaciones.append({
            "cambio": f"Sustitución o ajuste de adaptador de almacenamiento en `{_NOMBRES_PATRONES.get(patron_elegido, patron_elegido)}`",
            "impactados": ", ".join(f"`{c}`" for c in imp_3) if imp_3 else ETIQUETA_NO_DEFINIDO,
            "indice": "Alta (capa de persistencia aislada)",
            "regla_aislamiento": "Concentrar consultas físicas en repositorios/adaptadores para no tocar reglas de negocio.",
        })

    return {"simulaciones": simulaciones}


def construir_walking_skeleton_y_fitness_functions(
    modelo: Optional[Dict[str, Any]],
    lista_componentes: List[str],
    patron_elegido: str,
) -> Dict[str, Any]:
    """
    Identifica el Walking Skeleton (primer flujo vertical crítico a construir y verificar de extremo a extremo)
    y las Fitness Functions (funciones de aptitud arquitectónica) trazadas al modelo real.
    """
    mod = modelo if isinstance(modelo, dict) else {}
    tablas = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    entidades = [e for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    endpoints = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    roles = [str(r.get("rol")) for r in (mod.get("roles_permisos") or []) if isinstance(r, dict) and r.get("rol")]
    aristas_fk = _contar_fks_modelo(tablas)
    comps = [c.strip() for c in (lista_componentes or []) if c and c.strip()]

    # Elegir la tabla/entidad con mayor riesgo estructural (más FKs + UKs + columnas)
    tabla_critica = ""
    if tablas:
        ordenadas_t = sorted(
            tablas,
            key=lambda t: (
                len(t.get("fks") or {}) * 3
                + sum(1 for c in (t.get("columnas") or []) if isinstance(c, dict) and c.get("unique")) * 2
                + len(t.get("columnas") or [])
            ),
            reverse=True,
        )
        tabla_critica = str(ordenadas_t[0]["nombre"])
    elif entidades:
        tabla_critica = str(entidades[0]["nombre"])

    eps_escritura = [ep for ep in endpoints if str(ep.get("metodo") or "").upper() in {"POST", "PUT", "PATCH"}]
    ep_critico = ""
    if eps_escritura:
        clave_tc = normalizar_clave_identificador(tabla_critica)
        ep_match = next(
            (
                ep for ep in eps_escritura
                if clave_tc and any(normalizar_clave_identificador(seg) == clave_tc for seg in str(ep.get("ruta") or "").split("/"))
            ),
            eps_escritura[0],
        )
        ep_critico = f"{str(ep_match.get('metodo', 'POST')).upper()} {ep_match.get('ruta')}"
    elif endpoints:
        ep_critico = f"{str(endpoints[0].get('metodo', 'GET')).upper()} {endpoints[0].get('ruta')}"

    comp_critico = comps[0] if comps else ""
    if tabla_critica and comps:
        clave_tc = normalizar_clave_identificador(tabla_critica)
        for c in comps:
            if clave_tc and (
                normalizar_clave_identificador(c) == clave_tc
                or clave_tc in {normalizar_clave_identificador(w) for w in re.findall(r"[A-Za-z0-9]+", c)}
            ):
                comp_critico = c
                break

    actor_ws = f"`{roles[0]}`" if roles else "Actor autenticado"
    ep_ws = f"`{ep_critico}`" if ep_critico else f"Punto de entrada ({ETIQUETA_NO_DEFINIDO})"
    comp_ws = f"`{comp_critico}`" if comp_critico else f"Módulo central ({ETIQUETA_NO_DEFINIDO})"
    persist_ws = f"`{tabla_critica}`" if tabla_critica else f"Persistencia ({ETIQUETA_NO_DEFINIDO})"

    walking_skeleton = {
        "recorrido": f"{actor_ws} -> {ep_ws} -> {comp_ws} -> {persist_ws}",
        "criterio_exito": (
            f"Ejecutar una operación completa de ida y vuelta desde {ep_ws} hasta {persist_ws} validando autenticación, "
            f"reglas del modelo, persistencia real, manejo de error controlado y prueba automatizada en verde antes de implementar módulos secundarios."
        ),
    }

    reglas_frontera_patron = {
        "clean_architecture": "`domain/` prohibido importar de `infrastructure/` o `presentation/`",
        "mvc": "`models/` prohibido importar de `controllers/` o `views/`",
        "event_driven": "`producers/` prohibido importar directamente de `consumers/` (solo vía `event_bus`)",
        "monolito_modular": "0 ciclos de importación entre paquetes de `modulos/` y `core/` libre de dependencias hacia módulos de dominio",
        "monorepo_microservicios_bff": "Servicios en `services/` aislados entre sí; contratos compartidos únicamente desde `packages/`",
        "microservicios": "0 accesos cruzados a tablas privadas de otro servicio; integración únicamente por contrato explícito",
    }
    regla_capas = reglas_frontera_patron.get(patron_elegido, reglas_frontera_patron["monolito_modular"])

    fitness_functions: List[Dict[str, str]] = [
        {
            "id": "FF-01",
            "dimension": "Fronteras de Capas y Aciclicidad",
            "regla": regla_capas,
            "verificacion": "Análisis AST de importaciones (`auditar_arquitectura_proyecto` / `test_fitness_arquitectura.py`) con 0 ciclos",
        },
        {
            "id": "FF-02",
            "dimension": "Integridad Relacional de Esquema",
            "regla": (
                f"100% de las {len(aristas_fk)} FK(s) declaradas resuelven a PK del mismo tipo físico"
                if aristas_fk
                else f"Esquema de {persist_ws} con claves primarias y tipos explícitos sin texto genérico en montos o fechas"
            ),
            "verificacion": "Casilla determinista `integridad_fk_tablas` en estado `[OK]`",
        },
        {
            "id": "FF-03",
            "dimension": "Paridad Contrato <-> Persistencia",
            "regla": (
                f"Coherencia exacta de tipos entre los {len(endpoints)} endpoint(s) y las columnas de {persist_ws}"
                if endpoints and tabla_critica
                else "Alineación 1:1 de tipos entre esquemas de entrada/salida y modelo de datos"
            ),
            "verificacion": "Casillas `contratos_openapi` y `coherencia_tipos_sql_openapi` en estado `[OK]`",
        },
        {
            "id": "FF-04",
            "dimension": "Resiliencia del Walking Skeleton",
            "regla": f"El flujo {walking_skeleton['recorrido']} rechaza entradas inválidas y preserva atomicidad ante fallo",
            "verificacion": "Prueba automatizada de humo/integración ejecutada con código de salida `0`",
        },
    ]

    return {
        "walking_skeleton": walking_skeleton,
        "fitness_functions": fitness_functions,
    }


def formatear_secciones_juicio_blueprint(
    modelo: Optional[Dict[str, Any]],
    evaluacion_patron: Dict[str, Any],
    info_patron: Dict[str, str],
    lista_componentes: List[str],
) -> Tuple[str, str, str]:
    """
    Construye los 3 bloques Markdown enriquecidos para `generar_blueprint_arquitectura`:
      1. Bloque de Drivers Arquitectónicos y ADR vigente (para Sección 1).
      2. Sección 8 completa (Trade-offs reales + Escenarios ATAM medibles + Localidad del Cambio).
      3. Sección 9 completa (Gobernanza + Walking Skeleton + Fitness Functions verificables).
    """
    patron_elegido = str(evaluacion_patron.get("patron_elegido") or "monolito_modular")
    diag_drv = diagnosticar_drivers_faltantes(modelo)
    adr_activo = evaluacion_patron.get("adr_activo")

    # 1. Bloque Sección 1: Drivers y ADR
    lineas_drv = (
        "\n".join(f"- {d}" for d in diag_drv["declarados_md"])
        if diag_drv["declarados_md"]
        else f"- {ETIQUETA_NO_DEFINIDO} (se aplican supuestos conservadores KISS hasta registrar Fase 0)."
    )
    bloque_adr = ""
    if isinstance(adr_activo, dict) and adr_activo.get("id"):
        bloque_adr = (
            f"\n### Decisión Arquitectónica Vigente (`{adr_activo['id']}`)\n"
            f"- **Título:** {adr_activo.get('titulo', '')}\n"
            f"- **Dictamen:** {adr_activo.get('decision', '')}\n"
        )
    bloque_sec1 = (
        f"\n### Restricciones y Drivers Arquitectónicos (Fase 0)\n"
        f"{lineas_drv}\n"
        f"{bloque_adr}"
    )

    # 2. Sección 8: Trade-offs + Escenarios ATAM + Localidad del Cambio
    escenarios_atam = generar_escenarios_calidad_atam(modelo, patron_elegido)
    filas_atam = "\n".join(
        f"| **{e['id']} ({e['atributo']})** | {e['estimulo']} | {e['entorno']} | {e['respuesta']} | {e['metrica']} |"
        for e in escenarios_atam
    )

    localidad = evaluar_localidad_cambio(modelo, lista_componentes, patron_elegido)
    filas_loc = "\n".join(
        f"| {s['cambio']} | {s['impactados']} | **{s['indice']}** | {s['regla_aislamiento']} |"
        for s in localidad["simulaciones"]
    )

    seccion_8 = (
        f"## 8. Evaluación de Trade-offs, Escenarios ATAM y Localidad del Cambio\n\n"
        f"### 8.1 Trade-offs Contextuales y Gatillo de Evolución\n\n"
        f"| Dimensión | Análisis Contextual del Proyecto |\n| :--- | :--- |\n"
        f"| **Ventajas Estructurales** | {info_patron['ventajas']} |\n"
        f"| **Sacrificios Conscientes Asumidos** | {evaluacion_patron['sacrificios_conscientes']} |\n"
        f"| **Gatillo Medible de Evolución** | {evaluacion_patron['gatillo_evolucion']} |\n\n"
        f"### 8.2 Escenarios de Atributos de Calidad Medibles (ATAM)\n\n"
        f"| Escenario | Estímulo | Entorno | Respuesta Arquitectónica | Métrica Verificable |\n"
        f"| :--- | :--- | :--- | :--- | :--- |\n"
        f"{filas_atam}\n\n"
        f"### 8.3 Prueba de Localidad del Cambio (Modificabilidad)\n\n"
        f"| Cambio Evolutivo Probable | Componentes Impactados | Índice de Localidad | Regla de Aislamiento |\n"
        f"| :--- | :--- | :--- | :--- |\n"
        f"{filas_loc}\n\n---\n\n"
    )

    # 3. Sección 9: Gobernanza + Walking Skeleton + Fitness Functions
    ws_ff = construir_walking_skeleton_y_fitness_functions(modelo, lista_componentes, patron_elegido)
    ws = ws_ff["walking_skeleton"]
    filas_ff = "\n".join(
        f"| **{ff['id']}** | {ff['dimension']} | {ff['regla']} | {ff['verificacion']} |"
        for ff in ws_ff["fitness_functions"]
    )

    seccion_9 = (
        f"## 9. Reglas de Gobernanza, Walking Skeleton y Fitness Functions\n\n"
        f"### 9.1 Principios Innegociables de Implementación\n"
        f"1. **Responsabilidad Única (SRP):** Mantener módulos cohesivos respetando los límites del patrón seleccionado.\n"
        f"2. **Sin Secretos en Código:** Credenciales y configuración sensible residen exclusivamente en variables de entorno.\n"
        f"3. **Falla Elegante y Transaccional:** Registrar errores con contexto explícito, revertir transacciones incompletas y prohibir capturas vacías.\n\n"
        f"### 9.2 Walking Skeleton (Primer Flujo Vertical Crítico a Construir)\n"
        f"- **Recorrido de Extremo a Extremo:** {ws['recorrido']}\n"
        f"- **Criterio de Validación Temprana:** {ws['criterio_exito']}\n\n"
        f"### 9.3 Fitness Functions (Funciones de Aptitud Verificables)\n\n"
        f"| ID | Dimensión Arquitectónica | Regla Invariante | Mecanismo de Verificación |\n"
        f"| :--- | :--- | :--- | :--- |\n"
        f"{filas_ff}\n\n---\n\n"
    )

    return bloque_sec1, seccion_8, seccion_9
