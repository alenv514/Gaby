---
nombre: patron_sync_offline_first
categoria: arquitectura
descripcion: Patrón de sincronización offline-first con UUID cliente, cola por dependencias e idempotencia.
actualizado: 2026-11-18 14:19
---

# Habilidad: patron_sync_offline_first

> **Categoría:** `arquitectura` | **Resumen:** Patrón de sincronización offline-first con UUID cliente, cola por dependencias e idempotencia.

## Procedimiento y Reglas

## Patrón Sync Offline-First (aplicado en MediCampo)

### 1. Identidad del registro
- Generar UUID v4 en el cliente al crear cualquier registro. Ese UUID es la identidad DEFINITIVA; el servidor lo usa como PK.
- Nunca esperar el ID del servidor para crear registros hijos.

### 2. Cola de sincronización local
- Tabla `sync_queue` con: entidad, entidad_id, operacion (CREAR/ACTUALIZAR/ANULAR), prioridad, estado (PENDIENTE/ENVIANDO/SINCRONIZADO/ERROR), intentos, ultimo_error, proximo_intento_en.
- Prioridad por dependencia: 1) pacientes, 2) atenciones, 3) signos vitales. Dentro del grupo, más antiguo primero.
- Backoff exponencial en reintentos; nunca descartar registros con error.

### 3. Idempotencia en servidor
- Constraint UNIQUE (entidad, entidad_id, operacion) en tabla de auditoría de sync.
- Reenvío del mismo UUID = respuesta exitosa (DUPLICADO) sin crear otro registro.

### 4. Orden de dependencia
- El servidor valida que un hijo venga con su padre ya sincronizado; si no, responde ERROR_DEPENDENCIA y el cliente reprograma el hijo sin perderlo.

### 5. Conflictos
- Servidor es autoritativo. Endpoint `/sync/changes?desde=<timestamp>` para que el cliente descargue la versión autoritativa.
- Registrar cada conflicto en tabla `conflictos_sync` con valor_local vs valor_servidor.

### 6. Timestamps
- Nunca confiar en el reloj del dispositivo. Guardar siempre `recibido_en_servidor` para detectar anomalías.

### 7. Inmutabilidad clínica
- Datos clínicos sincronizados no se editan: corregir creando nuevo registro con `es_correccion_de`. Trigger SQL que bloquee UPDATE si estado_sync = SINCRONIZADO.

### 8. Auth
- Si el token expira, pausar la sincronización y pedir reautenticación. Jamás descartar la cola.
