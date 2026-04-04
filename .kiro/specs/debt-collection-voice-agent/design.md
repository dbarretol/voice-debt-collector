# Diseño Técnico: Agente de Voz para Gestión de Cobranzas

## Overview

El sistema es un **agente de voz conversacional en español** que atiende llamadas de cobranza sobre LiveKit Cloud. El agente verifica la identidad del deudor, consulta su información de deuda en SQLite, calcula descuentos, registra acuerdos de pago, agenda callbacks y escala a humano ante situaciones legales.

El stack es:
- **Runtime**: Python 3.12, LiveKit Agents SDK
- **Transporte de audio**: LiveKit Cloud (WebRTC), cliente en `meet.livekit.io`
- **STT/TTS/LLM**: Google Cloud (Speech-to-Text Streaming, Text-to-Speech, Vertex AI)
- **VAD**: Silero VAD + Turn Detector (desacoplados del provider de IA)
- **Base de datos**: SQLite local (`data/deudores.db`)
- **Gestión de dependencias**: `uv`
- **Entorno**: Windows / PowerShell

El agente se lanza con un solo comando:
```powershell
uv run python .\main.py dev
```

---

## Architecture

### Diagrama de componentes

```mermaid
graph TD
    subgraph LiveKit Cloud
        LK[LiveKit Server / WebRTC]
    end

    subgraph Cliente
        Browser[meet.livekit.io]
    end

    subgraph Worker Process
        Main[main.py\nWorker + entrypoint]
        Session[session.py\nCallSession]
        Prompt[prompt.py\nSystem Prompt]
        Tools[tools.py\nTools LLM]
        Factory[providers/factory.py\nProviderFactory]
        Base[providers/base.py\nInterfaces abstractas]
        Google[providers/google.py\nGoogle STT/TTS/LLM]
        DB[(data/deudores.db\nSQLite)]
        Config[config.yaml + .env]
    end

    Browser -->|WebRTC audio| LK
    LK -->|JobContext| Main
    Main --> Session
    Main --> Factory
    Factory --> Google
    Google -.->|implementa| Base
    Session --> DB
    Tools --> DB
    Main --> Prompt
    Main --> Tools
    Config --> Main
    Config --> Factory
```

### Flujo de una llamada

```mermaid
sequenceDiagram
    participant D as Deudor (browser)
    participant LK as LiveKit Cloud
    participant W as Worker
    participant CS as CallSession
    participant LLM as LLM (Vertex AI)
    participant T as Tools

    D->>LK: Conecta a sala
    LK->>W: JobContext (room_name)
    W->>CS: Carga deudor desde SQLite
    W->>LLM: Inicia VoicePipelineAgent con system prompt
    W-->>D: Saludo inicial (await 1s)
    loop Conversación
        D->>W: Audio
        W->>LLM: Transcripción (STT)
        LLM->>T: Invoca tool si necesario
        T-->>LLM: Resultado dict
        LLM->>W: Respuesta texto
        W-->>D: Audio (TTS)
    end
    alt Trigger de escalado
        LLM->>T: escalate_to_human()
        W-->>D: "Será transferido a un especialista"
    end
```

### Decisiones de diseño

| Decisión | Alternativa descartada | Razón |
|---|---|---|
| SQLite local | PostgreSQL / Redis | Sin infraestructura adicional, funciona en Windows sin Docker |
| Abstracción `providers/base.py` | Acoplamiento directo a Google | Permite agregar providers futuros sin tocar lógica de negocio |
| `config.yaml` + `.env` | Solo variables de entorno | Separa configuración estructural (yaml) de secretos (env) |
| Silero VAD desacoplado | VAD del provider | Independencia del provider de IA para detección de voz |
| `meet.livekit.io` como cliente | Frontend propio | Elimina necesidad de servidor web adicional |

---

## Components and Interfaces

### `main.py` — Worker entrypoint

Responsabilidades:
- Llamar `load_dotenv()` al inicio
- Leer `config.yaml`
- Validar variables de entorno requeridas
- Registrar el worker con LiveKit
- Definir `async def entrypoint(ctx: JobContext)`
- Instanciar `CallSession`, `ProviderFactory`, `VoicePipelineAgent`
- Hacer `await asyncio.sleep(1)` antes del primer `assistant.say()`

### `session.py` — CallSession

```python
class CallSession:
    deudor_id: str
    deudor_data: dict | None
    identity_verified: bool
    identity_attempts: int

    async def load_debtor(self, room_name: str) -> None: ...
    def is_verified(self) -> bool: ...
    def record_failed_attempt(self) -> int: ...  # retorna intentos acumulados
```

- Carga el deudor desde SQLite usando `room_name` como `deudor_id`
- Mantiene estado de verificación durante la sesión
- Si no encuentra deudor, establece `deudor_data = None`

### `prompt.py` — System Prompt

```python
def build_system_prompt(session: CallSession) -> str: ...
```

Inyecta en el prompt:
- Nombre del deudor (si está verificado)
- Políticas de negocio (descuento máximo 15%, planes disponibles)
- Triggers de escalado
- Instrucciones de tono y comportamiento
- Estado de verificación de identidad

### `tools.py` — Tools del LLM

Todas las tools son `async def` y retornan `dict`.

| Tool | Parámetros | Descripción |
|---|---|---|
| `get_debt_info(deudor_id: str)` | `deudor_id` | Consulta tabla `deudores` |
| `calculate_discount(monto_total: float, porcentaje_descuento: float)` | monto, porcentaje | Calcula descuento ≤ 15% |
| `register_payment_plan(deudor_id, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago)` | ver req. 8 | Inserta en tabla `acuerdos` |
| `schedule_callback(deudor_id, fecha, motivo)` | ver req. 9 | Inserta en tabla `callbacks` |
| `escalate_to_human(deudor_id, motivo)` | deudor_id, motivo | Registra escalado, retorna `{escalado: true}` |

