---
nombre: protocolo_arquitectura_modular
categoria: arquitectura
descripcion: Protocolo de diseño de arquitectura de software por turnos con compuerta humana y recibos RDD.
actualizado: 2026-11-11 11:45
---

# Habilidad: Protocolo de Arquitectura Modular por Turnos

> **Categoría:** `arquitectura` | **Resumen:** Protocolo de diseño de arquitectura de software por turnos con compuerta humana y recibos RDD.

## Procedimiento y Reglas

1. **Compuerta Humana Obligatoria en Turno 1:**
   - Ante cualquier proyecto nuevo, generar únicamente las Reglas de Negocio numeradas (Paso 1) y detenerse esperando la aprobación de Alen antes de generar entidades, SQL o código.
2. **Secuencia Modular de Turnos:**
   - **Turno 1:** Requisitos + Reglas de Negocio.
   - **Turno 2:** Entidades y Ciclo de Vida + Matriz de Roles y Permisos (RBAC).
   - **Turno 3:** Modelo DDL SQL (`disenar_modelo_er`) + Contrato OpenAPI 3.0 (`disenar_contrato_api`).
   - **Turno 4:** Blueprint de Arquitectura (`generar_blueprint_arquitectura`) + Clientes/UI.
   - **Turno 5:** Auditoría Red Team (`ejecutar_red_team_arquitectura`) + Matriz de Consistencia + Informe de Verificación (`gestionar_fase_proyecto_arquitectura`).
3. **Unificación de Carpeta:**
   - Todos los entregables de un mismo proyecto se guardan en `Desktop/<NombreProyecto>` sin subcarpetas dispersas.
