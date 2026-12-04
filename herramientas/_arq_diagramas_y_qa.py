# =============================================================================

# herramientas/_arq_diagramas_y_qa.py — Constructores Mermaid, Red Team y QA/Equipo

# =============================================================================

import json
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from ._arq_analisis_estatico import (
    _RAIZ_GABY,
    _es_carpeta_desktop_raiz,
    _resolver_directorio_proyecto,
)

_PLANTILLAS_PATRONES: Dict[str, Dict[str, str]] = {
    "monolito_modular": {
        "nombre": "Monolito Modular (Modular Monolith)",
        "descripcion": "Unifica el despliegue en un solo proceso dividiendo el código en módulos independientes con fronteras claras.",
        "estructura": "proyecto/\n├── config/\n├── core/\n├── modulos/\n├── infraestructura/\n└── pruebas/",
        "ventajas": "Simplicidad operativa, llamadas locales sin latencia de red, transacciones locales y pruebas rápidas.",
        "desventajas": "Comparte recursos en un mismo proceso; exige disciplina en los límites entre módulos.",
        "cuando_escalar": "Extraer un módulo solo cuando la telemetría o carga lo justifique.",
    },
    "monorepo_microservicios_bff": {
        "nombre": "Monorepo de Servicios Desacoplados con Puerta de Enlace (BFF)",
        "descripcion": "Organiza aplicaciones cliente, una puerta de enlace y servicios independientes dentro de un mismo repositorio.",
        "estructura": (
            "proyecto/\n"
            "├── apps/\n"
            "├── services/\n"
            "├── packages/\n"
            "└── tests/"
        ),
        "ventajas": "Desacopla clientes de servicios internos, centraliza el punto de entrada y comparte contratos.",
        "desventajas": "Requiere mantener contratos sincronizados y coordinación entre procesos.",
        "cuando_escalar": "Escalar por separado solo los servicios con mayor carga transaccional.",
    },
    "clean_architecture": {
        "nombre": "Clean Architecture / Arquitectura Hexagonal (Ports & Adapters)",
        "descripcion": "Aísla las reglas y casos de uso de infraestructura y transporte mediante inversión de dependencias.",
        "estructura": "proyecto/\n├── domain/\n├── application/\n├── infrastructure/\n├── presentation/\n└── tests/",
        "ventajas": "Núcleo independiente de adaptadores externos; pruebas unitarias sin infraestructura pesada.",
        "desventajas": "Mayor número de capas e interfaces de adaptación.",
        "cuando_escalar": "Adecuado cuando existen reglas complejas o múltiples adaptadores.",
    },
    "mvc": {
        "nombre": "Arquitectura en Capas / MVC con Capa de Servicios",
        "descripcion": "Separa puntos de entrada, capa de servicios y acceso a datos.",
        "estructura": "proyecto/\n├── controllers/\n├── services/\n├── models/\n├── views/\n└── tests/",
        "ventajas": "Estructura directa, baja sobrecarga inicial y separación clara entre transporte y persistencia.",
        "desventajas": "Riesgo de acoplamiento si la capa de servicios no delimita responsabilidades.",
        "cuando_escalar": "Evolucionar a módulos aislados cuando crezca el número de contextos.",
    },
    "event_driven": {
        "nombre": "Arquitectura Orientada a Eventos (Event-Driven / Pub-Sub)",
        "descripcion": "Los productores publican eventos en un bus asíncrono hacia consumidores desacoplados.",
        "estructura": "proyecto/\n├── event_bus/\n├── producers/\n├── consumers/\n├── state/\n└── tests/",
        "ventajas": "Desacoplamiento entre emisores y receptores; soporte natural para flujos asíncronos.",
        "desventajas": "Exige trazabilidad de eventos y manejo explícito de consistencia eventual.",
        "cuando_escalar": "Escalar consumidores de forma independiente según volumen de eventos.",
    },
    "microservicios": {
        "nombre": "Arquitectura de Microservicios con Puerta de Enlace",
        "descripcion": "Servicios autónomos desplegados de forma independiente con almacenamiento propio.",
        "estructura": "sistema/\n├── gateway/\n├── servicio_a/\n├── servicio_b/\n└── tests/",
        "ventajas": "Despliegue y escalado independiente por servicio con aislamiento de fallos.",
        "desventajas": "Mayor complejidad operativa, latencia de red y coordinación distribuida.",
        "cuando_escalar": "Justificado cuando múltiples equipos o cargas exigen despliegues aislados.",
    },
}
def _dividir_componentes_respetando_parentesis(componentes_raw: str) -> List[str]:
    """Divide una lista de componentes por comas o saltos de línea sin romper comas dentro de paréntesis
    ni partir frases compuestas cuyo segundo fragmento inicia con conjunciones o preposiciones."""
    if not componentes_raw or not componentes_raw.strip():
        return []
    partes = [p.strip() for p in re.split(r"[,\n]\s*(?![^()]*\))", componentes_raw.strip()) if p and p.strip()]
    resultado: List[str] = []
    predominio_minusculas = sum(1 for x in partes if x and x[0].islower()) >= max(1, len(partes) * 0.7)
    for p in partes:
        es_continuacion = (
            bool(resultado)
            and any(p.lower().startswith(c) for c in ("y ", "e ", "o ", "u ", "con ", "de ", "para ", "en "))
        )
        if not es_continuacion and not predominio_minusculas and bool(resultado) and resultado[-1][0].isupper() and p[0].islower() and not any(k in p for k in ("/", ".", "-", "_")):
            es_continuacion = True

        if es_continuacion:
            resultado[-1] = f"{resultado[-1]}, {p}"
        else:
            resultado.append(p)
    return resultado
def _etiqueta_db_por_stack(nombre_stack: str = "", cliente_datos: str = "") -> str:
    """Devuelve la etiqueta de persistencia únicamente desde los hechos o cliente verificado del proyecto."""
    if cliente_datos and cliente_datos.strip():
        return cliente_datos.strip()
    return "Persistencia del proyecto"


def _sanear_diagrama_mermaid(codigo: str) -> str:
    """Sanea cualquier diagrama Mermaid para evitar errores de parseo ('got PS' por paréntesis en |...|
    y 'got NEWLINE' por punto y coma ';' dentro de mensajes de sequenceDiagram)."""
    if not codigo or not codigo.strip():
        return codigo
    lineas_limpias: List[str] = []
    lineas = codigo.strip().splitlines()
    encabezado = lineas[0].strip().lower() if lineas else ""
    es_secuencia = encabezado.startswith("sequencediagram")

    def _limpiar_etiqueta_arista(match: re.Match) -> str:
        contenido = match.group(1).strip()
        contenido = re.sub(r"\s*\(([^)]*)\)", r" - \1", contenido)
        contenido = contenido.replace("(", "").replace(")", "").replace("[", "").replace("]", "").replace(";", ",")
        return f"|{contenido.strip()}|"

    for idx, linea in enumerate(lineas):
        if idx == 0:
            lineas_limpias.append(linea)
            continue
        if es_secuencia:
            if ":" in linea:
                prefijo, msg = linea.split(":", 1)
                msg = msg.replace(";", ",")
                linea = f"{prefijo}:{msg}"
        else:
            linea = re.sub(r"\|([^|\n]+)\|", _limpiar_etiqueta_arista, linea)
        lineas_limpias.append(linea)
    return "\n".join(lineas_limpias)


def _construir_estructura_directorios_neutra(nombre_proy: str, patron_key: str, lista_comp: List[str]) -> str:
    """Construye el árbol de directorios neutro usando únicamente el patrón y los módulos del modelo."""
    slug = re.sub(r"[^\w\-]", "_", nombre_proy.strip().lower()).strip("_") or "proyecto"
    modulos = []
    for c in lista_comp[:8]:
        m_s = re.sub(r"[^a-zA-Z0-9_\-]", "_", c.strip().lower()).strip("_")
        if m_s and m_s not in modulos:
            modulos.append(m_s)

    if patron_key == "clean_architecture":
        capas = ["domain", "application", "infrastructure", "presentation"]
        bloque_mods = "\n".join(f"│   ├── {m}/" for m in modulos) or "│   └── <modulos_del_modelo>/"
        return f"{slug}/\n" + "\n".join(f"├── {c}/" for c in capas) + f"\n└── modules/\n{bloque_mods}"

    if patron_key in ("monorepo_microservicios_bff", "microservicios"):
        bloque_mods = "\n".join(f"│   ├── {m}/" for m in modulos) or "│   └── <servicios_del_modelo>/"
        return f"{slug}/\n├── gateway/\n├── services/\n{bloque_mods}\n└── tests/"

    if patron_key == "event_driven":
        bloque_mods = "\n".join(f"│   ├── {m}/" for m in modulos) or "│   └── <consumidores_del_modelo>/"
        return f"{slug}/\n├── producers/\n├── event_bus/\n├── consumers/\n{bloque_mods}\n└── tests/"

    if not modulos:
        return f"{slug}/\n├── src/\n└── tests/"
    bloque_mods = "\n".join(f"    ├── {m}/" for m in modulos[:-1])
    ultimo = f"    └── {modulos[-1]}/"
    cuerpo = f"{bloque_mods}\n{ultimo}" if bloque_mods else ultimo
    return f"{slug}/\n├── src/\n{cuerpo}\n└── tests/"


