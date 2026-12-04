"""
core/narrativa_arquitectura.py — Capa de Narrativa Verificada (`[PROPUESTA]`).

Invoca al modelo de IA para redactar escenarios adversariales de riesgo citando
únicamente identificadores reales presentes en `modelo_proyecto.json`, valida cada
escenario con el verificador determinista de citas (`verificar_narrativa_riesgos`),
rechaza escenarios con citas inexistentes y etiqueta toda salida aprobada `[PROPUESTA]`.
"""
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional

from core.verificador_documentos import (
    registrar_generacion_jsonl,
    verificar_escenario_narrativo,
    verificar_narrativa_riesgos,
)


def construir_contexto_narrativa_modelo(
    nombre_proyecto: str,
    modelo: Optional[Dict[str, Any]],
) -> str:
    """Construye un resumen estrictamente factual de los identificadores reales de `modelo_proyecto.json`."""
    mod = modelo if isinstance(modelo, dict) else {}
    lineas: List[str] = [f"Proyecto: {nombre_proyecto.strip() or mod.get('nombre_proyecto') or 'Proyecto'}"]

    tablas = [t for t in (mod.get("tablas") or []) if isinstance(t, dict) and t.get("nombre")]
    if tablas:
        lineas.append("Tablas y columnas declaradas:")
        for tab in tablas[:15]:
            cols_txt = ", ".join(
                f"{c.get('nombre')} ({c.get('tipo', '')} {c.get('tag', '')})".strip()
                for c in (tab.get("columnas") or [])[:16]
                if isinstance(c, dict) and c.get("nombre")
            )
            fks_raw = tab.get("fks")
            fks_txt = ""
            if isinstance(fks_raw, dict) and fks_raw:
                fks_txt = " | FKs: " + ", ".join(f"{k}->{v}" for k, v in fks_raw.items())
            elif isinstance(fks_raw, list) and fks_raw:
                fks_txt = " | FKs: " + ", ".join(
                    f"{fk.get('columna')}->{fk.get('tabla_destino')}"
                    for fk in fks_raw
                    if isinstance(fk, dict)
                )
            lineas.append(f"- `{tab['nombre']}`: {cols_txt}{fks_txt}")

    entidades = [e for e in (mod.get("entidades") or []) if isinstance(e, dict) and e.get("nombre")]
    if entidades and not tablas:
        lineas.append("Entidades declaradas:")
        for ent in entidades[:15]:
            attrs = ", ".join(str(a) for a in (ent.get("atributos") or [])[:12])
            ests = ", ".join(str(s) for s in (ent.get("estados") or [])[:8])
            lineas.append(f"- `{ent['nombre']}`: atributos=[{attrs}] estados=[{ests}]")

    endpoints = [ep for ep in (mod.get("endpoints") or []) if isinstance(ep, dict) and ep.get("ruta")]
    if endpoints:
        lineas.append("Endpoints declarados:")
        for ep in endpoints[:20]:
            lineas.append(f"- `{str(ep.get('metodo') or 'GET').upper()} {ep['ruta']}`")

    roles = [str(r.get("rol")) for r in (mod.get("roles_permisos") or []) if isinstance(r, dict) and r.get("rol")]
    if roles:
        lineas.append("Roles declarados: " + ", ".join(f"`{r}`" for r in roles[:12]))

    reglas = [str(r).strip() for r in (mod.get("reglas_negocio") or []) if str(r).strip()]
    if reglas:
        lineas.append("Reglas declaradas:")
        for reg in reglas[:12]:
            lineas.append(f"- {reg}")

    return "\n".join(lineas)


_RE_MONOLOGO_BORRADOR = re.compile(
    r"\b(?:is that inventing|it's proposing|let's check|need facts|could mention|avoid specifying|wait\s+endpoints?|actually\s+\w+\s+has)\b"
    r"|(?:\?\s*(?:Fine|Good|Yes|No)\b)"
    r"|(?:\.\s*(?:Fine|Good)\.\s*$)",
    re.IGNORECASE,
)


def _es_borrador_monologo_interno(texto: str) -> bool:
    """Detecta fugas de razonamiento interno / borrador en inglés crudo dentro de un escenario narrativo."""
    if not texto or not texto.strip():
        return True
    if _RE_MONOLOGO_BORRADOR.search(texto):
        return True
    return False


