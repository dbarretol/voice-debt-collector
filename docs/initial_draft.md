## Detalles iniciales - agente gestor de deudas y cobranza

Construye un **agente de voz conversacional en español para gestión de cobranzas**, con una arquitectura modular y preparada para soportar múltiples providers en el futuro.

### Requisitos principales

#### Stack obligatorio
- **Python 3.11 o mayor**
- **LiveKit Agents SDK**
- **LiveKit Cloud** como servidor WebRTC
- **SQLite local** como base de datos
- **Cliente de audio:** navegador usando **meet.livekit.io**
- **Servicios de IA exclusivamente de Google Cloud**
- La arquitectura debe estar organizada para que en el futuro sea fácil agregar otros providers además de Google Cloud

#### Restricciones obligatorias
- **No usar AWS**
- **No usar Docker**
- **No usar Redis**
- **No usar PostgreSQL**
- **No crear frontend propio**
- **No agregar servidores adicionales**
- Todo debe correr con un solo comando local
- Las credenciales deben ir en `.env`
- El proyecto debe funcionar en **Windows con PowerShell**
- Para instalar dependencias se debe usar **`uv add`**
- Todos los comandos e instrucciones deben estar escritos para **PowerShell**. No usar bash, `rm`, ni comandos de Linux/macOS

---

### Servicios de Google Cloud a usar

Usa únicamente servicios de Google Cloud para los componentes de voz e IA:

- **STT:** Google Cloud Speech-to-Text Streaming
- **TTS:** Google Cloud Text-to-Speech
- **LLM:** un modelo de Google vía Vertex AI
- Si hace falta VAD, usar una opción compatible con LiveKit y mantenerla desacoplada del provider de IA (como silero, turn-detector y noise-cancellation)

---

### Objetivo técnico

Crear un agente de voz para cobranzas en español que:

1. Atienda llamadas conversacionales
2. Verifique identidad antes de revelar información sensible
3. Consulte datos del deudor en SQLite
4. Pueda registrar acuerdos de pago
5. Pueda agendar devolución de llamada
6. Pueda escalar a humano en casos legales o sensibles
7. Mantenga una arquitectura limpia, modular y extensible para soportar otros providers en el futuro

---

### Archivos a crear

Genera exactamente estos archivos:

- `main.py` → entrypoint del worker LiveKit
- `prompt.py` → system prompt con inyección de contexto del deudor
- `tools.py` → 4 herramientas:
  - `get_debt_info`
  - `register_payment_plan`
  - `schedule_callback`
  - `escalate_to_human`
- `session.py` → `CallSession` con carga de deudor desde SQLite
- `providers/` → capa modular para aislar integración con Google Cloud y permitir agregar otros providers luego
- `data/seed.sql` → schema + 5 deudores de prueba
- `.env.example`
- pero prioriza flujo con `uv`y `pyproject.toml` si lo necesitas para manejar dependencias con `uv`

El agente se debe lanzar con:

```powershell
uv run python .\main.py dev
```

---

### Reglas de arquitectura

La implementación debe seguir estas reglas:

#### 1. Arquitectura desacoplada por provider
Organiza el proyecto para que STT, TTS y LLM no queden acoplados directamente a Google Cloud dentro de toda la app.

Se espera una estructura tipo:

- una capa de abstracción o factory para providers
- implementación actual para Google Cloud
- posibilidad futura de agregar otros providers sin reescribir la lógica de negocio

Ejemplo conceptual:
- `providers/base.py`
- `providers/google.py`
- `providers/factory.py`

No hace falta sobreingeniería, pero sí una separación clara entre:
- lógica del agente
- lógica de negocio
- integración con provider de IA

#### 2. Base de datos
- Usar solo **SQLite local**
- Archivo de base: `data/deudores.db`
- No usar conexiones globales
- Abrir y cerrar conexión dentro de cada función
- Usar parámetros `?` en SQL, nunca f-strings

#### 3. Cliente y ejecución
- El cliente de audio será **meet.livekit.io**
- No crear frontend custom
- No usar Docker
- No depender de infraestructura adicional

#### 4. Entorno e instalación
- Usar `from dotenv import load_dotenv` y llamar `load_dotenv()` al inicio de `main.py`
- Las instrucciones de instalación deben usar **PowerShell**
- La instalación de dependencias debe usar **`uv add`**
- No usar `pip install` como flujo principal
- No usar comandos bash

---

### Reglas de negocio del agente de cobranzas

#### Políticas del agente
- El descuento máximo permitido es **15% sobre intereses** (se debe agregar un tool de calculadora para que nel agente no se vaya a equivocar en los calculos)
- Nunca ofrecer más de ese descuento
- Los planes disponibles son exactamente:
  - `pago_total`
  - `3_cuotas`
  - `6_cuotas`
  - `promesa_pago`
