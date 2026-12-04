# =============================================================================
# core/ — Paquete modular del núcleo de inteligencia de Gaby
# =============================================================================
"""
Núcleo modular desacoplado para Gaby:
- prompts: System prompts y rutas reales del sistema.
- historial: Formateo, saneamiento de secuencias OpenAI/DeepSeek y persistencia atómica.
- motor_llm: Clientes DeepSeek/Ollama con retry y fallback resiliente.
- vision_servicio: Pipeline multimodal local para análisis visual de pantalla y cámara.
- agente: Orquestador del ciclo ReAct (GabyAgent).
"""