### `providers/base.py` — Interfaces abstractas

```python
from abc import ABC, abstractmethod

class BaseSTT(ABC):
    @abstractmethod
    def create(self) -> Any: ...  # retorna instancia compatible con LiveKit

class BaseTTS(ABC):
    @abstractmethod
    def create(self) -> Any: ...

class BaseLLM(ABC):
    @abstractmethod
    def create(self) -> Any: ...
```

### `providers/google.py` — Implementación Google Cloud

Implementa `BaseSTT`, `BaseTTS`, `BaseLLM` usando los plugins oficiales de LiveKit.

**GoogleSTT** — instancia `livekit.plugins.google.STT` con:
```python
livekit.plugins.google.STT(
    languages="es-419",          # idioma principal; acepta lista para multilingual
    detect_language=False,       # fijo en español, no necesitamos detección automática
    interim_results=True,        # resultados parciales para baja latencia
    punctuate=True,              # puntuación automática
    model="latest_long",         # modelo recomendado para conversación larga
    location="global",           # leído desde config.yaml (google.location)
    min_confidence_threshold=0.65,
    use_streaming=True,          # streaming obligatorio para voz en tiempo real
    # credentials_info y credentials_file NO se pasan → usa ADC automáticamente
)
```
Nota: al no pasar `credentials_info` ni `credentials_file`, el plugin llama internamente a `gauth_default()` (ADC). Si ADC no está configurado, lanza `ValueError` descriptivo — no requiere manejo adicional en nuestro código.

**GoogleTTS** — instancia `livekit.plugins.google.TTS` con voz en español (`es-ES` o `es-419`), leída desde `config.yaml`.

**GoogleLLM** — instancia `livekit.plugins.google.LLM` con modelo y location leídos desde `config.yaml` (`google.llm_model`, `google.location`).

### `providers/factory.py` — ProviderFactory

```python
def get_providers(config: dict) -> tuple[BaseSTT, BaseTTS, BaseLLM]:
    provider = config["provider"]
    if provider == "google":
        return GoogleSTT(), GoogleTTS(), GoogleLLM(config)
    raise ValueError(f"Provider no registrado: {provider}")
```

---

## Data Models

### SQLite Schema

```sql
CREATE TABLE IF NOT EXISTS deudores (
    id                TEXT PRIMARY KEY,
    nombre            TEXT,
    dni               TEXT,          -- últimos 4 dígitos
    monto_total       REAL,
    dias_mora         INTEGER,
    intentos_contacto INTEGER,
    ultimo_pago       TEXT           -- ISO 8601 o NULL
);

CREATE TABLE IF NOT EXISTS acuerdos (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    deudor_id         TEXT,
    tipo_plan         TEXT,          -- pago_total | 3_cuotas | 6_cuotas | promesa_pago
    monto_cuota       REAL,
    num_cuotas        INTEGER,
    fecha_primer_pago TEXT,          -- ISO 8601
    created_at        TEXT           -- ISO 8601
);

CREATE TABLE IF NOT EXISTS callbacks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    deudor_id  TEXT,
    fecha      TEXT,                 -- ISO 8601
    motivo     TEXT,
    created_at TEXT                  -- ISO 8601
);
```

### Modelos Python (dicts de retorno de tools)

**`get_debt_info` → éxito:**
```python
{
    "nombre": str,
    "monto_total": float,
    "dias_mora": int,
    "intentos_contacto": int,
    "ultimo_pago": str | None
}
```

**`calculate_discount` → éxito:**
```python
{
    "monto_original": float,
    "descuento_aplicado": float,
    "monto_final": float
}
```

**`register_payment_plan` → éxito:**
```python
{
    "acuerdo_id": int,
    "deudor_id": str,
    "tipo_plan": str,
    "monto_cuota": float,
    "num_cuotas": int,
    "fecha_primer_pago": str
}
```

**`schedule_callback` → éxito:**
```python
{
    "callback_id": int,
    "deudor_id": str,
    "fecha": str,
    "motivo": str
}
```

**`escalate_to_human` → siempre:**
```python
{
    "escalado": True,
    "motivo": str
}
```

**Cualquier tool → error:**
```python
{"error": str}
```

### Configuración (`config.yaml`)

```yaml
agent:
  name: "agente-cobranzas"
  language: "es-419"
  greeting_delay_seconds: 1

provider: "google"

google:
  stt_language: "es-419"
  stt_model: "latest_long"       # opciones: latest_long, latest_short, chirp, chirp_2, chirp_3
  stt_location: "global"         # usar región específica si se necesita latencia menor
  tts_language: "es-ES"
  llm_model: "gemini-2.0-flash-001"
  llm_location: "us-central1"

business:
  max_discount_percent: 15.0
  valid_payment_plans:
    - "pago_total"
    - "3_cuotas"
    - "6_cuotas"
    - "promesa_pago"
  promise_max_days: 15

database:
  path: "data/deudores.db"
```

### Variables de entorno (`.env.example`)

La autenticación con Google Cloud se realiza via **Application Default Credentials (ADC)**, no con service account JSON. Antes de correr el agente ejecutar una vez:

```powershell
gcloud auth application-default login
```

```
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=your_api_key
LIVEKIT_API_SECRET=your_api_secret
GOOGLE_CLOUD_PROJECT=your-gcp-project-id
```

