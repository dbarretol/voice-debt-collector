# Agente de Cobranzas por Voz

Agente conversacional de voz para gestión de cobranzas construido con **LiveKit Agents**, **Gemini** y **SQLite**. La voz puede ser de **LiveKit Inference** o de **Google Cloud**.

Valida la identidad del deudor antes de revelar deuda, ofrece opciones de regularización y permite:

- consultar deuda,
- calcular descuentos,
- registrar acuerdos,
- programar callbacks,
- escalar a un agente humano.

---

## Qué hace

El flujo principal del agente es:

1. saluda al cliente,
2. solicita los últimos 4 dígitos del DNI,
3. verifica la identidad y, si es correcta, recibe la deuda,
4. informa la deuda,
5. presenta opciones de pago,
6. propone el acuerdo, lo registra cuando el deudor lo confirma, o agenda una devolución de llamada,
7. escala a humano si detecta riesgo legal,
8. cuelga cuando el deudor no necesita nada más.

```mermaid
flowchart TD
    A[Inicio de llamada] --> B[Solicitar 4 dígitos del DNI]
    B --> C[verify_identity]
    C -->|ok, con la deuda| D[Informar la deuda]
    C -->|fallo| B
    D --> E[Presentar opciones]
    E --> F[Descuento / cuotas / promesa / callback]
    E --> G[Escalado legal]
    F --> H[end_call]
```

---

## Arquitectura

El sistema está dividido en módulos simples:

- **`main.py`**: entrypoint del worker de LiveKit.
- **`src/agent.py`**: define `CobranzaAgent` y expone las tools al LLM.
- **`src/prompt.py`**: construye el system prompt dinámico.
- **`src/session.py`**: mantiene el estado de la llamada.
- **`src/tools_logic.py`**: implementa reglas de negocio y persistencia.
- **`src/providers/`**: crea STT, TTS y LLM con patrón Factory. Cada uno se elige por separado.
- **`src/speech.py`**: escribe los montos con letras antes de enviarlos a la voz.
- **`src/diagnostics.py`**: comprueba la conexión a STT, LLM y TTS, y explica sus errores.
- **`src/config.yaml`**: configuración del agente, modelos y negocio.

```mermaid
flowchart LR
    A[LiveKit Worker<br/>main.py] --> B[AgentSession]
    B --> C[CobranzaAgent]
    C --> D[Prompt dinámico]
    C --> E[Tools]
    E --> F[Tools Logic]
    F --> G[CallSession]
    F --> H[(SQLite)]
    A --> I[Providers Factory]
    I --> J[STT]
    I --> K[TTS]
    I --> L[LLM]
```

---

## Estructura del proyecto

```bash
.
├── main.py
├── src/
│   ├── agent.py
│   ├── prompt.py
│   ├── session.py
│   ├── tools_logic.py
│   ├── dates.py
│   ├── diagnostics.py
│   ├── session_log.py
│   ├── speech.py
│   ├── config.yaml
│   └── providers/
│       ├── base.py
│       ├── factory.py
│       ├── google.py
│       └── livekit.py
├── scripts/
│   ├── reset_db.py
│   └── voice_samples.py
├── docs/
│   ├── pruebas-manuales.md
│   └── voces/
├── tests/
└── data/
    ├── deudores.db
    └── seed.sql
```

---

## Tools disponibles

El agente expone estas herramientas al modelo:

- `verify_identity`: si el DNI es correcto, devuelve también la deuda y el pago total con el descuento máximo. Así el agente responde tras el DNI con una petición menos al LLM.
- `get_debt_info`: vuelve a leer la deuda.
- `calculate_discount`: el pago total con otro porcentaje de descuento.
- `propose_payment_plan`: valida el acuerdo y devuelve un resumen, sin registrarlo. En las cuotas y la promesa, si el monto no cuadra con la deuda, propone el correcto.
- `confirm_payment_plan`: lo registra cuando el deudor lo confirma, en un turno posterior.
- `cancel_payment_plan`: anula el acuerdo de la llamada, para cambiarlo.
- `schedule_callback`: programa una llamada para otro día, cuando el deudor la pide para decidir. Las promesas de pago van como acuerdo.
- `escalate_to_human`: guarda el motivo en `derivaciones`, se despide con una frase fija y termina la llamada.
- `end_call`: se despide con una frase fija y termina la llamada, cuando el deudor no necesita nada más.