def parsear_escenarios_narrativa(texto_llm: str) -> List[str]:
    """Extrae la lista de escenarios de riesgo desde salida JSON o Markdown devuelta por el LLM."""
    raw = str(texto_llm or "").strip()
    if not raw:
        return []

    bloque_js = raw
    m_js = re.search(r"```json\s*\r?\n(.*?)```", raw, re.DOTALL | re.IGNORECASE)
    if m_js:
        bloque_js = m_js.group(1).strip()

    if bloque_js.startswith("[") or bloque_js.startswith("{"):
        try:
            obj = json.loads(bloque_js)
            items = obj.get("escenarios") if isinstance(obj, dict) else obj
            if isinstance(items, list):
                out: List[str] = []
                for it in items:
                    if isinstance(it, str) and it.strip() and not _es_borrador_monologo_interno(it):
                        out.append(it.strip())
                    elif isinstance(it, dict):
                        tit = str(it.get("titulo") or it.get("riesgo") or "").strip()
                        desc = str(it.get("descripcion") or it.get("escenario") or "").strip()
                        mit = str(it.get("mitigacion") or "").strip()
                        partes = [p for p in (tit, desc, f"Mitigación: {mit}" if mit else "") if p]
                        unido_it = " — ".join(partes[:2]) + (f". {partes[2]}" if len(partes) > 2 else "")
                        if partes and not _es_borrador_monologo_interno(unido_it):
                            out.append(unido_it)
                if out:
                    return out
        except Exception:
            pass

    escenarios: List[str] = []
    for linea in raw.splitlines():
        st = linea.strip()
        if not st or st.startswith("#") or st.startswith("```"):
            continue
        m_item = re.match(r"^(?:\d+[\.\)]|\-|\*)\s+(.+)$", st)
        cand = m_item.group(1).strip() if m_item else (st if "[PROPUESTA]" in st.upper() else "")
        if cand and not _es_borrador_monologo_interno(cand):
            escenarios.append(cand)
    return escenarios


def etiquetar_escenario_propuesta(escenario: str) -> str:
    """Garantiza que todo escenario narrativo aprobado salga etiquetado con `[PROPUESTA]`."""
    limpio = re.sub(r"^(?:[-*]\s*)?(?:\[PROPUESTA\]\s*)+", "", str(escenario or "").strip(), flags=re.IGNORECASE)
    return f"- [PROPUESTA] {limpio}"