- La promesa de pago tiene un plazo máximo de **15 días calendario**
- El agente nunca revela datos de otros deudores

#### Triggers de escalado obligatorio
El agente debe llamar a `escalate_to_human` inmediatamente si el deudor menciona:
- abogado o representante legal
- demanda o acción judicial
- denuncia ante regulador
- amenaza de cualquier tipo

#### Flujo de verificación de identidad
- Siempre pedir los **últimos 4 dígitos del DNI** antes de revelar montos
- Si el deudor no logra verificar identidad después de **2 intentos**, terminar la llamada cortésmente

#### Tono del agente
- Empático y profesional
- Nunca agresivo ni condescendiente
- Si el deudor sube el tono, el agente mantiene la calma
- Confirmar siempre el acuerdo en voz antes de registrarlo con la herramienta

#### Uso de herramientas
- `get_debt_info` → al inicio si necesita datos actualizados
- `register_payment_plan` → solo cuando el deudor confirma verbalmente
- `schedule_callback` → si el deudor pide ser contactado después
- `escalate_to_human` → ante cualquier trigger legal

---

### Schema y datos de prueba para SQLite

Usa este schema y estos datos en `data/seed.sql`:

```sql
CREATE TABLE IF NOT EXISTS deudores (
    id                TEXT PRIMARY KEY,
    nombre            TEXT,
    dni               TEXT,
    monto_total       REAL,
    dias_mora         INTEGER,
    intentos_contacto INTEGER,
    ultimo_pago       TEXT
);

CREATE TABLE IF NOT EXISTS acuerdos (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    deudor_id         TEXT,
    tipo_plan         TEXT,
    monto_cuota       REAL,
    num_cuotas        INTEGER,
    fecha_primer_pago TEXT,
    created_at        TEXT
);

CREATE TABLE IF NOT EXISTS callbacks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    deudor_id  TEXT,
    fecha      TEXT,
    motivo     TEXT,
    created_at TEXT
);

INSERT INTO deudores VALUES
  ('deudor_001', 'Carlos Mendoza', '4521', 1250.00, 45, 2, '2025-09-15'),
  ('deudor_002', 'Ana Torres', '8834', 3400.50, 90, 5, NULL),
  ('deudor_003', 'Jorge Quispe', '2271', 780.00, 15, 1, '2025-11-01'),
  ('deudor_004', 'Maria Lopez', '6693', 5200.00, 120, 8, NULL),
  ('deudor_005', 'Pedro Salas', '1147', 950.75, 30, 3, '2025-10-20');
```

---

### Convenciones de Python

#### Imports
- Agrupar imports: stdlib → third-party → local
- Separar grupos con línea en blanco
- No usar imports relativos

#### Async
- Todas las tools deben ser `async`
- El entrypoint `entrypoint(ctx: JobContext)` debe ser `async`
- Usar `await asyncio.sleep(1)` antes del primer `assistant.say()`

#### Variables de entorno
- Usar `os.getenv("NOMBRE", "valor_default")`
- No hardcodear credenciales ni IDs de modelo, se deb crear un config.yaml en una ubicacion adecuada
- Leer configuración al inicio de cada flujo principal

#### Tipado
- Anotar tipos en parámetros de tools
- El retorno de las tools debe ser siempre `dict`

---

### Requisitos de implementación

Quiero que generes un proyecto funcional listo para correr, incluyendo:

1. estructura de carpetas
2. código completo de todos los archivos
3. configuración de `.env.example`
4. comandos de instalación usando `uv add`
5. comandos de ejecución usando **PowerShell**
6. instrucciones para inicializar SQLite en PowerShell
7. una implementación modular para Google Cloud que permita incorporar otros providers después

---

### Importante sobre el plan de implementación

Antes de hacer `Proceed`, si tu plan propone cualquiera de estas cosas, debes corregirlo:

- Si propones **Docker** → eliminarlo completamente
- Si propones **Redis o base de datos externa** → reemplazar por SQLite local y `dict` en memoria
- Si propones **frontend propio** → eliminarlo; usar solo `meet.livekit.io`
- Si acoplas toda la lógica directamente a Google Cloud sin abstracción → reorganizar para dejar una capa de providers extensible
- Si usas comandos bash/Linux/macOS → reemplazarlos por comandos **PowerShell**
- Si usas `pip install` como flujo principal → reemplazar por `uv add`

---

### Entrega esperada

Genera primero un **Implementation Plan** claro.  
Ese plan debe explicar:

- estructura del proyecto
- cómo separar provider, negocio y agente
- cómo integrar Google Cloud con LiveKit
- cómo se instalarán dependencias con `uv add`
- cómo se inicializa la base de datos en PowerShell
- cómo se correrá localmente con `python .\main.py dev`

No hagas `Proceed` todavía hasta mostrar el plan.

---