def _construir_mermaid_arquitectura(
    nombre_proy: str,
    patron_key: str,
    lista_comp: List[str],
    nombre_stack: str = "",
    cliente_datos: str = "",
) -> str:
    """Construye un diagrama Mermaid neutro de arquitectura de componentes a partir de lista_comp."""
    etiqueta_db = _etiqueta_db_por_stack(nombre_stack, cliente_datos)

    if patron_key == "event_driven":
        ingesta: List[Tuple[str, str]] = []
        buses: List[Tuple[str, str]] = []
        dominios: List[Tuple[str, str]] = []
        paneles_ui: List[Tuple[str, str]] = []
        for idx, comp in enumerate(lista_comp, 1):
            etiqueta = comp.replace('"', "'").strip()
            cl = etiqueta.lower()
            if any(k in cl for k in ("bus", "broker", "event", "evento", "cola", "mensajer")):
                buses.append((f"BUS{idx}", etiqueta))
            elif any(k in cl for k in ("ingesta", "gateway", "entrada", "productor")):
                ingesta.append((f"GW{idx}", etiqueta))
            elif any(k in cl for k in ("panel", "centro", "frontend", "dashboard", "ui", "cliente")):
                paneles_ui.append((f"UI{idx}", etiqueta))
            else:
                dominios.append((f"DOM{idx}", etiqueta))
        if not buses:
            buses = [("BUS0", "Bus de Eventos")]
        if not ingesta:
            ingesta = [("GW0", "Capa de Ingesta")]
        if not dominios:
            dominios = [("DOM0", "Consumidores del Modelo")]
        lineas = ["graph TD", '    subgraph "Ingesta y Emisores"']
        for gid, glabel in ingesta:
            lineas.append(f'        {gid}["{glabel}"]')
        lineas.append("    end")
        lineas.append('    subgraph "Bus de Eventos"')
        for bid, blabel in buses:
            lineas.append(f'        {bid}["{blabel}"]')
        lineas.append("    end")
        lineas.append(f'    subgraph "Módulos Consumidores ({nombre_proy})"')
        for did, dlabel in dominios:
            lineas.append(f'        {did}["{dlabel}"]')
        lineas.append("    end")
        if paneles_ui:
            lineas.append('    subgraph "Presentación"')
            for uid, ulabel in paneles_ui:
                lineas.append(f'        {uid}["{ulabel}"]')
            lineas.append("    end")
        lineas.append('    subgraph "Persistencia"')
        lineas.append(f'        DB_DOM[("{etiqueta_db}")]')
        lineas.append("    end")
        for gid, _ in ingesta:
            for bid, _ in buses:
                lineas.append(f"    {gid} -->|Publica Eventos| {bid}")
        for bid, _ in buses:
            for did, _ in dominios:
                lineas.append(f"    {bid} ==>|Suscripción Asíncrona| {did}")
            for uid, _ in paneles_ui:
                lineas.append(f"    {bid} -.->|Actualización| {uid}")
        for did, _ in dominios:
            lineas.append(f"    {did} -->|Persistencia| DB_DOM")
        return _sanear_diagrama_mermaid("\n".join(lineas))

    frontends: List[Tuple[str, str]] = []
    gateways: List[Tuple[str, str]] = []
    servicios: List[Tuple[str, str]] = []
    paquetes: List[Tuple[str, str]] = []
    for idx, comp in enumerate(lista_comp, 1):
        etiqueta = comp.replace('"', "'").strip()
        cl = etiqueta.lower()
        if any(k in cl for k in ("gateway", "bff", "proxy", "enrutador")) and patron_key in ("monorepo_microservicios_bff", "microservicios"):
            gateways.append((f"GW{idx}", etiqueta))
        elif any(k in cl for k in ("packages/", "contracts", "shared", "common", "dto")):
            paquetes.append((f"PKG{idx}", etiqueta))
        elif any(k in cl for k in ("frontend", "web", "app", "cliente", "ui", "panel", "movil", "móvil")):
            frontends.append((f"FE{idx}", etiqueta))
        else:
            servicios.append((f"SVC{idx}", etiqueta))

    if patron_key in ("monorepo_microservicios_bff", "microservicios") and (frontends or gateways):
        if not frontends:
            frontends = [("FE0", "Clientes")]
        if not gateways:
            gateways = [("GW0", "Gateway")]
        if not servicios:
            servicios = [("SVC0", "Servicios del Modelo")]
        lineas = ["graph TD", '    subgraph "Clientes"']
        for fid, flabel in frontends:
            lineas.append(f'        {fid}["{flabel}"]')
        lineas.append("    end")
        lineas.append('    subgraph "Gateway"')
        for gid, glabel in gateways:
            lineas.append(f'        {gid}["{glabel}"]')
        lineas.append("    end")
        lineas.append(f'    subgraph "Módulos ({nombre_proy})"')
        for sid, slabel in servicios:
            lineas.append(f'        {sid}["{slabel}"]')
        lineas.append("    end")
        if paquetes:
            lineas.append('    subgraph "Contratos"')
            for pid, plabel in paquetes:
                lineas.append(f'        {pid}["{plabel}"]')
            lineas.append("    end")
        lineas.append('    subgraph "Persistencia"')
        lineas.append(f'        DB[("{etiqueta_db}")]')
        lineas.append("    end")
        for fid, _ in frontends:
            for gid, _ in gateways:
                lineas.append(f"    {fid} -->|Transporte| {gid}")
        for gid, _ in gateways:
            for sid, _ in servicios:
                lineas.append(f"    {gid} -->|Despacho| {sid}")
        for sid, _ in servicios:
            lineas.append(f"    {sid} --> DB")
            for pid, _ in paquetes:
                lineas.append(f"    {sid} -.->|Contratos| {pid}")
        return _sanear_diagrama_mermaid("\n".join(lineas))

    nodos_fe = [f'    {fid}["{flabel}"]\n    {fid} --> ENTRY' for fid, flabel in frontends]
    if not servicios:
        servicios = [(f"M{i}", c.replace('"', "'").strip()) for i, c in enumerate(lista_comp, 1)]
    nodos_srv = [
        f'        {sid}["{slabel}"]\n        ENTRY --> {sid}\n        {sid} --> DB'
        for sid, slabel in servicios
    ]
    bloque_fe = ("\n".join(nodos_fe) + "\n") if nodos_fe else '    CLIENT["Cliente"] --> ENTRY\n'
    return _sanear_diagrama_mermaid(
        "graph TD\n"
        f"{bloque_fe}"
        '    ENTRY["Capa de Entrada"]\n'
        f'    subgraph "Componentes ({nombre_proy})"\n' + "\n".join(nodos_srv) + "\n    end\n"
        f'    DB[("{etiqueta_db}")]'
    )



def _normalizar_ascii(texto: str) -> str:
    """Elimina tildes y caracteres diacríticos para generar identificadores limpios en Mermaid y SQL."""
    import unicodedata
    sin_diacriticos = "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    )
    return sin_diacriticos.replace("ñ", "n").replace("Ñ", "N")


def _limpiar_nombre_entidad(texto: str) -> str:
    """Convierte cualquier nombre de componente o palabra a un identificador seguro de entidad en mayúsculas."""
    ascii_txt = _normalizar_ascii(texto)
    limpio = re.sub(r"[^A-Za-z0-9_]+", "_", ascii_txt).strip("_").upper()
    return limpio or "ENTIDAD"


def _sintetizar_entidades_dinamicas(nombre_proy: str, lista_comp: List[str], descripcion: str = "") -> str:
    """Genera un esqueleto erDiagram Mermaid neutro a partir de entidades/componentes declarados."""
    from core.hechos_proyecto import es_nombre_carpeta_no_entidad
    candidatos = []
    for c in lista_comp:
        c_clean = c.strip()
        if not c_clean or es_nombre_carpeta_no_entidad(c_clean):
            continue
        candidatos.append(c_clean)

    if not candidatos:
        return "erDiagram\n    %% No definido en los artefactos del proyecto"

    entidades_sanitizadas = []
    seen = set()
    for c in candidatos[:8]:
        ent = _limpiar_nombre_entidad(c)
        if ent not in seen:
            seen.add(ent)
            entidades_sanitizadas.append(ent)

    out = ["erDiagram"]
    for ent in entidades_sanitizadas:
        out.append(
            f"    {ent} {{\n"
            f"        string id PK\n"
            f"    }}"
        )

    return _sanear_diagrama_mermaid("\n".join(out))