---

## Reglas clave de negocio

- No se revela información financiera sin verificación previa.
- El descuento máximo es **15%**, solo en el pago total y si se paga en **7 días** como máximo.
- Planes válidos:
  - `pago_total`
  - `3_cuotas`
  - `6_cuotas`
  - `promesa_pago`
- La `promesa_pago` no puede superar **15 días**.
- Un solo acuerdo por llamada. Se registra solo después de que el deudor responda a la propuesta; para cambiarlo, se anula y se propone otro.
- Si el deudor menciona temas legales, el caso se **escala inmediatamente**. Después de derivar no se registra nada más.

---

## Configuración

La configuración principal vive en `src/config.yaml`.

Ejemplo:

```yaml
agent:
  name: "agente-cobranzas"
  language: "es-419"
  demo_debtor_id: "deudor-001"
  preemptive_generation: false
  endpointing_min_delay: 0.6

providers:
  stt: "livekit"    # livekit | google
  tts: "livekit"    # livekit | google
  llm: "google"     # google

livekit:
  stt:
    model: "deepgram/nova-3"
    language: "es-419"
  tts:
    model: "inworld/inworld-tts-2"
    voice: "Diego"
    language: "es"

google:
  llm:
    auth: "api_key"   # api_key | vertex
    api_key:
      model: "gemini-3.5-flash-lite"
    vertex:
      model: "gemini-3.5-flash-lite"
      location: "global"

business:
  max_discount_percent: 15.0
  promise_max_days: 15
  discount_payment_max_days: 7

database:
  path: "data/deudores.db"
```

---

## Cómo ejecutar

### 1) Instalar dependencias

```bash
uv sync
```

### 2) Inicializar la base de datos

```bash
uv run python scripts/reset_db.py
```

Crea `data/deudores.db` desde `data/seed.sql`. Si ya existe, la borra antes: sirve también para dejarla como al principio.

### 3) Configurar variables de entorno

Copiar `.env.example` como `.env` y completar las tres variables de LiveKit. Las de Google dependen de los pasos 4 y 5.

### 4) Elegir la voz

Se elige con `providers.stt` y `providers.tts` en `src/config.yaml`, por separado. Si el proveedor elegido falla, el agente no cambia a otro por su cuenta.

| | `livekit` | `google` |
|---|---|---|
| Credenciales | Las de LiveKit del paso 3 | Una sesión de Google Cloud (ADC) |
| Límite | Créditos mensuales de LiveKit Inference. Al agotarse, las peticiones fallan | Facturación del proyecto |
| Modelo y voz | Sección `livekit` | Sección `google` |

Por defecto, `livekit` con la voz Diego. Para elegir otra, hay [muestras de cada voz](docs/voces/README.md) con su configuración.

Con `livekit` no hay que preparar nada más. Con `google` hace falta un proyecto con facturación:

```powershell
gcloud services enable speech.googleapis.com texttospeech.googleapis.com --project TU_PROYECTO
gcloud auth application-default login
gcloud auth application-default set-quota-project TU_PROYECTO
```

### 5) Elegir la conexión a Gemini

Se elige con `google.llm.auth` en `src/config.yaml`. Si el modo elegido falla, el agente no cambia al otro por su cuenta.

