# Agente de cobranzas por voz

Agente de voz que llama a un deudor, verifica su identidad y negocia con él un acuerdo de pago, en español. Está construido con [LiveKit Agents](https://docs.livekit.io/agents/), [Gemini](https://ai.google.dev/gemini-api/docs) y SQLite.

Es una demo: el banco (AnonyBank) y los deudores son ficticios.

**Versión actual:** `0.1.0`, que funciona por la consola o con el Playground de LiveKit Cloud. La [página web](frontend/README.md) es posterior y aún no está en una versión publicada.

## Contenido

- [Ejemplo de llamada](#ejemplo-de-llamada)
- [Cómo funciona](#cómo-funciona)
- [Inicio rápido](#inicio-rápido)
- [Configuración](#configuración)
- [Reglas de negocio](#reglas-de-negocio)
- [Herramientas del agente](#herramientas-del-agente)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Pruebas](#pruebas)
- [Problemas frecuentes](#problemas-frecuentes)
- [Notas técnicas](#notas-técnicas)
- [Referencias](#referencias)

---

## Ejemplo de llamada

Una llamada típica con el deudor de prueba `deudor-001`, resumida:

> **Agente:** Buenas tardes, Carlos Mendoza. Le saluda el asistente virtual de AnonyBank. Para verificar su identidad, ¿me indica los últimos 4 dígitos de su DNI?<br>
> **Deudor:** Cuatro, ocho, dos, uno.<br>
> **Agente:** Gracias, Carlos. Su deuda es de ochocientos cincuenta soles. Puede pagarla completa con hasta un 15 % de descuento, en 3 o 6 cuotas, o con una promesa de pago. ¿Cuál le conviene?<br>
> **Deudor:** Prefiero seis cuotas, empezando el domingo.<br>
> **Agente:** Serían 6 cuotas de ciento cuarenta y un soles con sesenta y siete céntimos, la primera el domingo 20 de diciembre. ¿Me confirma este acuerdo?<br>
> **Deudor:** Sí, confirmo.<br>
> **Agente:** Listo, su acuerdo quedó registrado. ¿Hay algo más en lo que pueda ayudarle?<br>
> **Deudor:** No, adiós.<br>
> **Agente:** Gracias por su tiempo. Hasta luego.

El saludo no menciona la deuda: eso solo pasa tras verificar la identidad. Si el deudor menciona a un abogado o una demanda, el agente deriva la llamada a un asesor humano.

---

## Cómo funciona

### Componentes

El deudor habla; el STT pasa su voz a texto, Gemini decide qué responder y qué herramienta usar, y el TTS convierte la respuesta en voz. Las reglas de negocio no dependen de Gemini: las aplican las herramientas, en el código.

```mermaid
flowchart LR
    D((Deudor)) -- voz --> STT
    subgraph Agente["Agente (LiveKit Agents)"]
        STT[STT<br/>voz a texto] --> LLM[Gemini<br/>conversación]
        LLM --> TTS[TTS<br/>texto a voz]
        LLM <--> H[Herramientas<br/>reglas de negocio]
    end
    TTS -- voz --> D
    H <--> DB[(SQLite<br/>deudores y acuerdos)]
```

La [página web](frontend/README.md) muestra la llamada mientras ocurre: el deudor se elige de una lista, la transcripción sale como un acta y un expediente se va llenando con lo que el agente averigua, hasta la constancia del resultado. El agente le envía el expediente por LiveKit, sin el DNI.

STT y TTS pueden ser de **LiveKit Inference** o de **Google Cloud**; Gemini se usa con **API key** o con **Vertex AI**. Cada uno se elige en `src/config.yaml`.

### Flujo de la llamada

```mermaid
flowchart TD
    A[Saludo fijo:<br/>pide los 4 últimos dígitos del DNI] --> B{¿DNI correcto?}
    B -- No, menos de 3 intentos --> A
    B -- No, 3 intentos --> X[Deriva a un asesor<br/>y termina la llamada]
    B -- Sí --> C[Informa la deuda<br/>y las opciones de pago]
    C --> E[El deudor elige opción y fecha]
    E --> F[El agente propone el acuerdo<br/>y lee el resumen]
    F -- El deudor confirma --> G[(Acuerdo registrado)]
    F -- Cambia de opinión --> E
    G --> H{¿Algo más?}
    H -- Cambia de opinión --> E
    H -- No --> Z[Despedida y fin de la llamada]
    C -. Menciona abogado o demanda .-> X
    C -. Pide que lo llamen otro día .-> CB[(Llamada programada)]
    CB --> H
```

### Cómo se registra un acuerdo

Un acuerdo se guarda en dos pasos, para que Gemini no lo registre sin la respuesta del deudor: la propuesta no guarda nada, y la confirmación solo se acepta en un turno posterior y si el deudor oyó el resumen completo. Si lo interrumpió, el agente se lo repite y vuelve a preguntar.

```mermaid
sequenceDiagram
    actor D as Deudor
    participant G as Gemini
    participant H as Herramientas
    participant DB as SQLite
    D->>G: «Seis cuotas, desde el domingo»
    G->>H: propose_payment_plan(6_cuotas, 141.67, 6, 2026-12-20)
    H-->>G: Resumen (corrige el monto si no cuadra)
    G->>D: «Serían 6 cuotas de… ¿Me lo confirma?»
    D->>G: «Sí, confirmo»
    G->>H: confirm_payment_plan()
    H->>DB: Guarda el acuerdo
    H-->>G: Acuerdo registrado
    G->>D: «Listo. ¿Algo más?»
```

---

## Inicio rápido

### Requisitos

- Python 3.12 o superior y [uv](https://docs.astral.sh/uv/).
- Una cuenta de [LiveKit Cloud](https://cloud.livekit.io): su plan gratuito incluye la voz de LiveKit Inference.
- Una API key de Gemini, creada en [AI Studio](https://aistudio.google.com/apikey). La capa gratuita basta para probar.

Para la página web, además, [Node.js](https://nodejs.org) 24 o posterior.

Google Cloud solo hace falta para la voz de Google o para Gemini con Vertex AI (ver [Configuración](#configuración)).

### Pasos

1. **Instalar las dependencias:**
   ```bash
   uv sync
   ```
2. **Crear la base de datos** de prueba (`data/deudores.db`, con 5 deudores ficticios). Se puede repetir para dejarla como al principio:
   ```bash
   uv run python scripts/reset_db.py
   ```
3. **Configurar las claves:** copiar `.env.example` como `.env` y completar `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` y `GOOGLE_API_KEY`.
4. **Comprobar las conexiones.** Hace una petición mínima a STT, Gemini y TTS y, si algo falla, dice la causa y cómo corregirla:
   ```bash
   uv run python -m src.diagnostics
   ```
5. **Hablar con el agente:**

   | Vía | Comando |
   |---|---|
   | Página web | `uv run python scripts/start.py` levanta el agente y la página; abrir http://localhost:3000 cuando salga `registered worker` (ver [`frontend/README.md`](frontend/README.md)) |
   | Consola, con voz | `uv run python main.py console --log-level info` |
   | Consola, escribiendo | `uv run python main.py console --text --log-level info` |
   | LiveKit Cloud | `uv run python main.py dev` y abrir el [Playground](https://agents-playground.livekit.io) con el mismo proyecto |

   Con voz, mejor con auriculares: si el micrófono capta al agente, este puede interrumpirse solo. Para salir de la consola, Ctrl+C.

En la página web el deudor se elige de una lista. En la consola y el Playground, con `agent.demo_debtor_id` en `src/config.yaml`. La [guía de pruebas manuales](docs/pruebas-manuales.md) tiene casos para probar, y el [guion de la demo](docs/guion-demo.md), los pasos para mostrarla.

### Deudores de prueba

Son ficticios y están en `data/seed.sql`. El agente pide los últimos 4 dígitos del DNI antes de hablar de la deuda.

| Id | Nombre | DNI (últimos 4) | Deuda | Mora |
|---|---|---|---|---|
| `deudor-001` | Carlos Mendoza | 4821 | S/ 850.00 | 15 días |
| `deudor-002` | Ana Quispe | 3374 | S/ 3,200.50 | 45 días |
| `deudor-003` | Roberto Flores | 9102 | S/ 12,750.00 | 90 días |
| `deudor-004` | María Villanueva | 6659 | S/ 450.75 | 7 días |
| `deudor-005` | Jorge Castillo | 2287 | S/ 28,000.00 | 180 días |

---

## Configuración

Todo se configura en `src/config.yaml`; las claves van en `.env`.

### Voz

Se elige con `providers.stt` y `providers.tts`, por separado. Si el proveedor elegido falla, el agente no cambia a otro por su cuenta.

| | `livekit` (por defecto) | `google` |
|---|---|---|
| Credenciales | Las de LiveKit de `.env` | Una sesión de Google Cloud (ADC) |
| Costo | Créditos mensuales de LiveKit Inference; al agotarse, las peticiones fallan | Facturación del proyecto de Google Cloud |
| Modelo y voz | Sección `livekit` | Sección `google` |

La voz por defecto es Diego, de Inworld. Hay [muestras de otras voces](docs/voces/README.md) con su configuración.

Para la voz de Google hace falta un proyecto con facturación:

```bash
gcloud services enable speech.googleapis.com texttospeech.googleapis.com --project TU_PROYECTO
gcloud auth application-default login
gcloud auth application-default set-quota-project TU_PROYECTO
```

### Gemini

Se elige con `google.llm.auth`. Para usar Vertex sin editar la configuración, en esa ejecución:

```bash
uv run python scripts/start.py --vertex      # agente y página
uv run python -m src.diagnostics --vertex    # solo comprobar la conexión
```

Si el modo elegido falla, el agente no cambia al otro por su cuenta.

| | `api_key` (por defecto) | `vertex` |
|---|---|---|
| En `.env` | `GOOGLE_API_KEY` | `GOOGLE_CLOUD_PROJECT` |
| Además | Nada | La sesión de Google Cloud (ADC) de arriba y `gcloud services enable aiplatform.googleapis.com --project TU_PROYECTO` |
| Tiempo hasta que empieza a responder | De 5 a 7,5 s en horas de carga, con la capa gratuita | De 1 a 1,2 s |
| Para | Desarrollo, sin costo | Demo, con costo bajo |

Los tiempos se midieron con `gemini-3.5-flash-lite`, el modelo por defecto.

### Otras opciones

```yaml
agent:
  demo_debtor_id: "deudor-001"   # deudor de la consola y el Playground: deudor-001 a deudor-005
  preemptive_generation: false   # true responde antes, pero gasta más peticiones
  endpointing_min_delay: 0.6     # segundos de silencio antes de responder

business:
  max_discount_percent: 15.0     # descuento máximo del pago total
  discount_payment_max_days: 7   # días para pagar con descuento
  promise_max_days: 15           # plazo máximo de la promesa de pago

database:
  path: "data/deudores.db"
```

Con un `endpointing_min_delay` más bajo el agente responde antes, pero puede cortar al deudor si el texto del STT llega tarde.

---

## Reglas de negocio

- No se dice nada de la deuda hasta verificar la identidad. Tras 3 DNI equivocados se bloquea la verificación y se deriva la llamada.
- Opciones de pago:

  | Plan | Monto | Plazo |
  |---|---|---|
  | `pago_total` | La deuda, con hasta 15 % de descuento | Para el descuento, 7 días como máximo |
  | `3_cuotas` / `6_cuotas` | La deuda en partes iguales, sin intereses ni descuento | La primera cuota, en la fecha que elija el deudor |
  | `promesa_pago` | La deuda completa, sin descuento | 15 días como máximo |

- No se aceptan fechas pasadas. En las cuotas y la promesa, si el monto pedido no cuadra con la deuda, se propone el correcto.
- Un solo acuerdo por llamada. Se registra solo cuando el deudor confirma la propuesta; si interrumpió el resumen, se le repite completo antes de registrar. Para cambiarlo, se anula y se propone otro.
- Si el deudor menciona un abogado, una demanda u otra acción legal, la llamada se deriva de inmediato. Después no se registra nada más.

---

## Herramientas del agente

Gemini no escribe en la base de datos: usa estas herramientas, que validan cada regla.

| Herramienta | Qué hace |
|---|---|
| `verify_identity` | Verifica los 4 últimos dígitos del DNI. Si son correctos, devuelve también la deuda y el pago total con el descuento máximo. |
| `get_debt_info` | Vuelve a leer la deuda. |
| `calculate_discount` | Calcula el pago total con otro porcentaje de descuento. |
| `propose_payment_plan` | Valida el acuerdo y devuelve un resumen para leérselo al deudor. No lo registra. |
| `confirm_payment_plan` | Registra el acuerdo propuesto, solo en un turno posterior a la propuesta. Si el deudor no oyó el resumen completo, lo repite en vez de registrar. |
| `cancel_payment_plan` | Anula el acuerdo de la llamada, propuesto o registrado. |
| `schedule_callback` | Programa una llamada para otro día, cuando el deudor la pide para decidir. |
| `escalate_to_human` | Guarda el motivo en `derivaciones`, se despide con una frase fija y termina la llamada. |
| `end_call` | Se despide con una frase fija y termina la llamada, cuando el deudor no necesita nada más. |

---

## Estructura del proyecto

```text
.
├── main.py                  # arranca el agente (consola o LiveKit Cloud)
├── src/
│   ├── agent.py             # el agente y sus herramientas
│   ├── prompt.py            # instrucciones para Gemini, con la fecha y las reglas
│   ├── tools_logic.py       # reglas de negocio y acceso a la base
│   ├── session.py           # estado de la llamada
│   ├── expediente.py        # lo que la página muestra de la llamada
│   ├── dates.py             # fechas en español
│   ├── speech.py            # montos escritos con letras para la voz
│   ├── session_log.py       # log de cada sesión (consola o dev)
│   ├── diagnostics.py       # comprobador de conexiones
│   ├── config.yaml          # configuración
│   ├── config.py            # la lee y aplica --vertex
│   └── providers/           # STT, TTS y LLM de cada proveedor
├── frontend/                # página web (Next.js): elegir deudor, llamada y constancia
├── scripts/
│   ├── reset_db.py          # crea la base de prueba
│   ├── start.py             # levanta el agente y la página
│   └── voice_samples.py     # genera las muestras de voz
├── data/
│   └── seed.sql             # tablas y deudores ficticios (la base se genera)
├── docs/
│   ├── guion-demo.md        # pasos para mostrar la demo
│   ├── pruebas-manuales.md  # cómo probar el agente hablando con él
│   └── voces/               # muestras de cada voz
└── tests/                   # pruebas automáticas
```

---

## Pruebas

```bash
uv run pytest
```

Usan un LLM simulado y una base de datos temporal: no necesitan claves, red ni `data/deudores.db`. Cubren cada regla de negocio y el comportamiento del agente cuando Gemini falla.

Para probar cómo conversa, cómo suena y si entiende lo que se le dice, está la [guía de pruebas manuales](docs/pruebas-manuales.md), con casos y sus resultados esperados. Sus [fallos conocidos](docs/pruebas-manuales.md#4-fallos-conocidos) son menores.

---

## Problemas frecuentes

Para la mayoría de errores de configuración, `uv run python -m src.diagnostics` indica la causa y cómo corregirla. Además:

- **El agente no encuentra al deudor en el Playground.** El Playground crea salas con nombres al azar y no dice qué deudor elegir; por eso usa `agent.demo_debtor_id`. La página web sí lo manda.
- **La página dice «No hay deudores de prueba».** Falta `data/deudores.db`: crearla con `uv run python scripts/reset_db.py`.
- **La página dice «El agente no respondió».** El agente no está en marcha o no se registró en LiveKit: arrancar con `uv run python scripts/start.py` y esperar `registered worker` en las líneas `[agente]`.
- **`pnpm` no se reconoce como comando.** Solo hace falta para usar la página a mano; `scripts/start.py` funciona sin él. Instalarlo con `npm install -g pnpm@9.15.9`, o anteponer `npx pnpm@9.15.9` a cada comando.
- **El agente tarda mucho en responder.** Con la API key gratuita es normal en horas de carga. Con Vertex (`--vertex`) responde en 2 a 5 s.
- **STT de Google: idioma o modelo no admitido.** `latest_long` y `latest_short` no admiten `es-419`: usar `chirp_2` o `chirp_3`. Son modelos regionales, así que `google.stt_location` debe ser una región, por ejemplo `us-central1`.
- **TTS de Google: «only Chirp 3: HD voices are supported for streaming synthesis».** El agente sintetiza en streaming, y eso solo lo admiten las voces Chirp 3 HD (`es-US-Chirp3-HD-*`).
- **Gemini: modelo no encontrado (404) aunque aparece en la lista.** Algunos modelos en vista previa se listan, pero el proyecto no tiene acceso. Usar un modelo estable.

---

## Notas técnicas

- **Saludo fijo:** lo escribe el código, no Gemini. Sale al instante, no se puede interrumpir y no menciona la deuda.
- **Montos:** se envían a la voz escritos con letras (`S/ 850.50` → «ochocientos cincuenta soles con cincuenta céntimos»), porque muchas voces los leen mal en cifras.
- **Fechas:** las instrucciones de Gemini incluyen los próximos 15 días con el nombre de cada uno, para que no se equivoque de día de la semana.
- **Fallos de Gemini:** si corta una respuesta, el agente se disculpa y repite la frase. Si no responde, dice una frase fija.
- **Fin de la llamada:** al derivar o con `end_call`, el agente dice una despedida fija y cierra la sesión. En LiveKit Cloud sale de la sala; en la consola apaga el micrófono y el altavoz.
- **Logs:** cada turno queda en el log con sus tiempos y, al final, el número de peticiones a Gemini. Los números que dice el deudor se ocultan hasta verificarlo, y los dígitos del DNI nunca se escriben. Cada sesión se guarda además en `logs/`, fuera de Git: `consola-AAAA-MM-DD_HH-MM-SS.log` con `console` y `dev-AAAA-MM-DD_HH-MM-SS.log` con `dev`.
- **Arranque:** `main.py` comprueba antes de empezar que están las variables que necesitan los proveedores elegidos. Los módulos se cargan antes de aceptar llamadas, para que la primera no espere. En cada llamada, el deudor y los proveedores se cargan en paralelo.

---

## Referencias

- LiveKit Agents: https://docs.livekit.io/agents/
- LiveKit + Gemini: https://docs.livekit.io/agents/models/llm/gemini/
- LiveKit + Google STT: https://docs.livekit.io/agents/models/stt/google/
- LiveKit + Google TTS: https://docs.livekit.io/agents/models/tts/google/
- Modelos de Gemini: https://ai.google.dev/gemini-api/docs/models/gemini
- Idiomas de Google Speech-to-Text: https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages
- Modelos de transcripción de Google: https://docs.cloud.google.com/speech-to-text/docs/transcription-model
- Voces de Google TTS: https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types
