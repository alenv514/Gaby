# =============================================================================
# core/vision_servicio.py  -  Pipeline Multimodal de Visión (Pantalla y Cámara)
# =============================================================================
import base64
from typing import Callable, Optional
from core.prompts import _GABY_SYSTEM_PROMPT
import core.motor_llm as motor_llm

_VISION_MODELS = ["moondream", "llava", "llava:7b", "bakllava"]


def analizar_vision_multimodal(
    imagen_b64: str,
    pregunta: str,
    origen: str = "camara",
    titulo_ventana: str = "",
    pensar_fn: Optional[Callable[[bool], None]] = None,
    ui_estado_fn: Optional[Callable[[str], None]] = None,
    decir_fn: Optional[Callable[[str], None]] = None
) -> Optional[str]:
    """
    Analiza la imagen de la cámara o de la pantalla usando Ollama con un modelo de visión local
    (moondream, llava, etc.) y reformula el resultado con la personalidad de Gaby.
    Devuelve el texto final para publicar, o None si no se pudo completar.
    """
    if not motor_llm.OLLAMA_DISPONIBLE:
        msg = "Alen, para ver necesito Ollama instalado. No está disponible ahora mismo."
        if decir_fn:
            decir_fn(msg)
        return None

    try:
        import ollama
        if pensar_fn:
            pensar_fn(True)
        if ui_estado_fn:
            ui_estado_fn("pensando")

        # Decodificar base64 → bytes (Ollama espera bytes)
        img_bytes = base64.b64decode(imagen_b64)

        descripcion_raw = None
        modelo_usado = None

        prompts_a_probar = [pregunta]
        if origen == "pantalla":
            prompts_a_probar.append("Describe in detail what is visible on this computer screen.")
        else:
            prompts_a_probar.append("Describe in detail what you see in front of the camera.")

        for modelo in _VISION_MODELS:
            try:
                print(f" [Visión ({origen})] Probando modelo: {modelo}...")
                texto = ""
                for p in prompts_a_probar:
                    resp = ollama.chat(
                        model=modelo,
                        messages=[{
                            "role":    "user",
                            "content": p,
                            "images":  [img_bytes],
                        }],
                        options={"num_gpu": 0, "num_predict": 512},
                    )
                    texto = resp.get("message", {}).get("content", "").strip()
                    if texto:
                        break

                if texto:
                    descripcion_raw = texto
                    modelo_usado = modelo
                    break
                else:
                    print(f" [Visión] Respuesta vacía de {modelo}, probando siguiente...")

            except Exception as e_model:
                err_str = str(e_model).lower()
                print(f" [Visión] Error con {modelo}: {e_model}")
                if any(k in err_str for k in ("not found", "pull", "no such model", "does not exist", "404")):
                    continue
                raise

        if pensar_fn:
            pensar_fn(False)

        if not descripcion_raw:
            msg = ("Alen, no pude obtener imagen de ningún modelo de visión. "
                   "Verifica que moondream esté instalado con: ollama list")
            if decir_fn:
                decir_fn(msg)
            return None

        print(f" [Visión ({origen})] Descripción obtenida con {modelo_usado}.")

        # Reformatear con la personalidad de Gaby vía DeepSeek (solo texto)
        if motor_llm.get_usar_deepseek() and motor_llm._deepseek_client:
            try:
                if pensar_fn:
                    pensar_fn(True)
                if origen == "pantalla":
                    contexto_ventana = f" La ventana activa en primer plano es: '{titulo_ventana}'." if titulo_ventana else ""
                    contenido_usuario = (
                        f"Acabas de inspeccionar la pantalla de trabajo de Alen.{contexto_ventana} "
                        f"El análisis visual detectó: \"{descripcion_raw}\". "
                        f"Explícale a Alen lo que observas en pantalla de forma directa, clara y ejecutiva como Principal Software Architect. "
                        f"La consulta original de Alen fue: {pregunta}"
                    )
                else:
                    contenido_usuario = (
                        f"Acabas de analizar una captura de cámara. "
                        f"El análisis de imagen detectó: \"{descripcion_raw}\". "
                        f"Describe lo que observas de forma directa, objetiva y profesional. "
                        f"La consulta original fue: {pregunta}"
                    )

                reform = motor_llm._deepseek_client.chat.completions.create(
                    model=motor_llm.DEEPSEEK_MODEL,
                    messages=[
                        {"role": "system", "content": _GABY_SYSTEM_PROMPT},
                        {"role": "user",   "content": contenido_usuario},
                    ],
                    max_tokens=512,
                )
                if pensar_fn:
                    pensar_fn(False)
                return reform.choices[0].message.content or descripcion_raw
            except Exception:
                if pensar_fn:
                    pensar_fn(False)
                return descripcion_raw
        else:
            return descripcion_raw

    except Exception as e:
        if pensar_fn:
            pensar_fn(False)
        print(f"\n ✘ Error en visión ({origen}): {e}")
        dispositivo = "la pantalla" if origen == "pantalla" else "la cámara"
        if decir_fn:
            decir_fn(f"Uy Alen, algo falló al analizar {dispositivo}. ¿Intentamos de nuevo?")
        return None
