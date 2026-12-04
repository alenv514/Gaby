# =============================================================================
# core/agente.py  -  Clase Principal GabyAgent (Orquestador ReAct)
# =============================================================================
import sys
import os
import re
import json
import threading
from typing import List, Dict, Any, Optional

from config_manager import config
from herramientas import HERRAMIENTAS_MAP, DEFINICION_HERRAMIENTAS, COMANDOS_CRITICOS, obtener_definicion_herramientas, obtener_mapa_herramientas
from core.prompts import _GABY_SYSTEM_PROMPT, obtener_system_prompt_completo, detectar_capsulas
from core.historial import (
    _sanear_secuencia_mensajes,
    _truncar_resultado,
    _truncar_resultado_con_spill,
    guardar_historial,
    cargar_historial,
    recortar_historial,
    limpiar_historial_disco,
)
from core.motor_llm import (
    MODEL_NAME,
    chat_con_ia,
    verificar_conexion_llm,
    get_usar_deepseek,
)
from core.vision_servicio import analizar_vision_multimodal
from core.verificador import (
    podar_oraciones_no_respaldadas,
    registrar_turno_jsonl,
    verificar_respuesta_contra_evidencia,
)

_CEREBRO_MOD_REF: Any = None


def registrar_modulo_cerebro(mod: Any) -> None:
    """Registra la referencia al módulo cerebro para soportar parches en tests."""
    global _CEREBRO_MOD_REF
    _CEREBRO_MOD_REF = mod


def _obtener_modulo_cerebro() -> Any:
    return sys.modules.get("cerebro") or _CEREBRO_MOD_REF


def _decir_default(msg: str) -> None:
    print(f"\n Gaby > {msg}")


def _ui_mensaje_default(role: str, texto: str) -> None:
    try:
        from ui.server import emitir_mensaje
        emitir_mensaje(role, texto)
    except Exception:
        pass


def _ui_estado_default(estado: str) -> None:
    try:
        from ui.server import emitir_estado
        emitir_estado(estado)
    except Exception:
        pass


def _ui_progreso_default(detalle: str, fase: str = "pensando") -> None:
    try:
        from ui.server import emitir_progreso
        emitir_progreso(detalle, fase)
    except Exception:
        pass


_real_chat_con_ia = chat_con_ia


def _invocar_chat_con_ia(**kwargs: Any) -> Dict[str, Any]:
    """Invoca chat_con_ia respetando parches en core.agente o cerebro durante tests."""
    if chat_con_ia is not _real_chat_con_ia:
        return chat_con_ia(**kwargs)
    mod_agente = sys.modules.get("core.agente")
    if mod_agente is not None and hasattr(mod_agente, "chat_con_ia") and mod_agente.chat_con_ia is not _real_chat_con_ia:
        return mod_agente.chat_con_ia(**kwargs)
    mod_cerebro = _obtener_modulo_cerebro()
    if mod_cerebro is not None and hasattr(mod_cerebro, "chat_con_ia") and mod_cerebro.chat_con_ia is not _real_chat_con_ia:
        return mod_cerebro.chat_con_ia(**kwargs)
    return _real_chat_con_ia(**kwargs)