| | `api_key` | `vertex` |
|---|---|---|
| En `.env` | `GOOGLE_API_KEY`, creada en [AI Studio](https://aistudio.google.com/apikey) | `GOOGLE_CLOUD_PROJECT` |
| Además | Nada | La sesión de Google Cloud (ADC) del paso 4 y `gcloud services enable aiplatform.googleapis.com --project TU_PROYECTO` |
| Recomendado para | Desarrollo | Demo |

La capa gratuita de la API key tiene límites por minuto y por día. Con `agent.preemptive_generation: false` se gastan menos peticiones.

`agent.endpointing_min_delay` son los segundos de silencio que espera el agente antes de responder. Más bajo responde antes, pero puede cortar la frase si el texto del STT llega tarde.

### 6) Comprobar las conexiones

```bash
uv run python -m src.diagnostics
```

Hace una petición mínima de STT, LLM y TTS con los proveedores elegidos, sin iniciar el agente. Si algo falla, indica la causa y cómo corregirla. Con voz de LiveKit confirma que responde, pero no cuántos créditos quedan.

### 7) Ejecutar el agente

| Vía | Comando |
|---|---|
| Consola, con voz | `uv run python main.py console --log-level info` |
| Consola, escribiendo | `uv run python main.py console --text --log-level info` |
| LiveKit Cloud (Playground) | `uv run python main.py dev` |

La consola usa el micrófono y los altavoces del equipo, y guarda el log de cada sesión en `logs/`. Detalles en la [pauta de pruebas manuales](docs/pruebas-manuales.md#2-cómo-hablar-con-el-agente).

---

## Pruebas

```bash
uv run pytest
```

Usan un LLM simulado y una base de datos temporal: no necesitan credenciales, red ni `data/deudores.db`.

Para probar el agente hablando con él, sigue la [pauta de pruebas manuales](docs/pruebas-manuales.md). Sus fallos conocidos están en la [sección 4](docs/pruebas-manuales.md#4-fallos-conocidos).

---

## Problemas frecuentes

Para la mayoría de errores de configuración, `uv run python -m src.diagnostics` indica la causa y cómo corregirla. Además:

- **El agente no encuentra al deudor en el Playground de LiveKit.** El Playground crea salas con nombres al azar. Por eso el deudor se fija con `agent.demo_debtor_id` en `src/config.yaml` (`deudor-001` a `deudor-005`).
- **STT de Google: idioma o modelo no admitido.** `latest_long` y `latest_short` no admiten `es-419`: usar `chirp_2` o `chirp_3`. Estos modelos son regionales y no existen en `global`, así que `google.stt_location` debe ser una región, por ejemplo `us-central1`.
- **TTS de Google: «only Chirp 3: HD voices are supported for streaming synthesis».** El agente sintetiza en streaming, y eso solo lo admiten las voces Chirp 3 HD (`es-US-Chirp3-HD-*`). Las de Gemini TTS no sirven aquí.
- **Gemini: modelo no encontrado (404) aunque aparece en la lista.** Algunos modelos en vista previa se listan pero el proyecto no tiene acceso. Usar un modelo estable.

---

## Notas técnicas

- `main.py` valida antes de iniciar las variables de LiveKit y las de los proveedores elegidos.
- Si Gemini corta una respuesta, el agente se disculpa y repite la frase interrumpida. Si no responde, usa una frase fija.
- Al terminar cada llamada, el log indica cuántas peticiones se hicieron al LLM.
- El log incluye cada turno de la conversación con sus tiempos. Los números que dice el deudor se ocultan hasta verificar su identidad, y los dígitos del DNI nunca se escriben.
- `main.py console` guarda además el log de la sesión en `logs/consola-AAAA-MM-DD_HH-MM-SS.log` (no se sube a Git).
- El saludo es fijo, sin pasar por el LLM: sale al instante y no menciona la deuda.
- Los montos se envían a la voz escritos con letras (`S/ 850.50` → «ochocientos cincuenta soles con cincuenta céntimos»), porque muchas voces los leen mal en cifras.
- Los providers de STT/TTS/LLM se construyen con **Factory Pattern** (`src/providers/`).
- La carga del deudor y la creación de providers ocurre en paralelo para reducir latencia.
- Las reglas de negocio las aplica el código, no el prompt: tras 3 intentos fallidos se bloquea la verificación; los descuentos van de 0 al máximo configurado; en las cuotas y la promesa el monto se corrige para que cuadre con la deuda; no se aceptan fechas pasadas; el acuerdo se registra solo en un turno posterior a la propuesta, y el mismo acuerdo o la misma llamada no se guardan dos veces.
- Al derivar o al terminar con `end_call`, el agente dice una despedida fija y cierra la sesión. En el Playground sale de la sala; en la consola apaga el micrófono y el altavoz.
- Con `auth: vertex`, Gemini empieza a responder en 1 a 1,2 s; con la API key gratuita, en 5 a 7,5 s en horas de carga, con algún timeout (medido el 2026-12-17).

---

## Referencias

- LiveKit + Google STT: https://docs.livekit.io/agents/models/stt/google/
- Google Speech-to-Text languages: https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages
- Google transcription models: https://docs.cloud.google.com/speech-to-text/docs/transcription-model
- LiveKit + Gemini LLM: https://docs.livekit.io/agents/models/llm/gemini/
- Gemini models: https://ai.google.dev/gemini-api/docs/models/gemini
- LiveKit + Google TTS: https://docs.livekit.io/agents/models/tts/google/
- Google TTS voices: https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types

---