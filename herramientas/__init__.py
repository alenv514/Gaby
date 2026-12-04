# =============================================================================
# herramientas/__init__.py  -  Registro exclusivo de herramientas de Gaby Arquitecta
# =============================================================================

from typing import Dict, Any, List, Optional, Iterable

# ── Módulos de Ingeniería, Arquitectura y Entorno Técnico ────────────────────
from .sistema           import TOOLS_MAP as sistema_map,         DEFINICION_HERRAMIENTAS as sistema_schemas
from .web               import TOOLS_MAP as web_map,             DEFINICION_HERRAMIENTAS as web_schemas
from .tiempo            import TOOLS_MAP as tiempo_map,          DEFINICION_HERRAMIENTAS as tiempo_schemas
from .documentos        import TOOLS_MAP as documentos_map,      DEFINICION_HERRAMIENTAS as documentos_schemas
from .memoria           import TOOLS_MAP as memoria_map,         DEFINICION_HERRAMIENTAS as memoria_schemas
from .shell_persistente import TOOLS_MAP as shell_map,           DEFINICION_HERRAMIENTAS as shell_schemas
from .network_monitor   import TOOLS_MAP as network_map,         DEFINICION_HERRAMIENTAS as network_schemas
from .vision            import TOOLS_MAP as vision_map,          DEFINICION_HERRAMIENTAS as vision_schemas
from .hardware_monitor  import TOOLS_MAP as hardware_map,        DEFINICION_HERRAMIENTAS as hardware_schemas
from .arquitectura      import TOOLS_MAP as arquitectura_map,    DEFINICION_HERRAMIENTAS as arquitectura_schemas
from .modelador_datos   import TOOLS_MAP as modelador_map,       DEFINICION_HERRAMIENTAS as modelador_schemas
from .diseno_api        import TOOLS_MAP as api_map,             DEFINICION_HERRAMIENTAS as api_schemas
from .revisor_codigo    import TOOLS_MAP as revisor_map,         DEFINICION_HERRAMIENTAS as revisor_schemas
from .github_service    import TOOLS_MAP as github_map,          DEFINICION_HERRAMIENTAS as github_schemas
from .habilidades       import TOOLS_MAP as habilidades_map,     DEFINICION_HERRAMIENTAS as habilidades_schemas
from .subagentes        import TOOLS_MAP as subagentes_map,      DEFINICION_HERRAMIENTAS as subagentes_schemas

try:
    from .file_watcher  import TOOLS_MAP as watcher_map,         DEFINICION_HERRAMIENTAS as watcher_schemas
    _WATCHER_ACTIVO = True
except ImportError:
    watcher_map = {}
    watcher_schemas = []
    _WATCHER_ACTIVO = False


def _filtrar_schemas(schemas: List[Dict[str, Any]], nombres: set) -> List[Dict[str, Any]]:
    return [s for s in schemas if s.get("function", {}).get("name") in nombres]


# ── Mapa de ejecución unificado (solo herramientas técnicas/arquitectónicas) ──
HERRAMIENTAS_MAP: Dict[str, Any] = {
    **sistema_map,
    **web_map,
    **tiempo_map,
    **documentos_map,
    **memoria_map,
    **shell_map,
    **network_map,
    **watcher_map,
    **vision_map,
    **hardware_map,
    **arquitectura_map,
    **modelador_map,
    **api_map,
    **revisor_map,
    **github_map,
    **habilidades_map,
    **subagentes_map,
}

# Deduplicar DEFINICION_HERRAMIENTAS preservando orden
_CANDIDATAS_TODAS: List[Dict[str, Any]] = (
    sistema_schemas +
    web_schemas +
    tiempo_schemas +
    documentos_schemas +
    memoria_schemas +
    shell_schemas +
    network_schemas +
    watcher_schemas +
    vision_schemas +
    hardware_schemas +
    arquitectura_schemas +
    modelador_schemas +
    api_schemas +
    revisor_schemas +
    github_schemas +
    habilidades_schemas +
    subagentes_schemas
)

