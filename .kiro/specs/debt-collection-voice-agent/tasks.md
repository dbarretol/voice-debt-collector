# Plan de Implementación: Agente de Voz para Gestión de Cobranzas

## Overview

Implementación incremental del agente de voz conversacional en Python 3.12 con LiveKit Agents SDK y Google Cloud. Cada tarea construye sobre la anterior, terminando con la integración completa del sistema.

## Tasks

- [x] 1. Configurar estructura del proyecto y dependencias
  - Actualizar `pyproject.toml` agregando `pyyaml` con `uv add pyyaml`
  - Crear `.env.example` con todas las variables requeridas documentadas sin valores reales
  - Crear `.gitignore` excluyendo `.env`, `data/deudores.db`, `__pycache__`, `.venv`
  - Crear `config.yaml` con la estructura definida en el diseño (agent, provider, google, business, database)
  - _Requirements: 1.2, 13.1, 13.2, 13.3, 13.6, 14.1_

- [x] 2. Crear schema y datos de prueba en SQLite
  - [x] 2.1 Crear `data/seed.sql` con el schema de tablas `deudores`, `acuerdos`, `callbacks` y 5 registros de deudores de prueba
    - Usar `CREATE TABLE IF NOT EXISTS` para idempotencia
    - Incluir deudores con distintos montos, días de mora y DNI de 4 dígitos
    - _Requirements: 12.1, 12.2, 12.3_

- [x] 3. Implementar capa de providers
  - [x] 3.1 Crear `providers/__init__.py` vacío y `providers/base.py` con las clases abstractas `BaseSTT`, `BaseTTS`, `BaseLLM`
    - Cada clase con método abstracto `create()` que retorna la instancia compatible con LiveKit
    - _Requirements: 2.2_
  - [x] 3.2 Crear `providers/google.py` implementando `GoogleSTT`, `GoogleTTS`, `GoogleLLM`
    - `GoogleSTT.create()` → `livekit.plugins.google.STT` con `language` desde config
    - `GoogleTTS.create()` → `livekit.plugins.google.TTS` con voz en español
    - `GoogleLLM.create()` → `livekit.plugins.google.LLM` con modelo y location desde config
    - _Requirements: 2.3, 3.1, 3.2, 3.3_
  - [x] 3.3 Crear `providers/factory.py` con función `get_providers(config: dict) -> tuple`
    - Retornar `(GoogleSTT, GoogleTTS, GoogleLLM)` cuando `config["provider"] == "google"`
    - Lanzar `ValueError` descriptivo si el provider no está registrado
    - _Requirements: 2.1, 2.4_

- [x] 4. Implementar `session.py` — CallSession
  - Crear clase `CallSession` con atributos `deudor_id`, `deudor_data`, `identity_verified`, `identity_attempts`
  - Implementar `async def load_debtor(room_name: str)` que consulta SQLite con parámetros posicionales `?`
  - Implementar `is_verified() -> bool` y `record_failed_attempt() -> int`
  - Si no encuentra deudor, establecer `deudor_data = None`
  - Abrir y cerrar conexión SQLite dentro del método, sin conexiones globales
  - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 12.4, 12.5_

- [x] 5. Implementar `tools.py` — Tools del LLM
  - [x] 5.1 Implementar `get_debt_info(deudor_id: str) -> dict`
    - Consultar tabla `deudores` con `?` posicional
    - Retornar dict con `nombre`, `monto_total`, `dias_mora`, `intentos_contacto`, `ultimo_pago`
    - En caso de error retornar `{"error": str}`
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
  - [x] 5.2 Implementar `calculate_discount(monto_total: float, porcentaje_descuento: float) -> dict`
    - Validar que `porcentaje_descuento <= 15.0`, retornar `{"error": ...}` si supera
    - Retornar `{"monto_original", "descuento_aplicado", "monto_final"}`
    - _Requirements: 7.1, 7.2, 7.3, 7.4_
  - [x] 5.3 Implementar `register_payment_plan(deudor_id, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago) -> dict`
    - Validar `tipo_plan` contra lista `["pago_total", "3_cuotas", "6_cuotas", "promesa_pago"]`
    - Para `promesa_pago`, validar que `fecha_primer_pago` no supere 15 días desde hoy
    - Insertar en tabla `acuerdos` con `created_at` en ISO 8601
    - Retornar dict con `acuerdo_id` y datos del acuerdo, o `{"error": ...}`
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 8.6, 8.7_
  - [x] 5.4 Implementar `schedule_callback(deudor_id: str, fecha: str, motivo: str) -> dict`
    - Insertar en tabla `callbacks` con `created_at` en ISO 8601
    - Retornar `{"callback_id", "deudor_id", "fecha", "motivo"}` o `{"error": ...}`
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5_
  - [x] 5.5 Implementar `escalate_to_human(deudor_id: str, motivo: str) -> dict`
    - Retornar siempre `{"escalado": True, "motivo": motivo}`
    - _Requirements: 10.2, 10.3_