def _roles_validos_desde_modelo(mod: Optional[Dict[str, Any]]) -> List[str]:
    """Devuelve identificadores de rol estructuralmente válidos sin prosa ni nombres de tablas."""
    from core.hechos_proyecto import es_identificador_rol_valido, limpiar_nombre_rol

    m = mod if isinstance(mod, dict) else {}
    excluir: Set[str] = {
        str(t.get("nombre")).strip().lower()
        for t in (m.get("tablas") or [])
        if isinstance(t, dict) and t.get("nombre")
    } | {
        str(e.get("nombre")).strip().lower()
        for e in (m.get("entidades") or [])
        if isinstance(e, dict) and e.get("nombre")
    }
    roles_limpios: List[str] = []
    vistos: Set[str] = set()
    for r in (m.get("roles_permisos") or []):
        if not isinstance(r, dict) or not r.get("rol"):
            continue
        cand = limpiar_nombre_rol(str(r["rol"]))
        if es_identificador_rol_valido(cand, excluir) and cand.lower() not in vistos:
            vistos.add(cand.lower())
            roles_limpios.append(cand)
    return roles_limpios


def _construir_mermaid_interconexion(
    nombre_proy: str,
    patron_key: str,
    lista_comp: List[str],
    nombre_stack: str = "",
    descripcion: str = "",
    modelo: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """Genera el diagrama de interconexión (flowchart LR) y tabla de contratos leyendo `modelo_proyecto.json`."""
    mod = modelo or {}
    endpoints_mod = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    tablas_mod = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    cliente_datos = str((mod.get("stack") or {}).get("cliente_datos_label") or "").strip()
    db_etiqueta = cliente_datos or (f"Persistencia ({len(tablas_mod)} tabla(s))" if tablas_mod else "Persistencia / Almacenamiento")

    roles_mod = _roles_validos_desde_modelo(mod)
    actor_lbl = ", ".join(roles_mod[:3]) if roles_mod else "Cliente / Actor Externo"

    filas_tabla: List[str] = []
    lineas_mermaid: List[str] = [
        "flowchart LR",
        f'    EXT["{actor_lbl}"]',
        '    IN["Capa de Entrada"]',
        f'    subgraph MODS ["Módulos Declarados ({nombre_proy})"]',
    ]

    nodos: List[Tuple[str, str]] = []
    for idx, comp in enumerate(lista_comp[:8], 1):
        etiqueta = comp.replace('"', "'").strip()
        if not etiqueta:
            continue
        nid = f"M{idx}"
        lineas_mermaid.append(f'        {nid}["{etiqueta}"]')
        nodos.append((nid, etiqueta))

    if not nodos:
        lineas_mermaid.append('        M0["Sin componentes declarados"]')
        nodos.append(("M0", "Sin componentes declarados"))

    lineas_mermaid.extend([
        "    end",
        f'    DB[("{db_etiqueta}")]',
    ])

    if endpoints_mod:
        primer_ep = endpoints_mod[0]
        ep_tag = f"{str(primer_ep.get('metodo', 'GET')).upper()} {primer_ep.get('ruta')}"
        lineas_mermaid.append(f"    EXT -->|{ep_tag}| IN")
        for ep in endpoints_mod[:12]:
            met = str(ep.get("metodo", "GET")).upper()
            ruta = str(ep.get("ruta", ""))
            resumen = str(ep.get("resumen") or ep.get("descripcion") or "Operación declarada en modelo").replace("|", "/")
            tags_ep = ep.get("tags") or []
            destino = str(tags_ep[0]) if tags_ep else "Capa de Entrada"
            sc_ref = str(ep.get("schema_ref") or "No definido")
            filas_tabla.append(f"| {actor_lbl} | {destino} | HTTP `{met}` | `{ruta}` (`{sc_ref}`) | {resumen} |")
    else:
        lineas_mermaid.append("    EXT -->|Solicitud| IN")
        filas_tabla.append(f"| {actor_lbl} | Capa de Entrada | No definido | No definido | Punto de entrada |")

    for nid, nlabel in nodos:
        lineas_mermaid.append(f"    IN -->|Invocación| {nid}")
        lineas_mermaid.append(f"    {nid} -->|Lectura / Escritura| DB")
        if not endpoints_mod:
            filas_tabla.append(f"| Capa de Entrada | {nlabel} | No definido | No definido | Operación del módulo |")
        filas_tabla.append(f"| {nlabel} | {db_etiqueta} | No definido | No definido | Acceso a datos |")

    tabla_markdown = (
        "| Componente Origen | Componente Destino | Protocolo / Puerto | Contrato / Evento / DTO | Propósito de la Conexión |\n"
        "| :--- | :--- | :--- | :--- | :--- |\n"
        + "\n".join(filas_tabla)
    )
    return _sanear_diagrama_mermaid("\n".join(lineas_mermaid)), tabla_markdown


def _construir_mermaid_secuencia(
    nombre_proy: str,
    patron_key: str,
    lista_comp: List[str],
    nombre_stack: str = "",
    descripcion: str = "",
    modelo: Optional[Dict[str, Any]] = None,
) -> str:
    """Genera un diagrama de secuencia (sequenceDiagram) derivado desde `modelo_proyecto.json`."""
    mod = modelo or {}
    endpoints_mod = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    tablas_mod = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    roles_mod = _roles_validos_desde_modelo(mod)
    cliente_datos = str((mod.get("stack") or {}).get("cliente_datos_label") or "").strip()

    if not lista_comp and not endpoints_mod and not tablas_mod:
        return "sequenceDiagram\n    %% Flujo de secuencia: no definido en los artefactos del proyecto"

    actor_lbl = roles_mod[0] if roles_mod else "Actor"
    principal = (
        lista_comp[0].replace('"', "'").strip()
        if lista_comp
        else (tablas_mod[0]["nombre"] if tablas_mod else "ModuloPrincipal")
    )
    if endpoints_mod:
        ep0 = endpoints_mod[0]
        solicitud = f"{str(ep0.get('metodo', 'GET')).upper()} {ep0.get('ruta')}"
        tags0 = ep0.get("tags") or []
        if tags0:
            principal = str(tags0[0]).replace('"', "'").strip()
    else:
        solicitud = f"Solicitud sobre {principal}"

    db_lbl = cliente_datos or (tablas_mod[0]["nombre"] if tablas_mod else "Persistencia")

    return _sanear_diagrama_mermaid(
        "sequenceDiagram\n"
        "    autonumber\n"
        f"    actor Actor as {actor_lbl}\n"
        "    participant Entrada as Capa de Entrada\n"
        f"    participant Modulo as {principal}\n"
        f"    participant Persistencia as {db_lbl}\n\n"
        f"    Actor->>+Entrada: {solicitud}\n"
        "    Entrada->>+Modulo: Validar y despachar operación\n"
        f"    Modulo->>+Persistencia: Operar sobre {tablas_mod[0]['nombre'] if tablas_mod else 'modelo'}\n"
        "    Persistencia-->>-Modulo: Resultado\n"
        "    Modulo-->>-Entrada: Respuesta\n"
        "    Entrada-->>-Actor: Salida\n"
    )


def _normalizar_fks_tabla(tab: Dict[str, Any]) -> Dict[str, str]:
    """Normaliza las claves foráneas de una tabla de modelo/hechos (dict o lista) a `{col: destino}`."""
    fks_raw = tab.get("fks") if isinstance(tab, dict) else None
    fks_dict: Dict[str, str] = {}
    if isinstance(fks_raw, dict):
        fks_dict = {str(k): str(v) for k, v in fks_raw.items() if k and v}
    elif isinstance(fks_raw, list):
        fks_dict = {
            str(fk.get("columna")): str(fk.get("tabla_destino"))
            for fk in fks_raw
            if isinstance(fk, dict) and fk.get("columna") and fk.get("tabla_destino")
        }
    return fks_dict


def _construir_mermaid_er(
    nombre_proy: str,
    patron_key: str,
    lista_comp: List[str],
    nombre_stack: str = "",
    descripcion: str = "",
    hechos: Optional[Dict[str, Any]] = None,
    modelo: Optional[Dict[str, Any]] = None,
) -> str:
    """Genera un erDiagram Mermaid leyendo `modelo_proyecto.json` (`tablas` o `entidades`) o hechos reales."""
    from core.hechos_proyecto import construir_mermaid_er_desde_hechos

    mod = modelo or {}
    tablas_mod = list(mod.get("tablas") or [])
    if tablas_mod:
        tablas_norm: List[Dict[str, Any]] = [
            {**tab, "fks": _normalizar_fks_tabla(tab)}
            for tab in tablas_mod
            if isinstance(tab, dict) and tab.get("nombre")
        ]
        er_mod = construir_mermaid_er_desde_hechos({"tablas_bd": tablas_norm})
        if er_mod:
            return er_mod

    entidades_mod = [e for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    if entidades_mod:
        tablas_ent: List[Dict[str, Any]] = []
        for ent in entidades_mod:
            cols = [{"nombre": "id", "tipo": "int", "tag": "PK"}]
            for attr in ent.get("atributos") or []:
                a_clean = re.sub(r"[^A-Za-z0-9_]", "_", str(attr).strip())
                if a_clean and a_clean.lower() != "id":
                    cols.append({"nombre": a_clean, "tipo": "string", "tag": "FK" if a_clean.lower().endswith("_id") else ""})
            if ent.get("estados") and not any(c["nombre"].lower() == "estado" for c in cols):
                cols.append({"nombre": "estado", "tipo": "string", "tag": ""})
            tablas_ent.append({"nombre": str(ent["nombre"]), "columnas": cols, "fks": {}})
        er_ent = construir_mermaid_er_desde_hechos({"tablas_bd": tablas_ent})
        if er_ent:
            return er_ent

    if hechos:
        er_real = construir_mermaid_er_desde_hechos(hechos)
        if er_real:
            return er_real
    return _sintetizar_entidades_dinamicas(nombre_proy, lista_comp, descripcion)


def _acortar_texto_mermaid(texto: str, limite: int = 45) -> str:
    """Acorta una etiqueta para nodos Mermaid sin cortar URLs o tokens a la mitad."""
    limpio = str(texto or "").strip().replace('"', "'")
    if len(limpio) <= limite:
        return limpio
    corte = limpio[:limite]
    if " " in corte:
        corte = corte.rsplit(" ", 1)[0]
    return corte.rstrip(" /:-") or limpio[:limite]


def _construir_mermaid_actividades(
    nombre_proy: str,
    patron_key: str,
    lista_comp: List[str],
    descripcion: str = "",
    modelo: Optional[Dict[str, Any]] = None,
) -> str:
    """Genera un diagrama de flujo operativo (flowchart TD) derivado de reglas y endpoints del modelo."""
    mod = modelo or {}
    endpoints_mod = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    reglas_det = list(mod.get("reglas_negocio_detalle") or [])
    reglas_txt = list(mod.get("reglas_negocio") or [])
    tablas_mod = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]

    if endpoints_mod:
        ep0 = endpoints_mod[0]
        inicio_lbl = f"{str(ep0.get('metodo', 'GET')).upper()} {ep0.get('ruta')}"
    else:
        inicio_lbl = lista_comp[0].replace('"', "'").strip() if lista_comp else "No definido"

    if reglas_det:
        r0 = reglas_det[0]
        resumen_r0 = _acortar_texto_mermaid(str(r0.get("texto", "")), 42)
        regla_lbl = f"{r0.get('id', 'R-01')}: {resumen_r0}".replace('"', "'")
    elif reglas_txt:
        regla_lbl = _acortar_texto_mermaid(str(reglas_txt[0]), 48)
    else:
        regla_lbl = "Validar reglas del modelo"

    persist_lbl = f"Persistir en {tablas_mod[0]['nombre']}" if tablas_mod else "Persistir estado"

    return (
        "flowchart TD\n"
        f'    Inicio(["Inicio: {inicio_lbl}"]) --> Validar{{"¿{regla_lbl}?"}}\n'
        '    Validar -- "No" --> Rechazar["Rechazar solicitud"] --> FinError(["Fin: Error"])\n'
        '    Validar -- "Sí" --> Procesar["Ejecutar operación del modelo"]\n'
        f'    Procesar --> Persistir[("{persist_lbl}")]\n'
        '    Persistir --> FinOK(["Fin: Operación completada"])\n'
    )

def _resolver_carpeta_blueprint(nombre_proyecto: str, ruta_destino: str) -> Tuple[Path, bool]:
    """Devuelve (carpeta destino, es_repo_local). Sin ruta explícita, prefiere el repo local del proyecto."""
    try:
        from herramientas.sistema import _obtener_carpeta_base_usuario, _resolver_ruta
        if ruta_destino and ruta_destino.strip():
            carpeta = Path(_resolver_ruta(ruta_destino.strip()))
        else:
            candidato = _resolver_directorio_proyecto(nombre_proyecto.strip())
            if candidato.is_dir() and (candidato / ".git").exists() and candidato.resolve() != _RAIZ_GABY.resolve():
                carpeta = candidato
            else:
                carpeta = _obtener_carpeta_base_usuario("desktop")
    except OSError:
        carpeta = Path.home() / "Desktop"
    return carpeta, (carpeta / ".git").exists()

def _validar_coherencia_documento_arquitectura(
    doc: str,
    stack_principal: str,
    hechos: Optional[Dict[str, Any]] = None,
) -> Tuple[str, List[str]]:
    """Compuerta neutra: aplica saneamiento basado únicamente en hechos del proyecto cuando existen."""
    from core.hechos_proyecto import validar_y_sanear_entrega

    if hechos:
        doc, correcciones = validar_y_sanear_entrega(doc, hechos)
        return doc, correcciones
    return doc, []


def _verificar_y_bloquear_entrega(
    doc: str,
    modelo: Optional[Dict[str, Any]],
    extra_permitidos: Optional[Dict[str, Any]] = None,
    *,
    generador: str = "arquitectura",
    nombre_proyecto: str = "",
    carpeta_log: Optional[Path] = None,
) -> Optional[str]:
    """Capa 3: Verifica que los identificadores del documento existan en el modelo; bloquea y registra si fallan."""
    from core.verificador_documentos import verificar_entrega_generador

    ok, msg_bloqueo, _ = verificar_entrega_generador(
        doc,
        modelo,
        generador=generador,
        nombre_proyecto=nombre_proyecto,
        carpeta_log=carpeta_log,
        extra_permitidos=extra_permitidos,
    )
    return None if ok else msg_bloqueo


def _registrar_exito_generacion(
    carpeta: Optional[Path],
    *,
    generador: str,
    nombre_proyecto: str,
    modelo: Optional[Dict[str, Any]],
    documento: str,
    archivos_generados: Optional[List[str]] = None,
    stack_declarado: str = "",
) -> None:
    """Registra una generación aprobada en `<carpeta>/registro_generaciones.jsonl`."""
    from core.verificador_documentos import (
        evaluar_consistencia_artefactos,
        extraer_identificadores_documento,
        registrar_generacion_jsonl,
    )

    if not carpeta or _es_carpeta_desktop_raiz(carpeta):
        return
    eval_c = evaluar_consistencia_artefactos(modelo, ruta_dir=carpeta, stack_declarado=stack_declarado)
    extraidos = extraer_identificadores_documento(documento)
    registrar_generacion_jsonl(
        carpeta,
        generador=generador,
        nombre_proyecto=nombre_proyecto,
        estado="aprobado",
        archivos_generados=archivos_generados or [],
        modelo=modelo,
        identificadores=extraidos,
        casillas_consistencia=eval_c["casillas"],
        errores=eval_c["errores"],
    )


def _normalizar_clave_entidad(nombre: str) -> str:
    """Normaliza nombres de tabla, entidad, componente o segmento de ruta para cruce determinista."""
    limpio = re.sub(
        r"^(?:M[oó]dulo|Microservicio|Frontend\s*/\s*App|Paquete\s+Compartido)\s*:\s*",
        "",
        str(nombre or "").strip(),
        flags=re.IGNORECASE,
    )
    alnum = re.sub(r"[^a-z0-9]", "", limpio.lower())
    if len(alnum) > 5 and alnum.endswith(("ades", "ones")):
        return alnum[:-2]
    if len(alnum) > 4 and alnum.endswith("s"):
        return alnum[:-1]
    return alnum


def _recopilar_hechos_estructurales_modelo(modelo: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Extrae listas normalizadas de tablas, FKs, UKs, checks, endpoints, roles, estados y reglas desde Capa 2."""
    mod = modelo if isinstance(modelo, dict) else {}
    tablas = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    entidades = [e for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    endpoints = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    schemas = [s for s in (mod.get("schemas_api") or []) if isinstance(s, dict) and s.get("nombre")]
    roles_validos_set = {r.lower() for r in _roles_validos_desde_modelo(mod)}
    roles = [
        r for r in (mod.get("roles_permisos") or [])
        if isinstance(r, dict) and r.get("rol") and str(r.get("rol")).strip().lower() in roles_validos_set
    ]

    fk_edges: List[Tuple[str, str, str]] = []
    uks: List[Tuple[str, str]] = []
    checks: List[Tuple[str, str]] = []
    for tab in tablas:
        t_nom = str(tab["nombre"])
        for col_fk, destino in _normalizar_fks_tabla(tab).items():
            fk_edges.append((t_nom, col_fk, destino))
        for col in tab.get("columnas") or []:
            if not isinstance(col, dict) or not col.get("nombre"):
                continue
            tag = str(col.get("tag") or "").upper()
            if tag == "UK" or col.get("uk") is True:
                uks.append((t_nom, str(col["nombre"])))
        for chk in tab.get("checks") or []:
            if str(chk).strip():
                checks.append((t_nom, str(chk).strip()))

    estados_ent: List[Tuple[str, List[str]]] = []
    for ent in entidades:
        ests = [str(s).strip() for s in (ent.get("estados") or []) if str(s).strip()]
        if ests:
            estados_ent.append((str(ent["nombre"]), ests))

    reglas: List[Dict[str, str]] = []
    vistas_r: Set[str] = set()
    for r_det in mod.get("reglas_negocio_detalle") or []:
        if not isinstance(r_det, dict):
            continue
        txt_r = str(r_det.get("texto") or "").strip()
        if txt_r and txt_r not in vistas_r:
            vistas_r.add(txt_r)
            orig = r_det.get("origen") if isinstance(r_det.get("origen"), dict) else {}
            reglas.append({"id": str(r_det.get("id") or ""), "texto": txt_r, "archivo": str(orig.get("archivo") or "")})
    for r_txt in mod.get("reglas_negocio") or []:
        txt_r = str(r_txt or "").strip()
        if txt_r and txt_r not in vistas_r:
            vistas_r.add(txt_r)
            reglas.append({"id": "", "texto": txt_r, "archivo": ""})

    fuentes = sorted({
        str(f.get("archivo"))
        for f in (mod.get("registro_fuentes") or [])
        if isinstance(f, dict) and f.get("archivo")
    })
    return {
        "tablas": tablas,
        "entidades": entidades,
        "endpoints": endpoints,
        "schemas": schemas,
        "roles": roles,
        "fk_edges": fk_edges,
        "uks": uks,
        "checks": checks,
        "estados": estados_ent,
        "reglas": reglas,
        "fuentes": fuentes,
    }


def _perfilar_componente_desde_modelo(
    comp: str,
    modelo: Optional[Dict[str, Any]],
    hechos_est: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Cruza un componente con tablas, entidades, FKs, UKs, checks, estados, endpoints y reglas del modelo."""
    he = hechos_est if hechos_est is not None else _recopilar_hechos_estructurales_modelo(modelo)
    clave_c = _normalizar_clave_entidad(comp)
    nombre_exacto = str(comp or "").strip().lower()

    def _coincide(candidato: str) -> bool:
        c_str = str(candidato or "").strip().lower()
        return bool(c_str and (c_str == nombre_exacto or (clave_c and _normalizar_clave_entidad(c_str) == clave_c)))

    tablas_m = [t for t in he["tablas"] if _coincide(t["nombre"])]
    entidades_m = [e for e in he["entidades"] if _coincide(e["nombre"])]
    nombres_t = {str(t["nombre"]).lower() for t in tablas_m}
    claves_t = {_normalizar_clave_entidad(t["nombre"]) for t in tablas_m} | ({clave_c} if clave_c else set())

    fks_salientes = [(t, c, d) for t, c, d in he["fk_edges"] if t.lower() in nombres_t or _normalizar_clave_entidad(t) in claves_t]
    fks_entrantes = [(t, c, d) for t, c, d in he["fk_edges"] if (d.lower() in nombres_t or _normalizar_clave_entidad(d) in claves_t) and t.lower() not in nombres_t]
    uks_m = [(t, c) for t, c in he["uks"] if t.lower() in nombres_t or _normalizar_clave_entidad(t) in claves_t]
    checks_m = [(t, ch) for t, ch in he["checks"] if t.lower() in nombres_t or _normalizar_clave_entidad(t) in claves_t]
    estados_m = [(en, ests) for en, ests in he["estados"] if _coincide(en)]

    eps_m: List[Dict[str, Any]] = []
    for ep in he["endpoints"]:
        t_dest = str(ep.get("tabla_destino") or "")
        segs = [s for s in str(ep.get("ruta") or "").split("/") if s and not (s.startswith("{") and s.endswith("}")) and not re.match(r"^(api|v\d+)$", s, re.IGNORECASE)]
        coincide_ep = bool((t_dest and _coincide(t_dest)) or any(_coincide(seg) for seg in segs))
        if coincide_ep:
            eps_m.append(ep)
    eps_escritura = [ep for ep in eps_m if str(ep.get("metodo") or "").upper() in {"POST", "PUT", "PATCH", "DELETE"}]

    reglas_m: List[Dict[str, str]] = []
    if len(clave_c) >= 3:
        for reg in he["reglas"]:
            tokens = re.findall(r"[A-Za-z0-9_]+", reg["texto"])
            if any(len(_normalizar_clave_entidad(tok)) >= 3 and _normalizar_clave_entidad(tok) == clave_c for tok in tokens):
                reglas_m.append(reg)

    total_cols = sum(len(t.get("columnas") or []) for t in tablas_m) or sum(len(e.get("atributos") or []) for e in entidades_m)
    respaldado = bool(tablas_m or entidades_m or eps_m)
    complejidad = (
        len(fks_salientes) * 2
        + len(fks_entrantes)
        + len(eps_escritura) * 2
        + len(checks_m)
        + len(estados_m)
        + len(reglas_m) * 2
        + (1 if respaldado else 0)
    )
    return {
        "componente": comp,
        "respaldado": respaldado,
        "tablas": tablas_m,
        "entidades": entidades_m,
        "total_columnas": total_cols,
        "fks_salientes": fks_salientes,
        "fks_entrantes": fks_entrantes,
        "uks": uks_m,
        "checks": checks_m,
        "estados": estados_m,
        "endpoints": eps_m,
        "endpoints_escritura": eps_escritura,
        "reglas": reglas_m,
        "complejidad": complejidad,
    }


def _inferir_vectores_dominio_red_team(
    contexto_texto: str,
    componentes: List[str],
    stack: str = "",
    modelo: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Deriva vectores estructurales de riesgo exclusivamente desde entidades, FKs, endpoints, roles y reglas de Capa 2."""
    if not isinstance(modelo, dict) or not modelo:
        return ["nucleo_estructural"]

    he = _recopilar_hechos_estructurales_modelo(modelo)
    tiene_artefactos = bool(he["tablas"] or he["entidades"] or he["endpoints"] or he["roles"] or he["reglas"])
    if not tiene_artefactos:
        return ["nucleo_estructural"]

    vectores = ["nucleo_estructural"]
    if he["fk_edges"] or he["checks"]:
        vectores.append("integridad_referencial")
    if he["uks"] or he["checks"]:
        vectores.append("unicidad_y_consistencia_datos")
    if he["endpoints"]:
        vectores.append("superficie_api")
    if he["roles"]:
        vectores.append("control_acceso_roles")
    if he["estados"]:
        vectores.append("maquina_estados")
    if he["reglas"]:
        vectores.append("invariantes_reglas_negocio")
    return vectores


def _auditar_contradicciones_entregables_proyecto(
    ruta_dir: Optional[Path],
    stack_declarado: str = "",
    modelo: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Audita referencias FK, contratos OpenAPI, tipos SQL<->OpenAPI y stack mediante evaluador determinista."""
    from core.verificador_documentos import evaluar_consistencia_artefactos

    evaluacion = evaluar_consistencia_artefactos(modelo, ruta_dir=ruta_dir, stack_declarado=stack_declarado)
    return list(evaluacion["errores"])


def _construir_seccion_red_team_contextual(
    nombre_proyecto: str,
    nombre_stack: str,
    patron_key: str,
    componentes: List[str],
    descripcion: str,
    ruta_dir: Optional[Path] = None,
    modelo: Optional[Dict[str, Any]] = None,
    incluir_narrativa: Optional[bool] = None,
) -> str:
    """Construye la Sección Red Team y Matriz ATAM derivando escenarios, reglas y casillas calculadas desde Capa 2."""
    from core.verificador_documentos import evaluar_consistencia_artefactos

    vectores = _inferir_vectores_dominio_red_team(f"{nombre_proyecto} {descripcion}", componentes, nombre_stack, modelo=modelo)
    evaluacion = evaluar_consistencia_artefactos(modelo, ruta_dir=ruta_dir, stack_declarado=nombre_stack)
    hallazgos_cruzados = list(evaluacion["errores"])
    he = _recopilar_hechos_estructurales_modelo(modelo) if isinstance(modelo, dict) and modelo else {}

    partes_cruzado: List[str] = []
    if evaluacion["resumen_md"]:
        partes_cruzado.append(evaluacion["resumen_md"])
    if hallazgos_cruzados:
        partes_cruzado.append(
            "#### Alertas Detectadas\n" + "\n".join(f"- [ALERTA] {h}" for h in hallazgos_cruzados)
        )
    if partes_cruzado:
        titulo_b = (
            "### B. Alertas Detectadas en Auditoría Cruzada de Entregables"
            if hallazgos_cruzados
            else "### B. Verificación Cruzada de Entregables"
        )
        bloque_cruzado = f"{titulo_b}\n\n" + "\n\n".join(partes_cruzado)
    else:
        bloque_cruzado = (
            "### B. Verificación Cruzada de Entregables\n"
            "- Estado: sin artefactos suficientes en modelo o disco para comprobación cruzada."
        )

    escenarios: List[str] = []
    for t_nom, col_fk, dest in he.get("fk_edges", [])[:8]:
        escenarios.append(
            f"- **[Integridad Referencial — `{t_nom}.{col_fk}` -> `{dest}`]:** Riesgo de registros huérfanos o fallo de orden al mutar `{t_nom}` respecto a `{dest}`. Mitigación: validar existencia previa de `{dest}` y aplicar política explícita de borrado."
        )
    uks_por_tabla: Dict[str, List[str]] = {}
    for t_nom, col_uk in he.get("uks", []):
        uks_por_tabla.setdefault(t_nom, []).append(col_uk)
    for t_nom, cols_uk in list(uks_por_tabla.items())[:5]:
        escenarios.append(
            f"- **[Unicidad Concurrente — `{t_nom}` ({', '.join(cols_uk)})]:** Colisión bajo concurrencia al insertar o actualizar valores duplicados en `{t_nom}`. Mitigación: mantener restricción única en persistencia y mapear el conflicto de forma explícita."
        )
    for t_nom, chk in he.get("checks", [])[:4]:
        escenarios.append(
            f"- **[Invariante de Columna — `{t_nom}`]:** Violación de restricción declarada (`{chk}`). Mitigación: validar precondición en aplicación y reforzar en esquema."
        )
    eps_escritura = [ep for ep in he.get("endpoints", []) if str(ep.get("metodo") or "").upper() in {"POST", "PUT", "PATCH", "DELETE"}]
    for ep in eps_escritura[:6]:
        t_dest = str(ep.get("tabla_destino") or "").strip()
        ref_t = f" sobre `{t_dest}`" if t_dest else ""
        escenarios.append(
            f"- **[Superficie de Mutación API — `{ep.get('metodo')} {ep.get('ruta')}`]:** Reintentos duplicados, entrada inválida o ejecución parcial{ref_t}. Mitigación: validar contrato de entrada y proteger la operación ante reintentos."
        )
    roles_noms = [str(r["rol"]) for r in he.get("roles", [])]
    if roles_noms:
        roles_txt = ", ".join(f"`{r}`" for r in roles_noms)
        escenarios.append(
            f"- **[Control de Acceso — Roles ({roles_txt})]:** Acceso no autorizado o escalada entre los roles declarados. Mitigación: verificar rol y permisos explícitos en cada ruta protegida."
        )
    for en_nom, ests in he.get("estados", [])[:4]:
        escenarios.append(
            f"- **[Ciclo de Estados — `{en_nom}`]:** Transición no válida fuera de `{' -> '.join(ests)}`. Mitigación: exigir guarda determinista de estado origen/destino antes de persistir."
        )

    comps_txt = ", ".join(componentes) if componentes else "No definido"
    if not escenarios:
        if componentes:
            escenarios.append(
                f"- **[Componentes Declarados ({comps_txt})]:** Sin tablas, FKs ni endpoints detallados en el modelo; análisis detallado pendiente de artefactos."
            )
        else:
            escenarios.append("- No definido en los artefactos del proyecto.")

    reglas_blindaje: List[str] = []
    for reg in he.get("reglas", []):
        etq = f"{reg['id']}: " if reg.get("id") else ""
        reglas_blindaje.append(f"- [Modelo] {etq}{reg['texto']}")
    for t_nom, col_fk, dest in he.get("fk_edges", [])[:6]:
        reglas_blindaje.append(f"- [Esquema FK] Toda operación sobre `{t_nom}.{col_fk}` exige existencia válida en `{dest}`.")
    for t_nom, cols_uk in list(uks_por_tabla.items())[:4]:
        reglas_blindaje.append(f"- [Esquema UK] Garantizar unicidad en `{t_nom}` ({', '.join(cols_uk)}).")
    if not reglas_blindaje:
        reglas_blindaje.append("- No definido: sin reglas de negocio ni restricciones declaradas en el modelo del proyecto.")

    n_tab = len(he.get("tablas", []))
    n_fk = len(he.get("fk_edges", []))
    n_ep = len(he.get("endpoints", []))
    n_rol = len(roles_noms)
    n_reg = len(he.get("reglas", []))
    n_fnt = len(he.get("fuentes", []))
    celda_integ = f"{n_tab} tabla(s), {n_fk} FK(s), {n_reg} regla(s)" if (n_tab or n_fk or n_reg) else "Pendiente de definición del modelo"
    celda_seg = f"{n_rol} rol(es) declarados, {n_ep} endpoint(s)" if (n_rol or n_ep) else "Sin roles ni endpoints declarados"
    celda_cont = f"{n_ep} endpoint(s) en `{nombre_stack}`" if n_ep else f"Sin endpoints declarados (`{nombre_stack}`)"
    celda_mant = f"{n_fnt} fuente(s) registradas bajo **{patron_key}**" if n_fnt else f"Sin fuentes registradas en disco (**{patron_key}**)"

    etiquetas_vectores = ", ".join(f"`{v}`" for v in vectores)

    bloque_practicas = ""
    if isinstance(modelo, dict) and modelo:
        from core.practicas_modelo import (
            evaluar_buenas_practicas_modelo,
            formatear_recomendaciones_practicas,
        )

        recs = evaluar_buenas_practicas_modelo(modelo)
        recs_lines = formatear_recomendaciones_practicas(recs)
        if recs_lines:
            bloque_practicas = (
                "\n### E. Recomendaciones Estructurales (Buenas Prácticas)\n"
                + "\n".join(recs_lines)
                + "\n"
            )

    bloque_narrativa = ""
    ejecutar_narrativa = (
        incluir_narrativa
        if incluir_narrativa is not None
        else ("PYTEST_CURRENT_TEST" not in os.environ)
    )
    if ejecutar_narrativa and isinstance(modelo, dict) and modelo:
        from core.narrativa_arquitectura import generar_escenarios_riesgo_narrativa

        carpeta_log_nar = (
            ruta_dir
            if ruta_dir and ruta_dir.exists() and not _es_carpeta_desktop_raiz(ruta_dir)
            else None
        )
        res_nar = generar_escenarios_riesgo_narrativa(
            nombre_proyecto.strip(),
            modelo,
            carpeta_log=carpeta_log_nar,
        )
        partes_nar: List[str] = list(res_nar.get("lineas_md") or [])
        rechazados_nar = res_nar.get("rechazados") or []
        if rechazados_nar:
            partes_nar.append(
                f"*(Verificador de narrativa: se rechazaron {len(rechazados_nar)} escenario(s) con citas inexistentes en el modelo.)*"
            )
        if partes_nar:
            bloque_narrativa = (
                "\n### F. Escenarios de Riesgo Narrativos ([PROPUESTA])\n"
                + "\n".join(partes_nar)
                + "\n"
            )

    return (
        f"## 10. Auditoría Adversarial Red Team y Matriz ATAM\n\n"
        f"- **Proyecto:** `{nombre_proyecto.strip()}`\n"
        f"- **Vectores Activos:** {etiquetas_vectores}\n"
        f"- **Componentes Declarados:** {comps_txt}\n\n"
        f"### A. Escenarios de Fallo y Mitigaciones\n\n"
        + "\n".join(escenarios)
        + "\n\n"
        f"{bloque_cruzado}\n\n"
        f"### C. Matriz ATAM (Comparativa Estructural)\n\n"
        f"| Atributo de Calidad | Opción Base | Opción Seleccionada (**{patron_key}**) | Alternativa Distribuida |\n"
        f"| :--- | :--- | :--- | :--- |\n"
        f"| **Concurrencia e Integridad** | No definido | {celda_integ} | No definido |\n"
        f"| **Seguridad y Aislamiento** | No definido | {celda_seg} | No definido |\n"
        f"| **Superficie de Contrato** | No definido | {celda_cont} | No definido |\n"
        f"| **Mantenibilidad** | No definido | {celda_mant} | No definido |\n\n"
        f"### D. Reglas de Blindaje\n"
        + "\n".join(reglas_blindaje)
        + "\n"
        + bloque_practicas
        + bloque_narrativa
    )


def _construir_matriz_regresion_qa(
    nombre_proyecto: str,
    lista_comp: List[str],
    nombre_stack: str,
    descripcion: str = "",
    modelo: Optional[Dict[str, Any]] = None,
) -> str:
    """Construye la matriz de pruebas de regresión clasificando cada componente según su peso y relaciones en Capa 2."""
    he = _recopilar_hechos_estructurales_modelo(modelo) if isinstance(modelo, dict) and modelo else None
    stack_lbl = nombre_stack.strip() if nombre_stack and "No definido" not in nombre_stack else ""
    filas: List[str] = []

    for comp in lista_comp:
        if he is None:
            filas.append(
                f"| **{comp}** | No clasificado | Pendiente de definición | Pruebas según contrato por definir | No definido en artefactos de modelo_proyecto.json |"
            )
            continue

        prof = _perfilar_componente_desde_modelo(comp, modelo, he)
        if not prof["respaldado"]:
            filas.append(
                f"| **{comp}** | No clasificado | Pendiente de definición | Pruebas según contrato por definir | No definido en artefactos de modelo_proyecto.json |"
            )
            continue

        es_critico = bool(
            prof["fks_salientes"]
            or prof["fks_entrantes"]
            or prof["endpoints_escritura"]
            or prof["checks"]
            or prof["estados"]
            or prof["reglas"]
        )
        evidencia: List[str] = []
        total_fks = len(prof["fks_salientes"]) + len(prof["fks_entrantes"])
        if total_fks:
            destinos_fk = ", ".join(f"{c}->{d}" for _, c, d in prof["fks_salientes"][:2])
            evidencia.append(f"{total_fks} FK(s)" + (f" ({destinos_fk})" if destinos_fk else ""))
        if prof["endpoints_escritura"]:
            rutas_w = ", ".join(f"{ep['metodo']} {ep['ruta']}" for ep in prof["endpoints_escritura"][:2])
            evidencia.append(f"{len(prof['endpoints_escritura'])} endpoint(s) mutación ({rutas_w})")
        elif prof["endpoints"]:
            rutas_r = ", ".join(f"{ep['metodo']} {ep['ruta']}" for ep in prof["endpoints"][:2])
            evidencia.append(f"{len(prof['endpoints'])} endpoint(s) lectura ({rutas_r})")
        if prof["checks"]:
            evidencia.append(f"{len(prof['checks'])} CHECK(s)")
        if prof["estados"]:
            evidencia.append(f"{len(prof['estados'])} ciclo(s) de estado")
        if prof["reglas"]:
            evidencia.append(f"{len(prof['reglas'])} regla(s) del modelo")
        if prof["uks"]:
            evidencia.append(f"{len(prof['uks'])} UK(s)")
        if not evidencia:
            evidencia.append(f"{len(prof['tablas']) or len(prof['entidades'])} entidad(es), {prof['total_columnas']} atributo(s)")

        if es_critico:
            riesgo = "Crítico (Integridad/Mutación)"
            regresion = "Sí — Obligatoria"
            alcance = f"Integración + Persistencia/Contrato ({stack_lbl})" if stack_lbl else "Integración + Persistencia/Contrato"
        else:
            riesgo = "Medio (Lectura/Estructura)"
            regresion = "Sí — Recomendada"
            alcance = f"Contrato / Unitaria ({stack_lbl})" if stack_lbl else "Contrato / Unitaria"

        filas.append(f"| **{comp}** | {riesgo} | {regresion} | {alcance} | {'; '.join(evidencia)} |")

    if not filas:
        filas.append("| No definido | - | - | - | Sin componentes declarados en el proyecto |")

    return (
        f"### 11.1 Matriz de Decisión de Pruebas de Regresión\n\n"
        f"| Proceso / Módulo de `{nombre_proyecto}` | Nivel de Riesgo | ¿Se Hace Prueba de Regresión? | Tipo de Prueba y Alcance | Justificación |\n"
        f"| :--- | :--- | :--- | :--- | :--- |\n"
        + "\n".join(filas)
        + "\n"
    )


def _perfilar_desarrolladores_github_y_asignar(
    lista_comp: List[str],
    nombre_stack: str,
    equipo_github: str = "",
    nombre_proy: str = "",
    modelo: Optional[Dict[str, Any]] = None,
) -> str:
    """Asigna componentes declarados exclusivamente a los desarrolladores indicados según complejidad del modelo."""
    usuarios_raw = [u.strip().lstrip("@") for u in re.split(r"[,;\n]+", equipo_github or "") if u.strip()]
    if not usuarios_raw:
        return (
            "### 11.2 Perfilado de Desarrolladores y Asignación de Módulos\n\n"
            "No definido: no se especificaron miembros del equipo para asignar módulos.\n"
        )

    try:
        from herramientas.github_service import _obtener_catalogo_repos_github
    except Exception:
        _obtener_catalogo_repos_github = None

    perfiles_detectados: List[Dict[str, Any]] = []
    for user in usuarios_raw[:8]:
        repos: List[Dict[str, Any]] = []
        if _obtener_catalogo_repos_github is not None:
            try:
                repos, _, _, err = _obtener_catalogo_repos_github(usuario=user, limite=40)
                if err:
                    repos = []
            except Exception:
                repos = []

        if repos:
            conteo_lenguajes: Dict[str, int] = {}
            nombres_destacados: List[str] = []
            for r in repos:
                lang = str(r.get("language") or "").strip()
                if lang:
                    conteo_lenguajes[lang] = conteo_lenguajes.get(lang, 0) + 1
                nombre_r = str(r.get("name") or "")
                if len(nombres_destacados) < 4 and nombre_r:
                    nombres_destacados.append(f"`{nombre_r}`")
            orden_langs = sorted(conteo_lenguajes.items(), key=lambda x: x[1], reverse=True)
            top_langs = ", ".join(f"{l} ({c})" for l, c in orden_langs[:4]) or "No definido"
            especialidad = ", ".join(l for l, _ in orden_langs[:2]) if orden_langs else "Por definir"
            ejemplos_str = ", ".join(nombres_destacados) if nombres_destacados else "Sin repositorios"
            perfiles_detectados.append({
                "handle": f"@{user}",
                "origen": f"GitHub ({len(repos)} repositorios: {ejemplos_str})",
                "lenguajes": top_langs,
                "especialidad": especialidad,
            })
        else:
            perfiles_detectados.append({
                "handle": f"@{user}",
                "origen": "Usuario especificado",
                "lenguajes": "No verificado",
                "especialidad": "Por definir",
            })

    filas_perfiles = [
        f"| **{p['handle']}** | {p['origen']} | {p['lenguajes']} | {p['especialidad']} |"
        for p in perfiles_detectados
    ]

    he = _recopilar_hechos_estructurales_modelo(modelo) if isinstance(modelo, dict) and modelo else None
    perfiles_comp = [
        _perfilar_componente_desde_modelo(comp, modelo, he) if he is not None else {"componente": comp, "respaldado": False, "complejidad": 0}
        for comp in lista_comp
    ]
    perfiles_ordenados = sorted(perfiles_comp, key=lambda p: p["complejidad"], reverse=True)

    filas_asignacion: List[str] = []
    for idx_comp, p_comp in enumerate(perfiles_ordenados):
        comp = p_comp["componente"]
        perfil_dev = perfiles_detectados[idx_comp % len(perfiles_detectados)]
        dev_asig = perfil_dev["handle"]
        slug_m = re.sub(r"[^a-zA-Z0-9]+", "-", comp.lower()).strip("-") or f"modulo-{idx_comp + 1}"
        if p_comp["respaldado"]:
            n_fk = len(p_comp["fks_salientes"]) + len(p_comp["fks_entrantes"])
            criterio = (
                f"Peso en modelo: {len(p_comp['tablas']) or len(p_comp['entidades'])} entidad(es), "
                f"{n_fk} FK(s), {len(p_comp['endpoints'])} endpoint(s); distribución balanceada"
            )
        else:
            criterio = "Componente declarado sin artefactos en modelo; distribución balanceada"
        filas_asignacion.append(
            f"| **{comp}** | **{dev_asig}** | {nombre_stack or 'No definido'} | `{slug_m}/` | {criterio} |"
        )
    if not filas_asignacion:
        filas_asignacion.append("| No definido | - | - | - | Sin módulos declarados para asignar |")

    return (
        f"### 11.2 Asignación de Módulos del Equipo\n\n"
        f"#### A. Miembros Declarados\n\n"
        f"| Desarrollador / Perfil | Fuente | Lenguajes Observados | Especialidad |\n"
        f"| :--- | :--- | :--- | :--- |\n"
        + "\n".join(filas_perfiles)
        + "\n\n"
        f"#### B. Asignación de Módulos\n\n"
        f"| Módulo / Componente | Responsable | Stack | Directorio Base | Criterio |\n"
        f"| :--- | :--- | :--- | :--- | :--- |\n"
        + "\n".join(filas_asignacion)
        + "\n"
    )


def _construir_seccion_qa_y_asignacion_equipo(
    nombre_proyecto: str,
    lista_comp: List[str],
    nombre_stack: str,
    descripcion: str = "",
    equipo_github: str = "",
    modelo: Optional[Dict[str, Any]] = None,
) -> str:
    """Construye la Sección 11 del Blueprint: Matriz QA y Asignación de Equipo derivadas desde Capa 2."""
    sec_qa = _construir_matriz_regresion_qa(nombre_proyecto, lista_comp, nombre_stack, descripcion, modelo=modelo)
    sec_devs = _perfilar_desarrolladores_github_y_asignar(lista_comp, nombre_stack, equipo_github, nombre_proyecto, modelo=modelo)
    return (
        f"\n---\n\n"
        f"## 11. Gobernanza QA y Asignación de Equipo\n\n"
        f"{sec_qa}\n"
        f"{sec_devs}\n"
    )


def _descubrir_componentes_desde_repo(carpeta: Optional[Path], nombre_proyecto: str = "") -> List[str]:
    """Inspecciona un repositorio local (services/, apps/, packages/, src/ o archivos fuente) para inferir sus módulos reales."""
    if not carpeta or not carpeta.exists() or not carpeta.is_dir():
        return []
    try:
        if carpeta.resolve() == (Path.home() / "Desktop").resolve():
            return []
    except Exception:
        pass
    encontrados: List[str] = []
    try:
        # 1. Revisar subcarpetas en services/, apps/, packages/, src/modules/
        for sub_dir, prefijo in (
            ("apps", "Frontend / App"),
            ("services", "Microservicio"),
            ("packages", "Paquete Compartido"),
            ("src/modules", "Módulo"),
        ):
            base = carpeta / sub_dir
            if base.exists() and base.is_dir():
                for child in sorted(base.iterdir()):
                    if child.is_dir() and not child.name.startswith("."):
                        encontrados.append(f"{prefijo}: {child.name}")
        # 2. Si no hay estructura de subcarpetas, descubrir módulos desde archivos de código fuente reales
        if not encontrados:
            exts_codigo = {".py", ".go", ".cs", ".java", ".php", ".ts", ".tsx", ".js", ".dart", ".kt", ".cpp", ".rs"}
            ignorados_dir = {"node_modules", ".git", ".venv", "venv", "dist", "build", "obj", "bin", "target", "__pycache__"}
            vistos_mod: set = set()
            for arch in sorted(carpeta.rglob("*")):
                if not arch.is_file() or arch.suffix.lower() not in exts_codigo:
                    continue
                if any(part in ignorados_dir for part in arch.parts):
                    continue
                nom_mod = arch.stem.strip()
                if nom_mod and nom_mod.lower() not in ("__init__", "index") and nom_mod.lower() not in vistos_mod:
                    vistos_mod.add(nom_mod.lower())
                    encontrados.append(nom_mod)
                    if len(encontrados) >= 8:
                        break
    except Exception:
        pass
    return encontrados

def planificar_qa_y_equipo_arquitectura(
    nombre_proyecto: str = "",
    componentes: str = "",
    equipo_github: str = "",
    stack: str = "auto",
    ruta_blueprint_md: str = "",
    ruta_proyecto: str = "",
    desarrolladores: str = "",
    ruta_destino: str = "",
    **kwargs: Any,
) -> str:
    """Nivel de riesgo: Nivel 1 (Reversible). Genera la Matriz de Pruebas de Regresión
    y la asignación de módulos para el equipo especificado, anexándolo opcionalmente al Blueprint .md."""
    equipo_github = equipo_github or desarrolladores or str(kwargs.get("usuarios", ""))
    ruta_ref = ruta_blueprint_md or ruta_destino or ruta_proyecto
    if (not nombre_proyecto or not nombre_proyecto.strip()) and ruta_ref:
        nombre_proyecto = Path(ruta_ref.strip()).stem.replace("Blueprint_", "")
    if not nombre_proyecto or not nombre_proyecto.strip():
        return "[ERROR] [INFORMACIÓN FALTANTE] No definido: debes indicar el nombre del proyecto."

    st_raw = (stack or "").strip()

    carpeta_repo: Optional[Path] = None
    try:
        from herramientas.sistema import _resolver_ruta
        if ruta_proyecto and ruta_proyecto.strip():
            p_proy = Path(_resolver_ruta(ruta_proyecto.strip()))
            if p_proy.exists() and p_proy.is_dir():
                carpeta_repo = p_proy
        elif ruta_ref and ruta_ref.strip():
            p_ref = Path(_resolver_ruta(ruta_ref.strip()))
            if p_ref.exists() and p_ref.is_dir():
                carpeta_repo = p_ref
            elif p_ref.parent.exists():
                carpeta_repo = p_ref.parent
    except Exception:
        pass

    from core.hechos_proyecto import extraer_hechos_proyecto
    from core.modelo_proyecto import (
        crear_modelo_vacio,
        obtener_modelo_para_generador,
        verificar_requisitos_generador,
    )

    es_desktop_raiz = _es_carpeta_desktop_raiz(carpeta_repo)
    hechos_qa: Dict[str, Any] = {}
    if carpeta_repo and carpeta_repo.exists() and carpeta_repo.is_dir() and not es_desktop_raiz:
        hechos_qa = extraer_hechos_proyecto(carpeta_repo, nombre_proyecto, stack_hint=st_raw)

    modelo_qa = (
        obtener_modelo_para_generador(carpeta_repo, nombre_proyecto=nombre_proyecto.strip(), stack_hint=st_raw)
        if carpeta_repo and not es_desktop_raiz
        else crear_modelo_vacio(nombre_proyecto.strip())
    )

    ok_req, _, msg_err = verificar_requisitos_generador(
        "qa_equipo",
        modelo=modelo_qa,
        argumentos={"nombre_proyecto": nombre_proyecto, "componentes": componentes},
        carpeta=carpeta_repo,
        hechos=hechos_qa,
    )
    if not ok_req:
        return msg_err

    stack_mod_qa = modelo_qa.get("stack") if isinstance(modelo_qa.get("stack"), dict) else {}
    if st_raw and st_raw.lower() != "auto" and not st_raw.lower().startswith("auto "):
        stack = st_raw
    elif stack_mod_qa.get("verificado"):
        stack = str(stack_mod_qa["verificado"])
    elif hechos_qa.get("stack_verificado"):
        stack = str(hechos_qa["stack_verificado"])
    else:
        stack = "No definido en los artefactos del proyecto"

    lista_comp = (
        _dividir_componentes_respetando_parentesis(componentes)
        or [str(c.get("nombre")) for c in (modelo_qa.get("componentes") or []) if isinstance(c, dict) and c.get("nombre")]
        or (_descubrir_componentes_desde_repo(carpeta_repo, nombre_proyecto) if not es_desktop_raiz else [])
        or [str(t.get("nombre")) for t in (modelo_qa.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
        or [str(e.get("nombre")) for e in (modelo_qa.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    )
    if not lista_comp:
        return "[ERROR] [INFORMACIÓN FALTANTE] No definido: no se encontraron componentes ni tablas en el modelo del proyecto para planificar QA y equipo."

    seccion = _construir_seccion_qa_y_asignacion_equipo(
        nombre_proyecto=nombre_proyecto.strip(),
        lista_comp=lista_comp,
        nombre_stack=stack,
        equipo_github=equipo_github,
        modelo=modelo_qa,
    )
    comp_extra_qa = _dividir_componentes_respetando_parentesis(componentes) + (
        _descubrir_componentes_desde_repo(carpeta_repo, nombre_proyecto) if carpeta_repo and not es_desktop_raiz else []
    )
    err_verif_qa = _verificar_y_bloquear_entrega(
        seccion,
        modelo_qa,
        extra_permitidos={"componentes": comp_extra_qa} if comp_extra_qa else None,
        generador="qa_equipo",
        nombre_proyecto=nombre_proyecto.strip(),
        carpeta_log=carpeta_repo if carpeta_repo and not es_desktop_raiz else None,
    )
    if err_verif_qa:
        return err_verif_qa
    archivos_qa_gen: List[str] = []
    msg_archivo = ""
    if ruta_ref and ruta_ref.strip():
        try:
            from herramientas.sistema import _resolver_ruta
            p_md = Path(_resolver_ruta(ruta_ref.strip()))
            if p_md.is_dir():
                p_md = p_md / f"Blueprint_{nombre_proyecto.strip().replace(' ', '_')}.md"
            if p_md.exists():
                actual = p_md.read_text(encoding="utf-8")
                # Reemplazar sección 11 si ya existe o anexar al final
                actual = re.sub(
                    r"\n---\n\n## 11\. Gobernanza QA.*?(?=\n---\n> ✅|\Z)",
                    "",
                    actual,
                    flags=re.DOTALL,
                )
                if "\n---\n> ✅" in actual:
                    partes = actual.rsplit("\n---\n> ✅", 1)
                    nuevo_doc = partes[0].rstrip() + "\n" + seccion + "\n---\n> ✅" + partes[1]
                else:
                    nuevo_doc = actual.rstrip() + "\n" + seccion
                p_md.write_text(nuevo_doc, encoding="utf-8")
                archivos_qa_gen.append(p_md.name)
                msg_archivo = f"\n- Blueprint actualizado en disco: {p_md}"
            else:
                # Si el Blueprint aún no existe, generarlo completo automáticamente con su Sección 11 incluida
                from herramientas.arquitectura import generar_blueprint_arquitectura
                generar_blueprint_arquitectura(
                    nombre_proyecto=nombre_proyecto.strip(),
                    componentes=", ".join(lista_comp),
                    ruta_destino=str(p_md.parent),
                    stack=stack,
                    subir_a_github=False,
                    equipo_github=equipo_github,
                )
                archivos_qa_gen.append(p_md.name)
                msg_archivo = f"\n- Blueprint completo creado en disco: {p_md}"
        except Exception as e:
            msg_archivo = f"\n- Aviso al actualizar archivo: {e}"

    _registrar_exito_generacion(
        carpeta_repo if carpeta_repo and not es_desktop_raiz else None,
        generador="qa_equipo",
        nombre_proyecto=nombre_proyecto.strip(),
        modelo=modelo_qa,
        documento=seccion,
        archivos_generados=archivos_qa_gen,
        stack_declarado=stack,
    )

    return (
        f"[OK] Matriz de Regresión QA y Asignación de Desarrolladores (GitHub) generada para '{nombre_proyecto.strip()}':{msg_archivo}\n"
        f"{seccion}"
    )