class GabyAgent:
    """Agente autónomo conversacional y ejecutor de herramientas para Gaby."""

    def __init__(self, model: str = MODEL_NAME):
        self.model = model
        self.messages: List[Dict[str, Any]] = []
        self._capsulas_activas: Dict[str, int] = {}
        self._rechazos_seguridad_consecutivos: int = 0
        self._evidencia_turno: List[Dict[str, Any]] = []
        self._resultados_turno: List[Dict[str, Any]] = self._evidencia_turno
        self._afirmaciones_marcadas_turno: List[str] = []
        self._voz_turno_activo: bool = True
        self._lock = threading.RLock()
        self._max_turns: int = config["MAX_HISTORY_TURNS"]
        self._verificar_conexion()
        self._cargar_historial()
        # Inyectar el system prompt de Gaby como primer mensaje SIEMPRE
        self._inyectar_system_prompt()

    def _obtener_lock(self) -> threading.RLock:
        lock = getattr(self, "_lock", None)
        if lock is None:
            lock = threading.RLock()
            self._lock = lock
        return lock

    # ------------------------------------------------------------------
    # COMUNICACIÓN Y UI (Soporta parches de tests en cerebro._decir)
    # ------------------------------------------------------------------
    def _voz_habilitada_en_ui(self) -> bool:
        if not getattr(self, "_voz_turno_activo", True):
            return False
        cerebro_mod = _obtener_modulo_cerebro()
        if cerebro_mod and hasattr(cerebro_mod, "MODULO_VOZ_ACTIVO"):
            if not bool(getattr(cerebro_mod, "MODULO_VOZ_ACTIVO")):
                return False
        try:
            from ui.server import esta_voz_activa
            return bool(esta_voz_activa())
        except Exception:
            return True

    def _emitir_voz(self, msg: str) -> None:
        if not getattr(self, "_voz_turno_activo", True):
            print(f"\n Gaby > {msg}")
            return
        cerebro_mod = _obtener_modulo_cerebro()
        if cerebro_mod and hasattr(cerebro_mod, "_decir"):
            cerebro_mod._decir(msg)
        else:
            _decir_default(msg)

    def _emitir_ui_mensaje(self, role: str, texto: str) -> None:
        cerebro_mod = _obtener_modulo_cerebro()
        if cerebro_mod and hasattr(cerebro_mod, "_ui_mensaje"):
            cerebro_mod._ui_mensaje(role, texto)
        else:
            _ui_mensaje_default(role, texto)

    def _emitir_ui_estado(self, estado: str) -> None:
        cerebro_mod = _obtener_modulo_cerebro()
        if cerebro_mod and hasattr(cerebro_mod, "_ui_estado"):
            cerebro_mod._ui_estado(estado)
        else:
            _ui_estado_default(estado)

    def _emitir_ui_progreso(self, detalle: str, fase: str = "pensando") -> None:
        cerebro_mod = _obtener_modulo_cerebro()
        if cerebro_mod and hasattr(cerebro_mod, "_ui_progreso"):
            cerebro_mod._ui_progreso(detalle, fase)
        else:
            _ui_progreso_default(detalle, fase)

    # ------------------------------------------------------------------
    # GESTIÓN DE PROMPTS Y CONEXIÓN
    # ------------------------------------------------------------------
    def _inyectar_system_prompt(self) -> None:
        """
        Asegura que el system prompt vigente de Gaby (con las cápsulas activas del turno)
        sea siempre el primer mensaje del historial, tanto en motor en nube como tras fallback local.
        """
        prompt_completo = obtener_system_prompt_completo(list(getattr(self, "_capsulas_activas", {})))

        # Si ya existe un system prompt, reemplazarlo con la versión actualizada
        if self.messages and self.messages[0]["role"] == "system":
            self.messages[0]["content"] = prompt_completo
        else:
            self.messages.insert(0, {"role": "system", "content": prompt_completo})

    def _verificar_conexion(self) -> None:
        """Verifica la conectividad con el motor activo."""
        verificar_conexion_llm(self.model)

    def _thinking(self, activo: bool = True) -> None:
        """Muestra o limpia el indicador de 'pensando'."""
        if activo:
            print("🧠 [Gaby está pensando...]", end="", flush=True)
        else:
            print("\r" + " " * 35 + "\r", end="", flush=True)

    # ------------------------------------------------------------------
    # HELPERS DE LIMPIEZA DE TEXTO (Públicos/Estáticos para tests)
    # ------------------------------------------------------------------
    @staticmethod
    def _es_texto_ruido(texto: str) -> bool:
        """Detecta si una respuesta del LLM es vacía, ruido de tokens o secuencias de escape (ej: 'nn.', '\\n\\n.')."""
        if not texto:
            return True
        s = str(texto).replace("\\n", " ").replace("\\r", " ").replace("\\t", " ").strip()
        s_clean = re.sub(r'[^a-zA-Z0-9áéíóúñüÁÉÍÓÚÑÜ]', '', s).lower()
        if not s_clean:
            return True
        if s_clean in ("nn", "n", "none", "na", "null", "undefined", "ok", "dot"):
            return True
        return False

    @staticmethod
    def _limpiar_para_ui(texto: str) -> str:
        """Elimina solo bloques internos DSML de tool-calling, conservando intactos identificadores, rutas y Markdown para la UI."""
        if not texto:
            return ""
        limpio = str(texto).replace('\\r', '')
        limpio = re.sub(r'<[｜|]?DSML[｜|]?[\s\S]*$', '', limpio, flags=re.IGNORECASE)
        limpio = re.sub(r'\bdsml\s*(?:function_)?calls[\s\S]*$', '', limpio, flags=re.IGNORECASE)
        return limpio.strip()

    @staticmethod
    def _limpiar_markdown(texto: str) -> str:
        """Elimina caracteres Markdown y bloques internos DSML/XML del texto para output limpio y apto para TTS."""
        if not texto:
            return ""
        texto = texto.replace('\\n', '\n').replace('\\r', '')
        # Eliminar bloques internos de tool-calling de DeepSeek (<｜DSML｜...>) para que jamás se lean en voz alta
        texto = re.sub(r'<[｜|]?DSML[｜|]?[\s\S]*$', '', texto, flags=re.IGNORECASE)
        texto = re.sub(r'\bdsml\s*(?:function_)?calls[\s\S]*$', '', texto, flags=re.IGNORECASE)
        texto = re.sub(r'\{[\s\S]*?"name"[\s\S]*?"arguments"[\s\S]*?\}', '', texto)
        texto = re.sub(r'\*{1,3}(.+?)\*{1,3}', r'\1', texto, flags=re.DOTALL)
        # Cursiva/negrita con guiones bajos solo en bordes de palabra para no alterar snake_case ni rutas
        texto = re.sub(r'(?<![\w/\\])_{1,2}(?![\s_])(.+?)(?<![\s_])_{1,2}(?![\w/\\])', r'\1', texto, flags=re.DOTALL)
        texto = re.sub(r'^#{1,6}\s+', '', texto, flags=re.MULTILINE)
        texto = re.sub(r'```[\s\S]*?```', '', texto)
        texto = re.sub(r'`(.+?)`', r'\1', texto)
        texto = re.sub(r'^[\-\*]\s+', '', texto, flags=re.MULTILINE)
        texto = re.sub(r'\[(.+?)\]\(.+?\)', r'\1', texto)
        texto = re.sub(r'^[-\*]{3,}\s*$', '', texto, flags=re.MULTILINE)
        texto = re.sub(r'\n{3,}', '\n\n', texto)
        texto = re.sub(r'[\U00010000-\U0010ffff\u2600-\u27ef\u2300-\u23ff\ufe00-\ufe0f]', '', texto)
        return texto.strip()

    def _publicar_respuesta(self, content: str) -> None:
        """Verifica determinísticamente contra la evidencia del turno (1 reintento; si persiste, aviso visible),
        adapta el texto para voz (TTS/consola), lo guarda en historial y envía el texto íntegro a la UI."""
        if self._es_texto_ruido(content):
            return

        registros_turno = self._obtener_registros_herramientas_turno()
        tiene_contexto_turno = (
            bool(registros_turno)
            or hasattr(self, "_evidencia_turno")
            or hasattr(self, "_resultados_turno")
            or any(m.get("role") == "user" for m in getattr(self, "messages", []))
        )
        if tiene_contexto_turno:
            ultimo_msg_user = ""
            for m in reversed(getattr(self, "messages", [])):
                if m.get("role") == "user":
                    ultimo_msg_user = str(m.get("content", ""))
                    break

            modo_estricto_turno = bool(getattr(self, "_modo_arquitecta_turno", False))
            cerebro_mod_v = sys.modules.get("cerebro")
            mapa_tools_v = getattr(cerebro_mod_v, "HERRAMIENTAS_MAP", HERRAMIENTAS_MAP) if cerebro_mod_v else HERRAMIENTAS_MAP
            ids_tools_v = set(mapa_tools_v.keys()) if modo_estricto_turno else None

            verif = verificar_respuesta_contra_evidencia(
                content,
                evidencia=registros_turno,
                mensaje_usuario=ultimo_msg_user,
                modo_estricto=modo_estricto_turno,
                identificadores_permitidos=ids_tools_v,
            )
            if not verif["valido"]:
                self._emitir_ui_progreso("Verificando respuesta...", "pensando")
                mensajes_reintento = list(getattr(self, "messages", [])) + [
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": (
                            "[VERIFICADOR DETERMINISTA — REINTENTO INTERNO INVISIBLE (NO ES MENSAJE DE ALEN)]: "
                            f"Tu borrador incluyó afirmaciones sin respaldo en la evidencia ejecutada en este turno: {'; '.join(verif['hallazgos'])}. "
                            "PROHIBIDO disculparte, decir 'Tienes razón', mencionar 'este turno' o aludir a esta corrección interna. "
                            "Responde con total naturalidad directamente al mensaje real de Alen, omitiendo cifras o identificadores no verificados."
                        ),
                    },
                ]
                try:
                    resp_reintento = _invocar_chat_con_ia(
                        mensajes=mensajes_reintento,
                        max_tokens=512,
                        usar_reasoner=False,
                    )
                    candidato = str(resp_reintento.get("message", {}).get("content", "") or "").strip()
                    if candidato and not self._es_texto_ruido(candidato):
                        content = candidato
                        verif = verificar_respuesta_contra_evidencia(
                            content,
                            evidencia=registros_turno,
                            mensaje_usuario=ultimo_msg_user,
                            modo_estricto=modo_estricto_turno,
                            identificadores_permitidos=ids_tools_v,
                        )
                except Exception:
                    pass

            if not verif["valido"]:
                self._afirmaciones_marcadas_turno = list(verif["hallazgos"])
                if modo_estricto_turno:
                    content = podar_oraciones_no_respaldadas(
                        content,
                        verif["hallazgos"],
                        registros_turno,
                    )
                aviso_verificador = (
                    f"\n\n⚠️ [AVISO DEL VERIFICADOR — Afirmaciones no respaldadas por evidencia del turno: "
                    f"{'; '.join(verif['hallazgos'])}]"
                )
                content = f"{content.rstrip()}{aviso_verificador}"
            else:
                self._afirmaciones_marcadas_turno = []

        texto_ui = self._limpiar_para_ui(content)
        if self._es_texto_ruido(texto_ui):
            self._emitir_ui_progreso("", "durmiendo")
            self._emitir_ui_estado("durmiendo")
            return
        texto_voz = self._limpiar_markdown(content)
        hablara_voz = (not self._es_texto_ruido(texto_voz)) and self._voz_habilitada_en_ui()
        if not self._es_texto_ruido(texto_voz):
            self._emitir_voz(texto_voz)
        self.messages.append({"role": "assistant", "content": content})
        self._emitir_ui_mensaje("gaby", texto_ui)
        if not hablara_voz:
            self._emitir_ui_progreso("", "durmiendo")
            self._emitir_ui_estado("durmiendo")

    # ------------------------------------------------------------------
    # PERSISTENCIA Y RECORTE DE HISTORIAL
    # ------------------------------------------------------------------
    def _guardar_historial(self) -> None:
        self.messages = guardar_historial(self.messages)

    def _cargar_historial(self) -> None:
        self.messages = cargar_historial()

    def _recortar_historial(self) -> None:
        self.messages = recortar_historial(self.messages, self._max_turns)

    def limpiar_historial(self) -> None:
        self.messages = []
        limpiar_historial_disco()
        self._inyectar_system_prompt()
        print(" 🧹 Historial reiniciado y archivo borrado. Memoria fresca, Alen.")

    # ------------------------------------------------------------------
    # PARSEADOR DE TOOL CALLS Y VERIFICACIÓN DE SEGURIDAD
    # ------------------------------------------------------------------
    def _extraer_tool_calls_de_texto(self, texto: str) -> List[Dict[str, Any]]:
        """
        Busca objetos JSON o bloques XML <｜DSML｜invoke> en el texto que parezcan tool_calls.
        Usa un contador de braces balanceados para capturar objetos JSON anidados.
        """
        cerebro_mod = sys.modules.get("cerebro")
        mapa_tools = getattr(cerebro_mod, "HERRAMIENTAS_MAP", HERRAMIENTAS_MAP) if cerebro_mod else HERRAMIENTAS_MAP
        herramientas_conocidas = list(mapa_tools.keys())
        tool_calls_encontrados = []

        # 1. Capturar bloques XML internos de DeepSeek (<｜DSML｜invoke name="...">...</｜DSML｜invoke>)
        if "DSML" in texto or "invoke" in texto:
            patron_invoke = re.compile(
                r'<[｜|]?DSML[｜|]?invoke\s+name="([^"]+)"[^>]*>([\s\S]*?)</[｜|]?DSML[｜|]?invoke>',
                re.IGNORECASE,
            )
            patron_param = re.compile(
                r'<[｜|]?DSML[｜|]?parameter\s+name="([^"]+)"[^>]*>([\s\S]*?)</[｜|]?DSML[｜|]?parameter>',
                re.IGNORECASE,
            )
            for m_inv in patron_invoke.finditer(texto):
                nombre_fn = m_inv.group(1).strip()
                cuerpo_params = m_inv.group(2)
                if nombre_fn in herramientas_conocidas:
                    args_dict: Dict[str, Any] = {}
                    for m_par in patron_param.finditer(cuerpo_params):
                        p_name = m_par.group(1).strip()
                        p_val = m_par.group(2).strip()
                        if p_val.lower() == "true":
                            args_dict[p_name] = True
                        elif p_val.lower() == "false":
                            args_dict[p_name] = False
                        else:
                            args_dict[p_name] = p_val
                    tool_calls_encontrados.append({
                        "function": {
                            "name": nombre_fn,
                            "arguments": args_dict,
                        }
                    })
            if tool_calls_encontrados:
                return tool_calls_encontrados

        i = 0
        while i < len(texto):
            start = texto.find('{', i)
            if start == -1:
                break

            depth = 0
            end = start
            for end in range(start, len(texto)):
                if texto[end] == '{':
                    depth += 1
                elif texto[end] == '}':
                    depth -= 1
                    if depth == 0:
                        break

            if depth != 0:
                break

            bloque = texto[start:end+1]
            try:
                datos = json.loads(bloque)
                nombre = datos.get("name") or datos.get("function", {}).get("name", "")
                argumentos = datos.get("arguments") or datos.get("function", {}).get("arguments", {})

                if nombre in herramientas_conocidas and isinstance(argumentos, dict):
                    tool_calls_encontrados.append({
                        "function": {
                            "name": nombre,
                            "arguments": argumentos
                        }
                    })
            except (json.JSONDecodeError, TypeError):
                pass

            i = end + 1

        return tool_calls_encontrados

    _HERRAMIENTAS_NIVEL_2_3_SIEMPRE = frozenset({
        "crear_repositorio_github",
        "subir_cambios_github",
        "commitear_unidad_trabajo",
        "crear_pull_request_github",
        "lanzar_proceso_background",
        "ejecutar_y_esperar",
        "suspender_equipo",
    })

    _HERRAMIENTAS_TERMINAL_ESCANEO = frozenset({
        "",
        "ejecutar_powershell",
        "ejecutar_cmd",
        "ejecutar_comando_sistema",
        "lanzar_proceso_background",
        "ejecutar_y_esperar",
    })

    def _verificar_seguridad(self, func_args: Any, func_name: str = "") -> bool:
        """Verifica si una herramienta o comando es Nivel 2/3 y solicita confirmación en UI (con Circuit Breaker por turno)."""
        _CRITICOS_EXTENDIDOS = [
            "shutdown", "stop-computer", "restart-computer",
            "rm -rf", "del /s", "del /f", "rmdir /s", "remove-item",
            "format ", "format-volume", "clear-disk", "initialize-disk",
            "mkfs", "rd /s", "reg delete", "cipher /w", "diskpart",
            "invoke-expression", "iex ", "stop-process", "taskkill",
            ":(){", "fork bomb",
            "pip install", "pip uninstall", "npm install", "winget ", "choco ",
            "git push", "git reset --hard", "git clean", "set-executionpolicy",
            "sc.exe", "net stop", "net user", "schtasks",
        ]
        nombre_fn = str(func_name or "").strip().lower()
        motivo_alerta = ""
        es_herramienta_critica = False

        if nombre_fn in self._HERRAMIENTAS_NIVEL_2_3_SIEMPRE:
            es_herramienta_critica = True
            motivo_alerta = f"Nivel 2 — Operación mutante o proceso de sistema ({nombre_fn})"
        elif nombre_fn == "borrar_archivo" and isinstance(func_args, dict) and func_args.get("enviar_papelera") is False:
            es_herramienta_critica = True
            motivo_alerta = "Nivel 3 — Eliminación permanente sin Papelera de Reciclaje"
        elif nombre_fn == "gestionar_proceso" and isinstance(func_args, dict):
            if str(func_args.get("accion", "")).strip().lower() in ("terminar", "cerrar", "matar", "kill"):
                es_herramienta_critica = True
                motivo_alerta = "Nivel 2 — Terminación forzada de proceso en ejecución"
        elif nombre_fn in ("generar_blueprint_arquitectura", "generar_hoja_ruta_refactor") and isinstance(func_args, dict):
            if bool(func_args.get("subir_a_github")) is True:
                es_herramienta_critica = True
                motivo_alerta = f"Nivel 2 — Publicación remota en GitHub desde {nombre_fn}"

        es_comando_terminal_critico = False
        if not es_herramienta_critica and nombre_fn in self._HERRAMIENTAS_TERMINAL_ESCANEO:
            texto_cmd = ""
            if isinstance(func_args, dict):
                texto_cmd = " ".join(
                    str(func_args.get(k, "")) for k in ("comando", "script") if func_args.get(k)
                ) or str(func_args)
            else:
                texto_cmd = str(func_args)
            texto_cmd_low = texto_cmd.lower()
            if any(critico in texto_cmd_low for critico in _CRITICOS_EXTENDIDOS):
                es_comando_terminal_critico = True
                motivo_alerta = "Nivel 2/3 — Comando crítico o modificador en terminal"

        es_critico = es_herramienta_critica or es_comando_terminal_critico
        if not es_critico:
            return True

        rechazos = getattr(self, "_rechazos_seguridad_consecutivos", 0)
        if rechazos >= 3:
            print("  🛑 CIRCUIT BREAKER ACTIVO: 3 comandos críticos rechazados consecutivamente.")
            return False

        print(f"  ⚠️  ALERTA DE SEGURIDAD: Acción crítica detectada ({nombre_fn or 'comando'}): {func_args}")
        try:
            from ui.server import solicitar_confirmacion_seguridad
            if isinstance(func_args, dict):
                comando_vis = str(
                    func_args.get("comando")
                    or func_args.get("script")
                    or func_args.get("ruta")
                    or func_args.get("nombre_repo")
                    or func_args.get("titulo")
                    or func_args.get("mensaje")
                    or f"{nombre_fn}: {func_args}"
                )
            else:
                comando_vis = str(func_args)
            descripcion = f"{nombre_fn}: {comando_vis}" if nombre_fn and not comando_vis.startswith(nombre_fn) else comando_vis
            aprobado = bool(
                solicitar_confirmacion_seguridad(
                    descripcion,
                    timeout=40,
                    comando=comando_vis,
                    motivo=motivo_alerta or "Nivel 2/3 — Requiere tu aprobación explícita",
                )
            )
            if aprobado:
                self._rechazos_seguridad_consecutivos = 0
            else:
                self._rechazos_seguridad_consecutivos = rechazos + 1
            return aprobado
        except Exception:
            self._rechazos_seguridad_consecutivos = rechazos + 1
            return False

    # ------------------------------------------------------------------
    # EJECUCIÓN DE HERRAMIENTAS Y VISIÓN MULTIMODAL
    # ------------------------------------------------------------------
    @staticmethod
    def _clasificar_estado_resultado_herramienta(resultado: Any, hubo_excepcion: bool = False) -> str:
        """Determina el estado real ('ok', 'error', 'denegado') a partir del retorno de una herramienta."""
        if hubo_excepcion:
            return "error"
        if isinstance(resultado, dict):
            estado_val = str(resultado.get("estado", resultado.get("status", ""))).strip().lower()
            if estado_val in ("denegado", "rechazado", "denied"):
                return "denegado"
            if (
                estado_val in ("error", "fallo", "failed", "error_red", "no_configurado")
                or resultado.get("ok") is False
                or "error" in resultado
            ):
                return "error"
            return "ok"
        texto = str(resultado or "").strip()
        texto_low = texto.lower()
        if "denegó el permiso" in texto_low or texto_low.startswith(("acción denegada", "[denegado]")):
            return "denegado"
        if (
            texto.startswith(("❌", "[ERROR]", "Error:", "Error al ejecutar", "[BLOQUEADO]"))
            or re.match(r"^\s*(?:\[error\]|error\s*:|❌)", texto, re.IGNORECASE)
        ):
            return "error"
        return "ok"

    def _registrar_resultado_herramienta_turno(
        self,
        herramienta: str,
        argumentos: Any,
        estado: str,
        resultado_crudo: str,
        ruta_spill: str = "",
        origen: str = "principal",
    ) -> Dict[str, Any]:
        """Registra en el almacén de evidencia del turno actual: herramienta, argumentos, estado,
        resultado_completo (previo al truncamiento), ruta_spill y origen."""
        evidencia = getattr(self, "_evidencia_turno", None)
        if evidencia is None:
            res_legacy = getattr(self, "_resultados_turno", None)
            evidencia = res_legacy if isinstance(res_legacy, list) else []
            self._evidencia_turno = evidencia
            self._resultados_turno = evidencia

        texto_completo = str(resultado_crudo or "")
        registro = {
            "herramienta": str(herramienta or "herramienta"),
            "argumentos": dict(argumentos) if isinstance(argumentos, dict) else {},
            "estado": str(estado or "ok"),
            "resultado_completo": texto_completo,
            "resultado_crudo": texto_completo,
            "ruta_spill": str(ruta_spill or ""),
            "origen": str(origen or "principal"),
        }
        evidencia.append(registro)
        return registro

    def obtener_evidencia_turno(self) -> List[Dict[str, Any]]:
        """Devuelve la lista de registros de evidencia recolectados en el turno actual."""
        return self._obtener_registros_herramientas_turno()

    def _obtener_registros_herramientas_turno(self) -> List[Dict[str, Any]]:
        """Devuelve los registros de herramientas ejecutadas en el turno actual."""
        evidencia = getattr(self, "_evidencia_turno", None)
        if not evidencia:
            evidencia = getattr(self, "_resultados_turno", None)
        registros = list(evidencia or [])
        if registros:
            for r in registros:
                if "resultado_completo" not in r and "resultado_crudo" in r:
                    r["resultado_completo"] = r["resultado_crudo"]
                elif "resultado_crudo" not in r and "resultado_completo" in r:
                    r["resultado_crudo"] = r["resultado_completo"]
                r.setdefault("ruta_spill", "")
                r.setdefault("origen", "principal")
            return registros
        # Respaldo si un test inyectó mensajes 'tool' directamente en self.messages sin pasar por _procesar_y_ejecutar_herramientas
        reconstruidos: List[Dict[str, Any]] = []
        for m in reversed(self.messages):
            role = m.get("role")
            if role == "user":
                break
            if role == "tool":
                crudo = str(m.get("content", "")).split("\n\n[RECORDATORIO DE VOZ]:")[0].strip()
                reconstruidos.append({
                    "herramienta": "herramienta",
                    "argumentos": {},
                    "estado": self._clasificar_estado_resultado_herramienta(crudo),
                    "resultado_completo": crudo,
                    "resultado_crudo": crudo,
                    "ruta_spill": "",
                    "origen": "principal",
                })
        reconstruidos.reverse()
        return reconstruidos

    def _procesar_y_ejecutar_herramientas(self, tool_calls: list) -> bool:
        """Ejecuta los tool calls y devuelve True si hubo una respuesta final anticipada."""
        cerebro_mod = sys.modules.get("cerebro")
        mapa_tools = getattr(cerebro_mod, "HERRAMIENTAS_MAP", HERRAMIENTAS_MAP) if cerebro_mod else HERRAMIENTAS_MAP

        for tool_call in tool_calls:
            func_name = tool_call["function"]["name"]
            func_args = tool_call["function"]["arguments"]

            # Sanitizar func_args por si vino como string o con error de parseo
            if isinstance(func_args, str):
                try:
                    func_args = json.loads(func_args)
                except Exception:
                    pass

            args_log = str(func_args)
            if len(args_log) > 240:
                args_log = args_log[:240] + "... [truncado para log]"
            print(f"\n [Gaby solicita ejecutar]: {func_name} con argumentos {args_log}")

            if not isinstance(func_args, dict) or "_raw_arguments" in func_args or "_error_parseo" in func_args:
                error_msg = f"Error: Los argumentos para '{func_name}' no pudieron parsearse como diccionario JSON válido. Probablemente la respuesta del modelo fue truncada por límite de tokens."
                print(f"  ⚠️ {error_msg}")
                self._registrar_resultado_herramienta_turno(func_name, {}, "error", error_msg)
                self.messages.append({
                    "role": "tool",
                    "content": error_msg
                })
                continue

            if not self._verificar_seguridad(func_args, func_name):
                print(" Acción denegada.")
                rechazos = getattr(self, "_rechazos_seguridad_consecutivos", 1)
                aviso_cb = (
                    " [CIRCUIT BREAKER ACTIVO: Alen ha denegado 3 acciones críticas seguidas. DETENTE por completo y pregúntale cómo desea proceder sin intentar variantes del comando.]"
                    if rechazos >= 3 else ""
                )
                msg_denegado = f"Error: El usuario denegó el permiso por seguridad.{aviso_cb}"
                self._registrar_resultado_herramienta_turno(func_name, func_args, "denegado", msg_denegado)
                self.messages.append({
                    "role": "tool",
                    "content": msg_denegado
                })
                self._generar_respuesta_final()
                return True

            if func_name in mapa_tools:
                self._emitir_ui_progreso(f"Ejecutando {func_name}...", "pensando")
                print(" Ejecutando operación...", end="", flush=True)
                hubo_excepcion = False
                try:
                    resultado_ejecucion = mapa_tools[func_name](**func_args)
                    print(" Hecho.")
                except Exception as e_tool:
                    hubo_excepcion = True
                    print(f" Error: {e_tool}")
                    resultado_ejecucion = f"Error al ejecutar '{func_name}': {e_tool}"

                estado_tool = self._clasificar_estado_resultado_herramienta(resultado_ejecucion, hubo_excepcion=hubo_excepcion)
                texto_resultado_completo = str(resultado_ejecucion)
                texto_truncado, ruta_spill = _truncar_resultado_con_spill(texto_resultado_completo)
                self._registrar_resultado_herramienta_turno(
                    func_name,
                    func_args,
                    estado_tool,
                    texto_resultado_completo,
                    ruta_spill=ruta_spill,
                    origen="principal",
                )
                if func_name == "delegar_subtareas":
                    try:
                        from herramientas.subagentes import obtener_ultima_evidencia_subagentes
                        for ev_sub in obtener_ultima_evidencia_subagentes():
                            self._registrar_resultado_herramienta_turno(
                                ev_sub.get("herramienta", "subagente_tool"),
                                ev_sub.get("argumentos", {}),
                                ev_sub.get("estado", "ok"),
                                ev_sub.get("resultado_completo", ""),
                                ruta_spill=ev_sub.get("ruta_spill") or ev_sub.get("ruta_resultado", ""),
                                origen=ev_sub.get("origen", "subagente"),
                            )
                    except Exception:
                        pass

                # Intercepción para modelo de visión (Cámara o Pantalla)
                if (func_name in ("ver_camara", "ver_pantalla") and isinstance(resultado_ejecucion, str) 
                    and ("__IMAGEN_CAMARA__:" in resultado_ejecucion or "__IMAGEN_PANTALLA__:" in resultado_ejecucion)
                    and "__FIN_IMAGEN__" in resultado_ejecucion):
                    
                    es_pantalla = "__IMAGEN_PANTALLA__:" in resultado_ejecucion
                    prefijo = "__IMAGEN_PANTALLA__:" if es_pantalla else "__IMAGEN_CAMARA__:"
                    bloque = resultado_ejecucion[resultado_ejecucion.index(prefijo) + len(prefijo) : resultado_ejecucion.index("__FIN_IMAGEN__")]
                    
                    titulo_ventana = ""
                    if "__VENTANA__:" in bloque:
                        partes = bloque.split("__VENTANA__:")
                        b64 = partes[0]
                        titulo_ventana = partes[1].strip()
                    else:
                        b64 = bloque

                    dispositivo = "pantalla" if es_pantalla else "cámara"
                    detalle_ventana = f" Ventana activa: '{titulo_ventana}'." if titulo_ventana else ""
                    self.messages.append({
                        "role": "tool",
                        "content": f"Captura visual de {dispositivo} obtenida.{detalle_ventana}"
                    })

                    pregunta_defecto = "Describe lo que ves en la pantalla en detalle." if es_pantalla else "Describe lo que ves en detalle."
                    pregunta_vision = func_args.get("pregunta", pregunta_defecto)
                    self._generar_respuesta_vision(
                        imagen_b64=b64, 
                        pregunta=pregunta_vision,
                        origen="pantalla" if es_pantalla else "camara",
                        titulo_ventana=titulo_ventana
                    )
                    return True

                ultimo_msg_user = ""
                for m in reversed(self.messages):
                    if m.get("role") == "user":
                        ultimo_msg_user = str(m.get("content", ""))
                        break
                aviso_voz = ""
                if not self._solicito_respuesta_detallada(ultimo_msg_user):
                    aviso_voz = "\n\n[RECORDATORIO DE VOZ]: Información técnica persistida en disco. Al hablar con Alen por voz, responde en MÁXIMO 2 o 3 frases breves de conclusión ejecutiva. PROHIBIDO dictar listas de entidades, reglas o campos por voz."
                self.messages.append({
                    "role": "tool",
                    "content": texto_truncado + aviso_voz
                })
            else:
                msg_inexistente = f"Error: La herramienta '{func_name}' no existe en el sistema."
                print(f" ⚠️ Herramienta '{func_name}' no encontrada en el sistema.")
                self._registrar_resultado_herramienta_turno(func_name, func_args, "error", msg_inexistente)
                self.messages.append({
                    "role": "tool",
                    "content": msg_inexistente
                })
        return False

    def _generar_respuesta_vision(self, imagen_b64: str, pregunta: str, origen: str = "camara", titulo_ventana: str = "") -> None:
        """Analiza captura visual usando Ollama y DeepSeek reformulando con la personalidad de Gaby."""
        content = analizar_vision_multimodal(
            imagen_b64=imagen_b64,
            pregunta=pregunta,
            origen=origen,
            titulo_ventana=titulo_ventana,
            pensar_fn=self._thinking,
            ui_estado_fn=self._emitir_ui_estado,
            decir_fn=self._emitir_voz,
        )
        if content:
            self._publicar_respuesta(content)

    @staticmethod
    def _solicito_respuesta_detallada(texto_usuario: str) -> bool:
        """Detecta si Alen pidió explícitamente una explicación extensa o detallada por voz."""
        if not texto_usuario:
            return False
        patron = re.compile(
            r"detallad[oa]|a detalle|en detalle|dame detalles|a fondo|profundiza|"
            r"expl[ií]came todo|explica todo|paso a paso|extens[oa]|largo y tendido|"
            r"expl[ií]came bien|desglosa",
            re.IGNORECASE,
        )
        return bool(patron.search(texto_usuario))

    def _construir_mensajes_cierre(self, directiva_extension: str) -> List[Dict[str, Any]]:
        """Construye la lista de mensajes de cierre reflejando el estado actual de herramientas del turno."""
        registros_turno = self._obtener_registros_herramientas_turno()
        estados = [r["estado"] for r in registros_turno]
        resumen_estados = (
            ", ".join(f"{r['herramienta']}={r['estado']}" for r in registros_turno)
            if registros_turno else "sin_herramientas"
        )

        if "denegado" in estados and all(e != "ok" for e in estados):
            directiva_cierre = (
                f"[SISTEMA - RESPUESTA FINAL OBLIGATORIA | ESTADO REAL: {resumen_estados}]: "
                "La acción fue DENEGADA por seguridad y NO se ejecutó. "
                "Informa a Alen que la operación fue denegada y NO afirmes bajo ninguna circunstancia que se realizó."
            )
        elif "error" in estados and all(e != "ok" for e in estados):
            directiva_cierre = (
                f"[SISTEMA - RESPUESTA FINAL OBLIGATORIA | ESTADO REAL: {resumen_estados}]: "
                "La herramienta devolvió ERROR y la operación NO se completó. "
                "Informa a Alen del error reportado arriba sin afirmar que la acción fue realizada."
            )
        elif "denegado" in estados or "error" in estados:
            directiva_cierre = (
                f"[SISTEMA - RESPUESTA FINAL OBLIGATORIA | ESTADO REAL: {resumen_estados}]: "
                "Algunas herramientas fallaron o fueron denegadas. "
                "Informa a Alen únicamente lo que ocurrió según el estado real de cada herramienta, "
                "indicando con exactitud cuáles fallaron o fueron denegadas y sin dar por hechas las que no tuvieron estado 'ok'.\n"
                f"{directiva_extension}"
            )
        else:
            directiva_cierre = (
                f"[SISTEMA - RESPUESTA FINAL OBLIGATORIA | ESTADO REAL: {resumen_estados}]: "
                "Responde a la petición inicial de Alen basándote exclusivamente en el resultado real devuelto por las herramientas arriba:\n"
                "- Si Alen hizo una pregunta, consulta o investigación, dale directamente la respuesta con los datos obtenidos.\n"
                "- Si fue una acción sobre el sistema, informa únicamente lo que consta en el resultado de la herramienta.\n"
                f"{directiva_extension}"
            )

        mensajes_cierre = list(self.messages)
        mensajes_cierre.append({
            "role": "user",
            "content": directiva_cierre,
        })
        return mensajes_cierre

    def _generar_respuesta_final(self) -> None:
        """Genera la respuesta explicativa final tras ejecutar herramientas según su estado real."""
        try:
            self._thinking(True)
            self._emitir_ui_estado("pensando")
            self._emitir_ui_progreso("Redactando respuesta...", "pensando")

            ultimo_msg_usuario = ""
            for m in reversed(self.messages):
                if m.get("role") == "user":
                    ultimo_msg_usuario = str(m.get("content", ""))
                    break

            es_modo_arquitecta = "arquitecta_dev" in getattr(self, "_capsulas_activas", {})
            pidio_detalle = self._solicito_respuesta_detallada(ultimo_msg_usuario)

            if es_modo_arquitecta and not pidio_detalle:
                directiva_extension = (
                    "- MODO RESUMEN EJECUTIVO DE ARQUITECTURA (OBLIGATORIO): "
                    "Por voz, sé CORTA, EJECUTIVA y AL GRANO en MÁXIMO 2 a 3 oraciones breves (40 a 60 palabras en total): "
                    "1) indica la ruta o resultado real devuelto por la herramienta, 2) resume en una frase el hallazgo principal, "
                    "y 3) pregúntale cómo seguimos. PROHIBIDO terminantemente recitar o dictar listas de reglas, entidades, campos, tablas o código por voz."
                )
                limite_tokens_cierre = 220
            elif es_modo_arquitecta and pidio_detalle:
                directiva_extension = (
                    "- MODO EXPLICACIÓN DETALLADA SOLICITADO POR ALEN: Explica a fondo y con todo el detalle técnico la arquitectura, "
                    "las tablas del modelo de datos, los endpoints de la API, los blindajes de concurrencia/seguridad y tus objeciones o trade-offs."
                )
                limite_tokens_cierre = 1536
            else:
                directiva_extension = (
                    "- Menciona los números, temperaturas, porcentajes o nombres relevantes con naturalidad en 2 o 3 oraciones breves."
                )
                limite_tokens_cierre = 250

            mensajes_cierre = self._construir_mensajes_cierre(directiva_extension)

            final_response = _invocar_chat_con_ia(
                mensajes=mensajes_cierre,
                max_tokens=limite_tokens_cierre,
                usar_reasoner=False,
            )
            self._thinking(False)

            content = final_response.get("message", {}).get("content", "")

            # Si el modelo intentó emitir un bloque DSML o JSON de tool_call en el cierre, ejecutarlo antes de cerrar
            if content and ("DSML" in content or "invoke" in content):
                tc_extra = self._extraer_tool_calls_de_texto(content)
                if tc_extra:
                    self.messages.append({
                        "role": "assistant",
                        "content": "",
                        "tool_calls": tc_extra,
                    })
                    if self._procesar_y_ejecutar_herramientas(tc_extra):
                        return
                    mensajes_cierre = self._construir_mensajes_cierre(directiva_extension)
                    content = ""

            # Si el modelo devolvió vacío o ruido: 1 reintento; si vuelve a fallar, mostrar el resultado crudo de la herramienta
            if self._es_texto_ruido(content):
                try:
                    reintento_resp = _invocar_chat_con_ia(
                        mensajes=mensajes_cierre,
                        max_tokens=limite_tokens_cierre,
                        usar_reasoner=False,
                    )
                    content = reintento_resp.get("message", {}).get("content", "")
                except Exception:
                    content = ""

            if self._es_texto_ruido(content):
                registros_actuales = self._obtener_registros_herramientas_turno()
                crudos = [r["resultado_crudo"].strip() for r in registros_actuales if r.get("resultado_crudo", "").strip()]
                content = "\n".join(crudos) if crudos else ""

            if content:
                self._publicar_respuesta(content)
        except Exception as e:
            self._thinking(False)
            print(f"\n ✘ Error al cerrar la interacción: {e}")

    # ------------------------------------------------------------------
    # CICLO PRINCIPAL DE MENSAJE (Con soporte ReAct Multi-Paso en Arquitectura)
    # ------------------------------------------------------------------
    MAX_PASOS_REACT_ARQUITECTA: int = 6
    _HERRAMIENTAS_ESCRITURA_O_GENERACION = frozenset({
        "escribir_archivo",
        "modificar_archivo",
        "deshacer_cambio_archivo",
        "mover_o_renombrar_archivo",
        "comprimir_o_descomprimir",
        "crear_documento_word",
        "crear_hoja_excel",
        "crear_documento_pdf",
        "generar_blueprint_arquitectura",
        "generar_hoja_ruta_refactor",
        "materializar_proyecto_scaffolding",
        "disenar_modelo_er",
        "disenar_contrato_api",
        "gestionar_fase_proyecto_arquitectura",
        "guardar_habilidad",
        "registrar_decision_arquitectura",
        "registrar_leccion_arquitectura",
    })

    def enviar_mensaje(self, mensaje_usuario: str, reproducir_voz: bool = True) -> Optional[str]:
        with self._obtener_lock():
            es_evento_sistema = str(mensaje_usuario or "").lstrip().startswith("[EVENTO DEL SISTEMA")
            respuesta_registrada: Optional[str] = None

            def _cerrar_turno_historial() -> Optional[str]:
                nonlocal respuesta_registrada
                respuesta_registrada = (
                    str(self.messages[-1].get("content", ""))
                    if self.messages and self.messages[-1].get("role") == "assistant"
                    else None
                )
                if es_evento_sistema and getattr(self, "messages", None):
                    for idx_ev in range(len(self.messages) - 1, -1, -1):
                        msg_ev = self.messages[idx_ev]
                        if msg_ev.get("role") == "user" and msg_ev.get("content") == mensaje_usuario:
                            del self.messages[idx_ev:]
                            break
                self._recortar_historial()
                return respuesta_registrada

            self._voz_turno_activo = bool(reproducir_voz)
            self._evidencia_turno = []
            self._resultados_turno = self._evidencia_turno
            self._afirmaciones_marcadas_turno = []
            self._modelos_usados_turno: List[str] = []
            self._rechazos_seguridad_consecutivos = 0
            self.messages.append({"role": "user", "content": mensaje_usuario})
            # Prompt modular: enrutar cápsulas técnicas (chat rápido en saludos; reasoner en ingeniería) y mantener guardia estricta siempre activa
            self._capsulas_activas = detectar_capsulas(mensaje_usuario, getattr(self, "_capsulas_activas", {}))
            self._inyectar_system_prompt()

            es_modo_arquitecta = "arquitecta_dev" in getattr(self, "_capsulas_activas", {})
            self._modo_arquitecta_turno = True
            max_pasos = self.MAX_PASOS_REACT_ARQUITECTA

            try:
                cerebro_mod = sys.modules.get("cerebro")
                mapa_tools = getattr(cerebro_mod, "HERRAMIENTAS_MAP", HERRAMIENTAS_MAP) if cerebro_mod else HERRAMIENTAS_MAP

                # Enrutador dinámico: inyectar solo las herramientas de las cápsulas activas
                capsulas_actuales = list(getattr(self, "_capsulas_activas", {}).keys())
                tools_filtradas = obtener_definicion_herramientas(capsulas_actuales)
                if es_modo_arquitecta:
                    print(f"  🧠 [Cerebro] Modo Arquitecta activo: herramientas contextuales filtradas a {len(tools_filtradas)}/{len(DEFINICION_HERRAMIENTAS)}")

                pidio_detalle = self._solicito_respuesta_detallada(mensaje_usuario)
                mensajes_guardia_paso1: List[Dict[str, str]] = []
                contenido_pendiente_paso1: str = ""
                for paso in range(1, max_pasos + 1):
                    self._thinking(True)
                    self._emitir_ui_estado("pensando")
                    if paso == 1:
                        detalle_paso = (
                            "Analizando arquitectura..."
                            if es_modo_arquitecta
                            else "Pensando..."
                        )
                    else:
                        detalle_paso = (
                            f"Analizando resultados (paso {paso}/{max_pasos})..."
                            if max_pasos > 1
                            else "Pensando..."
                        )
                    self._emitir_ui_progreso(detalle_paso, "pensando")
                    paso_previo_escritura = (
                        paso > 1
                        and any(
                            r.get("herramienta") in self._HERRAMIENTAS_ESCRITURA_O_GENERACION
                            for r in getattr(self, "_evidencia_turno", [])
                        )
                    )
                    tokens_paso = (
                        8192 if (es_modo_arquitecta and (pidio_detalle or paso_previo_escritura))
                        else (4096 if (not es_modo_arquitecta and (pidio_detalle or paso_previo_escritura))
                        else (512 if (paso > 1 and not mensajes_guardia_paso1) else (8192 if es_modo_arquitecta else 4096)))
                    )
                    mensajes_llamada = (
                        self.messages + mensajes_guardia_paso1
                        if mensajes_guardia_paso1
                        else self.messages
                    )
                    venia_de_guardia = bool(mensajes_guardia_paso1)
                    mensajes_guardia_paso1 = []
                    try:
                        response = _invocar_chat_con_ia(
                            mensajes=mensajes_llamada,
                            tools=tools_filtradas,
                            max_tokens=tokens_paso,
                            usar_reasoner=es_modo_arquitecta,
                        )
                    except Exception as e:
                        self._thinking(False)
                        if venia_de_guardia and contenido_pendiente_paso1:
                            self._publicar_respuesta(contenido_pendiente_paso1)
                            return _cerrar_turno_historial()
                        if paso == 1:
                            error_msg = str(e)
                            motor = "DeepSeek" if get_usar_deepseek() else "Ollama"
                            print(f"\n ✘ Error en procesamiento con {motor}: {error_msg}")
                            if not get_usar_deepseek() and ("CUDA error" in error_msg or "shared object initialization failed" in error_msg):
                                print("   => Conflicto de VRAM: PyTorch y Ollama están compitiendo por la memoria de la GPU.")
                                print("   => Intenta reiniciar la terminal.")

                            if self.messages and self.messages[-1]["role"] == "user":
                                self.messages.pop()
                            self.messages = _sanear_secuencia_mensajes(self.messages)
                            aviso = "Alen, hubo un problema momentáneo de conexión con mi motor de pensamiento. ¿Me repites por favor?"
                            self._emitir_voz(aviso)
                            self._emitir_ui_mensaje("gaby", aviso)
                            if not self._voz_habilitada_en_ui():
                                self._emitir_ui_progreso("", "durmiendo")
                                self._emitir_ui_estado("durmiendo")
                            return aviso
                        break

                    self._thinking(False)

                    modelo_usado = str(response.get("modelo_usado", "") or "")
                    if modelo_usado:
                        self._modelos_usados_turno.append(modelo_usado)
                    cambio_modelo = str(response.get("cambio_modelo", "") or "")
                    if cambio_modelo:
                        self._inyectar_system_prompt()
                        self._emitir_ui_estado(f"modelo:{modelo_usado}")
                        self._emitir_ui_mensaje("system", f"🔄 Conmutación de motor/modelo activa: {cambio_modelo}")

                    message_content = response.get("message", {}).get("content", "")
                    tool_calls = response.get("message", {}).get("tool_calls", [])

                    # --- CAPTURA DE TEXTO CON FORMATO JSON MANIÁTICO ---
                    if not tool_calls and message_content:
                        if any(p in message_content for p in mapa_tools.keys()):
                            tool_calls = self._extraer_tool_calls_de_texto(message_content)

                        if tool_calls:
                            print(" [Gaby escribió tool_calls en texto plano, parseado correctamente]")

                    # Si no hay más tool_calls:
                    if not tool_calls:
                        if paso == 1:
                            if (
                                es_modo_arquitecta
                                and max_pasos > 1
                                and message_content
                                and not self._es_texto_ruido(message_content)
                            ):
                                verif_p1 = verificar_respuesta_contra_evidencia(
                                    message_content,
                                    evidencia=[],
                                    mensaje_usuario=mensaje_usuario,
                                    modo_estricto=True,
                                    identificadores_permitidos=set(mapa_tools.keys()),
                                )
                                if not verif_p1["valido"]:
                                    contenido_pendiente_paso1 = message_content
                                    mensajes_guardia_paso1 = [
                                        {"role": "assistant", "content": message_content},
                                        {
                                            "role": "user",
                                            "content": (
                                                "[GUARDIA DE EVIDENCIA — DIRECTIVA INTERNA INVISIBLE (NO ES MENSAJE DE ALEN)]: "
                                                "Citaste archivos, identificadores o cifras "
                                                f"sin haber ejecutado herramientas en este turno ({'; '.join(verif_p1['hallazgos'][:4])}). "
                                                "PROHIBIDO disculparte, decir 'Tienes razón' o mencionar esta directiva. "
                                                "Invoca primero la herramienta de lectura o auditoría correspondiente, "
                                                "o responde con naturalidad al mensaje de Alen sin afirmar datos no verificados."
                                            ),
                                        },
                                    ]
                                    continue
                            self._publicar_respuesta(message_content)
                        else:
                            if not pidio_detalle:
                                if message_content and not self._es_texto_ruido(message_content) and len(message_content) <= 320:
                                    self._publicar_respuesta(message_content)
                                else:
                                    self._generar_respuesta_final()
                            else:
                                if not self._es_texto_ruido(message_content):
                                    self._publicar_respuesta(message_content)
                                else:
                                    self._generar_respuesta_final()
                        return _cerrar_turno_historial()

                    # --- PROCESAMIENTO DE HERRAMIENTAS (Paso ReAct) ---
                    self.messages.append({
                        "role": "assistant",
                        "content": message_content or "",
                        "tool_calls": tool_calls
                    })

                    if self._procesar_y_ejecutar_herramientas(tool_calls):
                        return _cerrar_turno_historial()

                # Al terminar los pasos ReAct permitidos, sintetizar respuesta final
                self._generar_respuesta_final()
                return _cerrar_turno_historial()

            except Exception as e:
                self._thinking(False)
                self._emitir_ui_progreso("", "durmiendo")
                self._emitir_ui_estado("durmiendo")
                print(f"\n ✘ Error en procesamiento: {e}")
                return None
            finally:
                self._voz_turno_activo = True
                self._modo_arquitecta_turno = False
                try:
                    ultima_resp = (
                        respuesta_registrada
                        if respuesta_registrada is not None
                        else (
                            str(self.messages[-1].get("content", ""))
                            if self.messages and self.messages[-1].get("role") == "assistant"
                            else ""
                        )
                    )
                    registrar_turno_jsonl(
                        mensaje_usuario=mensaje_usuario,
                        respuesta_final=ultima_resp,
                        evidencia=list(getattr(self, "_evidencia_turno", []) or []),
                        afirmaciones_marcadas=list(getattr(self, "_afirmaciones_marcadas_turno", []) or []),
                        modelos_usados=list(getattr(self, "_modelos_usados_turno", []) or []),
                        ruta_jsonl=getattr(self, "_ruta_auditoria_jsonl", None),
                    )
                except Exception:
                    pass