def generar_escenarios_riesgo_narrativa(
    nombre_proyecto: str,
    modelo: Optional[Dict[str, Any]],
    *,
    carpeta_log: Optional[Path] = None,
    extra_permitidos: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Invoca al modelo de IA para redactar escenarios de riesgo citando identificadores del modelo,
    filtra mediante el verificador determinista (rechazando citas inexistentes) y devuelve los
    escenarios aprobados etiquetados `[PROPUESTA]`.
    """
    mod = modelo if isinstance(modelo, dict) else {}
    if not any(mod.get(k) for k in ("tablas", "entidades", "endpoints")):
        return {
            "estado": "omitido",
            "aprobados": [],
            "rechazados": [],
            "errores": [],
            "lineas_md": [],
            "modelo_usado": "",
        }

    contexto_modelo = construir_contexto_narrativa_modelo(nombre_proyecto, mod)
    prompt_sistema = (
        "Eres una Principal Software Architect redactando entre 2 y 4 escenarios adversariales de riesgo "
        "derivados EXCLUSIVAMENTE del modelo provisto.\n"
        "Reglas estrictas:\n"
        "1. Redacta SIEMPRE en español técnico limpio, ejecutivo y definitivo (máximo 2 oraciones por viñeta). "
        "PROHIBIDO escribir en inglés o incluir notas de borrador, preguntas de duda o monólogo interno.\n"
        "2. Cita explícitamente los identificadores exactos del modelo entre backticks (por ejemplo `tabla`, `tabla.columna`, `METODO /ruta` o `rol`).\n"
        "3. PROHIBIDO inventar tablas, columnas, rutas HTTP, roles o tecnologías que no aparezcan en el modelo.\n"
        "4. Devuelve cada escenario como una viñeta iniciando con `- [PROPUESTA] ` seguida del riesgo concreto y su mitigación."
    )
    prompt_usuario = (
        f"Analiza únicamente los hechos de este modelo y redacta escenarios de riesgo trazables:\n\n{contexto_modelo}"
    )

    from core.motor_llm import razonar_con_ia

    res_llm = razonar_con_ia(prompt_sistema, prompt_usuario, max_tokens=1200)
    modelo_usado = str(res_llm.get("modelo_usado") or "")
    conclusion = str(res_llm.get("conclusion") or "").strip()

    if not conclusion or (
        modelo_usado == "determinista-local"
        and "evaluación completada con motor estático local" in conclusion.lower()
    ):
        return {
            "estado": "sin_motor_llm",
            "aprobados": [],
            "rechazados": [],
            "errores": [],
            "lineas_md": [],
            "modelo_usado": modelo_usado,
        }

    candidatos = parsear_escenarios_narrativa(conclusion)
    verif = verificar_narrativa_riesgos(
        candidatos,
        mod,
        nombre_proyecto=nombre_proyecto,
        carpeta_log=carpeta_log,
        extra_permitidos=extra_permitidos,
    )
    lineas_md = [etiquetar_escenario_propuesta(e) for e in verif["aprobados"]]

    if verif["rechazados"] and not verif["aprobados"]:
        estado = "rechazado"
    elif verif["rechazados"]:
        estado = "parcial_rechazado"
    elif lineas_md:
        estado = "aprobado"
    else:
        estado = "vacio"

    return {
        "estado": estado,
        "aprobados": verif["aprobados"],
        "rechazados": verif["rechazados"],
        "errores": verif["errores"],
        "lineas_md": lineas_md,
        "modelo_usado": modelo_usado,
    }


_MENSAJE_SIN_CITAS = "El escenario narrativo no cita ningún identificador verificable del modelo."


def filtrar_dictamen_arquitectura_profunda(
    texto_llm: str,
    modelo: Optional[Dict[str, Any]],
    *,
    nombre_proyecto: str = "",
    extra_permitidos: Optional[Dict[str, Any]] = None,
    carpeta_log: Optional[Path] = None,
    fallback_determinista: str = "",
) -> Dict[str, Any]:
    """
    Filtra determinísticamente la salida de `razonar_arquitectura_profunda`:
    - En la sección de evidencia actual (Sección 1) y en cualquier línea sin etiqueta `[PROPUESTA]`,
      descarta toda línea que cite tablas, pares `tabla.columna`, rutas `/...` o identificadores
      técnicos ausentes de `modelo_proyecto.json` y de la telemetría real del disco (`extra_permitidos`).
    - Permite proponer elementos nuevos únicamente cuando la línea lleva la marca explícita `[PROPUESTA]`
      fuera de la sección de evidencia factual.
    - Si tras podar invenciones el dictamen queda sin contenido útil, cae al `fallback_determinista`.
    """
    raw = str(texto_llm or "").strip()
    if not raw:
        return {
            "texto": fallback_determinista,
            "lineas_podadas": [],
            "errores": [],
            "uso_fallback": bool(fallback_determinista),
        }

    mod = modelo if isinstance(modelo, dict) else {}
    en_seccion_evidencia = False
    lineas_aprobadas: List[str] = []
    lineas_podadas: List[str] = []
    errores_detectados: List[str] = []
    lineas_sustantivas = 0

    for linea in raw.splitlines():
        st = linea.strip()
        if not st:
            lineas_aprobadas.append(linea)
            continue

        # Actualizar sección activa si inicia un bloque numerado 1..4
        if re.match(r"^(?:#{1,4}\s*)?1[\.\)\s]+", st):
            en_seccion_evidencia = True
        elif re.match(r"^(?:#{1,4}\s*)?[234][\.\)\s]+", st):
            en_seccion_evidencia = False

        # Encabezados puros (sin contenido inline tras dos puntos) se conservan directamente
        es_encabezado_puro = st.startswith("#") or bool(
            re.match(
                r"^[1234][\.\)]\s*(?:evidencia[\w\s/()-]*|matriz[\w\s/()-]*|pase[\w\s/()-]*|dictamen[\w\s/()-]*):?\s*$",
                st,
                flags=re.IGNORECASE,
            )
        )
        if es_encabezado_puro:
            lineas_aprobadas.append(linea)
            continue

        es_propuesta = "[PROPUESTA]" in st.upper()
        if es_propuesta and not en_seccion_evidencia:
            lineas_aprobadas.append(linea)
            lineas_sustantivas += 1
            continue

        _, errs, _ = verificar_escenario_narrativo(
            st,
            mod,
            extra_permitidos=extra_permitidos,
        )
        errs_reales = [e for e in errs if e != _MENSAJE_SIN_CITAS]
        if errs_reales:
            lineas_podadas.append(st)
            errores_detectados.extend(errs_reales)
            continue

        lineas_aprobadas.append(linea)
        lineas_sustantivas += 1

    errores_unicos = list(dict.fromkeys(errores_detectados))
    if errores_unicos and carpeta_log is not None:
        registrar_generacion_jsonl(
            carpeta_log,
            generador="razonar_arquitectura_profunda",
            nombre_proyecto=nombre_proyecto,
            estado="bloqueado" if lineas_sustantivas == 0 else "parcial_rechazado",
            archivos_generados=[],
            modelo=mod,
            errores=errores_unicos,
        )

    if lineas_sustantivas == 0:
        return {
            "texto": fallback_determinista,
            "lineas_podadas": lineas_podadas,
            "errores": errores_unicos,
            "uso_fallback": True,
        }

    texto_limpio = re.sub(r"\n{3,}", "\n\n", "\n".join(lineas_aprobadas)).strip()
    return {
        "texto": texto_limpio,
        "lineas_podadas": lineas_podadas,
        "errores": errores_unicos,
        "uso_fallback": False,
    }
