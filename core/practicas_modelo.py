"""
core/practicas_modelo.py — Evaluador bajo demanda de buenas prácticas estructurales (`habilidades/*.json`).

Carga reglas declarativas desde `habilidades/*.json` únicamente cuando se invoca
explícitamente desde los generadores/auditores, evalúa condiciones estructurales puras
sobre `modelo_proyecto.json` (sin palabras clave de dominio) y emite salidas
etiquetadas `[RECOMENDACIÓN]` citando identificadores reales del modelo.
"""
import json
from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

_HABILIDADES_DIR_DEFAULT = Path(__file__).resolve().parent.parent / "habilidades"


def cargar_reglas_practicas(habilidades_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Carga bajo demanda las reglas de buenas prácticas desde `habilidades/*.json`."""
    directorio = Path(habilidades_dir) if habilidades_dir is not None else _HABILIDADES_DIR_DEFAULT
    if not directorio.exists() or not directorio.is_dir():
        return []

    reglas: List[Dict[str, Any]] = []
    for arch in sorted(directorio.glob("*.json"), key=lambda p: p.name.lower()):
        if arch.name.startswith("."):
            continue
        try:
            datos = json.loads(arch.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(datos, dict) or not isinstance(datos.get("reglas"), list):
            continue
        categoria = str(datos.get("categoria") or arch.stem).strip()
        for r in datos["reglas"]:
            if not isinstance(r, dict) or not r.get("id") or not r.get("condicion_estructural"):
                continue
            regla_norm = dict(r)
            regla_norm.setdefault("categoria", categoria)
            regla_norm["archivo_origen"] = arch.name
            reglas.append(regla_norm)
    return reglas


def _extraer_estructura_modelo(modelo: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Extrae listas estructurales neutras desde `modelo_proyecto.json` sin literales de dominio."""
    mod = modelo if isinstance(modelo, dict) else {}
    tablas = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    entidades = [e for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    endpoints = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    schemas = [s for s in (mod.get("schemas_api") or []) if isinstance(s, dict) and s.get("nombre")]
    roles = [r for r in (mod.get("roles_permisos") or []) if isinstance(r, dict) and r.get("rol")]

    fk_edges: List[Tuple[str, str, str]] = []
    fk_cascades: List[Tuple[str, str, str]] = []
    autorrefs: List[Tuple[str, str]] = []
    uks: List[Tuple[str, str]] = []
    tablas_sin_pk: List[str] = []
    estados: List[str] = []

    for tab in tablas:
        t_nom = str(tab["nombre"]).strip()
        cols = [c for c in (tab.get("columnas") or []) if isinstance(c, dict) and c.get("nombre")]
        tiene_pk = any(
            bool(c.get("pk")) or str(c.get("tag") or "").upper() == "PK"
            for c in cols
        )
        if cols and not tiene_pk:
            tablas_sin_pk.append(t_nom)

        fk_on_del = tab.get("fk_on_delete") if isinstance(tab.get("fk_on_delete"), dict) else {}
        fks_raw = tab.get("fks")
        pares_fk: List[Tuple[str, str, str]] = []
        if isinstance(fks_raw, dict):
            for c_fk, dest in fks_raw.items():
                if c_fk and dest:
                    pol = str(fk_on_del.get(str(c_fk).lower()) or fk_on_del.get(str(c_fk)) or "")
                    pares_fk.append((str(c_fk), str(dest), pol))
        elif isinstance(fks_raw, list):
            for fk in fks_raw:
                if isinstance(fk, dict) and fk.get("columna") and fk.get("tabla_destino"):
                    pares_fk.append((
                        str(fk["columna"]),
                        str(fk["tabla_destino"]),
                        str(fk.get("on_delete") or ""),
                    ))

        for c_fk, dest, pol in pares_fk:
            fk_edges.append((t_nom, c_fk, dest))
            if pol.strip().upper() == "CASCADE":
                fk_cascades.append((t_nom, c_fk, dest))
            if dest.strip().lower() == t_nom.lower():
                autorrefs.append((t_nom, c_fk))

        for c in cols:
            if str(c.get("tag") or "").upper() == "UK" or c.get("uk") is True:
                uks.append((t_nom, str(c["nombre"])))
            if str(c.get("on_delete") or "").strip().upper() == "CASCADE" and not any(
                x[0] == t_nom and x[1] == str(c["nombre"]) for x in fk_cascades
            ):
                dest_c = str(fks_raw.get(str(c["nombre"])) if isinstance(fks_raw, dict) else c.get("fk") or "")
                fk_cascades.append((t_nom, str(c["nombre"]), dest_c))

        for chk in tab.get("checks") or []:
            if re.search(r"\bIN\s*\(", str(chk), re.IGNORECASE):
                estados.append(t_nom)
                break

    for ent in entidades:
        if any(str(s).strip() for s in (ent.get("estados") or [])):
            e_nom = str(ent["nombre"]).strip()
            if e_nom not in estados:
                estados.append(e_nom)

    endpoints_mutantes = [
        f"{str(ep.get('metodo') or '').upper()} {ep.get('ruta')}"
        for ep in endpoints
        if str(ep.get("metodo") or "").upper() in {"POST", "PUT", "PATCH", "DELETE"}
    ]

    return {
        "fk_edges": fk_edges,
        "fk_cascades": fk_cascades,
        "autorrefs": autorrefs,
        "uks": uks,
        "tablas_sin_pk": tablas_sin_pk,
        "estados": estados,
        "endpoints_mutantes": endpoints_mutantes,
        "endpoints_todos": [f"{str(ep.get('metodo') or 'GET').upper()} {ep.get('ruta')}" for ep in endpoints],
        "roles": [str(r["rol"]).strip() for r in roles],
        "schemas": [str(s["nombre"]).strip() for s in schemas],
    }


def _cond_tablas_con_fk(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    fks = he["fk_edges"]
    return [f"`{t}.{c}` -> `{d}`" for t, c, d in fks[:4]] if len(fks) >= minimo else []


def _cond_fk_con_cascade(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    cas = he["fk_cascades"]
    return [f"`{t}.{c}` (`ON DELETE CASCADE`)" for t, c, _ in cas[:4]] if len(cas) >= minimo else []


def _cond_tablas_con_uk(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    uks = he["uks"]
    return [f"`{t}.{c}`" for t, c in uks[:4]] if len(uks) >= minimo else []


def _cond_entidades_con_estados(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    ests = he["estados"]
    return [f"`{e}`" for e in ests[:4]] if len(ests) >= minimo else []


def _cond_autorreferencias_fk(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    refs = he["autorrefs"]
    return [f"`{t}.{c}`" for t, c in refs[:4]] if len(refs) >= minimo else []


def _cond_tablas_sin_pk(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    sin_pk = he["tablas_sin_pk"]
    return [f"`{t}`" for t in sin_pk[:4]] if len(sin_pk) >= minimo else []


def _cond_endpoints_mutantes(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    eps = he["endpoints_mutantes"]
    return [f"`{e}`" for e in eps[:4]] if len(eps) >= minimo else []


def _cond_superficie_sin_roles(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    if len(he["endpoints_mutantes"]) >= minimo and not he["roles"]:
        return [f"`{e}`" for e in he["endpoints_mutantes"][:4]]
    return []


def _cond_endpoints_y_roles(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    if len(he["endpoints_todos"]) >= minimo and len(he["roles"]) >= 1:
        muestra = [f"`{r}`" for r in he["roles"][:3]] + [f"`{e}`" for e in he["endpoints_todos"][:2]]
        return muestra
    return []


def _cond_esquemas_api_presentes(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 1)
    scs = he["schemas"]
    return [f"`{s}`" for s in scs[:4]] if len(scs) >= minimo else []


def _cond_complejidad_fk_alta(he: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    minimo = int(cfg.get("minimo") or 3)
    fks = he["fk_edges"]
    return [f"`{t}.{c}` -> `{d}`" for t, c, d in fks[:4]] if len(fks) >= minimo else []


_EVALUADORES_CONDICION: Dict[str, Callable[[Dict[str, Any], Dict[str, Any]], List[str]]] = {
    "tablas_con_fk": _cond_tablas_con_fk,
    "fk_con_cascade": _cond_fk_con_cascade,
    "tablas_con_uk": _cond_tablas_con_uk,
    "entidades_con_estados": _cond_entidades_con_estados,
    "autorreferencias_fk": _cond_autorreferencias_fk,
    "tablas_sin_pk": _cond_tablas_sin_pk,
    "endpoints_mutantes": _cond_endpoints_mutantes,
    "superficie_sin_roles": _cond_superficie_sin_roles,
    "endpoints_y_roles": _cond_endpoints_y_roles,
    "esquemas_api_presentes": _cond_esquemas_api_presentes,
    "complejidad_fk_alta": _cond_complejidad_fk_alta,
}


def evaluar_buenas_practicas_modelo(
    modelo: Optional[Dict[str, Any]],
    *,
    habilidades_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Carga bajo demanda `habilidades/*.json` y evalúa cada regla contra la estructura
    del modelo del proyecto. Retorna solo las reglas aplicables con su evidencia exacta.
    """
    hechos = _extraer_estructura_modelo(modelo)
    reglas = cargar_reglas_practicas(habilidades_dir=habilidades_dir)
    aplicables: List[Dict[str, Any]] = []

    for regla in reglas:
        cond = regla.get("condicion_estructural")
        if not isinstance(cond, dict):
            continue
        tipo_c = str(cond.get("tipo") or "").strip()
        fn_eval = _EVALUADORES_CONDICION.get(tipo_c)
        if fn_eval is None:
            continue
        evidencias = fn_eval(hechos, cond)
        if not evidencias:
            continue
        aplicables.append({
            "id": str(regla["id"]),
            "titulo": str(regla.get("titulo") or regla["id"]),
            "categoria": str(regla.get("categoria") or "general"),
            "archivo_origen": str(regla.get("archivo_origen") or ""),
            "etiqueta": "[RECOMENDACIÓN]",
            "evidencias": evidencias,
            "recomendacion": str(regla.get("recomendacion") or "").strip(),
        })
    return aplicables


def formatear_recomendaciones_practicas(recomendaciones: List[Dict[str, Any]]) -> List[str]:
    """Formatea cada recomendación evaluada con la etiqueta obligatoria `[RECOMENDACIÓN]`."""
    lineas: List[str] = []
    for rec in recomendaciones:
        ev_txt = ", ".join(rec.get("evidencias") or [])
        lineas.append(
            f"- [RECOMENDACIÓN] [**{rec['id']} — {rec['titulo']}**]: "
            f"{rec['recomendacion']} *(Aplica en: {ev_txt}; fuente: `{rec['archivo_origen']}`)*"
        )
    return lineas