- [x] 6. Checkpoint — Verificar tools y session
  - Asegurarse de que todas las tools retornan los dicts correctos y que `CallSession` carga datos desde SQLite. Preguntar al usuario si hay dudas antes de continuar.

- [x] 7. Implementar `prompt.py` — System Prompt
  - Crear función `build_system_prompt(session: CallSession) -> str`
  - Inyectar nombre del deudor (si está verificado), políticas de negocio (descuento máx. 15%, planes válidos), triggers de escalado, instrucciones de tono empático en español, y estado de verificación de identidad
  - El prompt debe instruir al agente a NO revelar montos mientras la identidad no esté verificada
  - _Requirements: 5.1, 5.6, 7.5, 10.1, 10.5, 11.1, 11.2, 11.3, 11.4, 11.6_

- [x] 8. Implementar `main.py` — Worker entrypoint
  - [x] 8.1 Llamar `load_dotenv()` al inicio, leer `config.yaml` con `pyyaml`
    - Validar variables de entorno requeridas (`LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `GOOGLE_CLOUD_PROJECT`)
    - Registrar en consola la URL de LiveKit y el nombre del agente al iniciar
    - Si falta una variable requerida, registrar error descriptivo y detener la inicialización
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 13.4, 13.5_
  - [x] 8.2 Definir `async def entrypoint(ctx: JobContext)`
    - Instanciar `CallSession` y llamar `await session.load_debtor(ctx.room.name)`
    - Si `session.deudor_data is None`, notificar al deudor y terminar la sesión cortésmente
    - Instanciar providers via `ProviderFactory` y construir `VoicePipelineAgent` con STT, TTS, LLM, VAD (Silero)
    - Usar `build_system_prompt(session)` como system prompt del agente
    - Registrar las tools del LLM: `get_debt_info`, `calculate_discount`, `register_payment_plan`, `schedule_callback`, `escalate_to_human`
    - Hacer `await asyncio.sleep(1)` antes del primer `assistant.say()` con saludo inicial
    - _Requirements: 1.5, 2.5, 3.4, 3.5, 4.1, 4.4, 4.5, 5.5, 8.8, 10.4, 11.5, 14.2_
  - [x] 8.3 Registrar el worker con `WorkerOptions` y llamar `agents.cli.run_app`
    - _Requirements: 1.1, 1.5_

- [ ] 9. Checkpoint final — Integración completa
  - Verificar que `uv run python .\main.py dev` inicia el worker sin errores en PowerShell
  - Confirmar que el agente se conecta a LiveKit Cloud y responde en español
  - Asegurarse de que todas las tools están registradas y accesibles desde el LLM
  - Preguntar al usuario si hay dudas antes de dar por finalizada la implementación.

## Notes

- Las tareas marcadas con `*` son opcionales y pueden omitirse para un MVP más rápido
- Cada tarea referencia requisitos específicos para trazabilidad
- Los checkpoints aseguran validación incremental antes de continuar
- Autenticación Google Cloud via ADC (`gcloud auth application-default login`), no service account JSON
- Inicializar la base de datos en PowerShell: `Get-Content data\seed.sql | uv run python -c "import sqlite3,sys; conn=sqlite3.connect('data/deudores.db'); conn.executescript(sys.stdin.read()); conn.close()"`