DEFINICION_HERRAMIENTAS: List[Dict[str, Any]] = []
_vistos_global = set()
for _sc in _CANDIDATAS_TODAS:
    _nom = _sc.get("function", {}).get("name")
    if _nom and _nom not in _vistos_global and _nom in HERRAMIENTAS_MAP:
        _vistos_global.add(_nom)
        DEFINICION_HERRAMIENTAS.append(_sc)

# ── Enrutador Dinámico de Herramientas por Contexto ──────────────────────────
_CORE_NAMES = {
    "buscar_conversaciones_pasadas", "obtener_hora_fecha", "estado_sistema",
    "guardar_habilidad", "leer_habilidad", "listar_habilidades", "delegar_subtareas",
}
HERRAMIENTAS_CORE_SCHEMAS: List[Dict[str, Any]] = _filtrar_schemas(
    memoria_schemas + tiempo_schemas + sistema_schemas + habilidades_schemas + subagentes_schemas,
    _CORE_NAMES,
)

_DEV_FS_NAMES = {
    "leer_archivo", "modificar_archivo", "deshacer_cambio_archivo", "escribir_archivo", "listar_carpeta",
    "buscar_archivos", "buscar_texto_en_archivos", "obtener_arbol_directorios",
    "ejecutar_powershell", "ejecutar_comando_sistema",
}
_DEV_FS_SCHEMAS = _filtrar_schemas(sistema_schemas, _DEV_FS_NAMES)

MAPA_SCHEMAS_POR_CAPSULA: Dict[str, List[Dict[str, Any]]] = {
    "arquitecta_dev": (
        arquitectura_schemas +
        modelador_schemas +
        api_schemas +
        revisor_schemas +
        github_schemas +
        _DEV_FS_SCHEMAS +
        vision_schemas
    ),
    "sistema": (
        sistema_schemas +
        shell_schemas +
        watcher_schemas +
        hardware_schemas +
        network_schemas +
        vision_schemas
    ),
    "docs_web": (
        web_schemas +
        documentos_schemas +
        _filtrar_schemas(sistema_schemas, {"leer_archivo", "escribir_archivo", "abrir_archivo"})
    ),
}

# En Gaby Arquitecta, el modo base (sin cápsula extra) mantiene el núcleo técnico y las tools principales de arquitectura
HERRAMIENTAS_COTIDIANAS_SCHEMAS: List[Dict[str, Any]] = (
    HERRAMIENTAS_CORE_SCHEMAS +
    MAPA_SCHEMAS_POR_CAPSULA["arquitecta_dev"]
)


def obtener_definicion_herramientas(capsulas: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """Devuelve la lista de esquemas de herramientas filtrada según las cápsulas activas."""
    if capsulas is None:
        return DEFINICION_HERRAMIENTAS

    capsulas_set = set(capsulas)
    if not capsulas_set:
        candidatas = list(HERRAMIENTAS_COTIDIANAS_SCHEMAS)
    else:
        candidatas = list(HERRAMIENTAS_CORE_SCHEMAS)
        for c in capsulas_set:
            if c in MAPA_SCHEMAS_POR_CAPSULA:
                candidatas.extend(MAPA_SCHEMAS_POR_CAPSULA[c])

    vistos = set()
    resultado = []
    for s in candidatas:
        nombre = s.get("function", {}).get("name")
        if nombre and nombre not in vistos and nombre in HERRAMIENTAS_MAP:
            vistos.add(nombre)
            resultado.append(s)
    return resultado


def obtener_mapa_herramientas(capsulas: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Retorna el mapa ejecutor completo de Gaby Arquitecta."""
    return HERRAMIENTAS_MAP


COMANDOS_CRITICOS: List[str] = [
    "rm ", "del ", "format", "drop", "shutdown", "mkfs", "registry", "attrib"
]
