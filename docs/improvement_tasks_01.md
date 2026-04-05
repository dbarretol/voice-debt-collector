# Improvement Tasks 01

Source: log analysis from `docs/4.4.26.log`, cross-referenced with LiveKit Agents v1.5 docs.
All file references point to the current codebase state.

---

## Bug 1 — Room connection warning + job executor unresponsive (Issues #1 and #10)

**Symptom:**
```
WARNI job executor is unresponsive {"delay": 2080}
WARNI The room connection was not established within 10 seconds after calling job_entry.
```

**Root cause:** `get_providers(config)` is called synchronously inside `entrypoint()` after `load_debtor()`. The Google ADC credential check (`Checking Cloud SDK credentials`) blocks the thread for ~8s before `AgentSession.start()` is ever called.

**File:** `main.py`

**Current code (lines ~95–115):**
```python
session = CallSession()
await session.load_debtor(deudor_id, config)
...
# 1. Instanciar el Agente
agent = CobranzaAgent(session, config)
# 2. Obtener proveedores
stt_provider, tts_provider, llm_provider = get_providers(config)
```

**Fix:** Run `load_debtor` and provider instantiation concurrently with `asyncio.gather`. Provider objects don't need the session, so they can be created in parallel:

```python
session = CallSession()
stt_provider, tts_provider, llm_provider = get_providers(config)

# Run DB load and ADC credential resolution concurrently
await asyncio.gather(
    session.load_debtor(deudor_id, config),
    asyncio.to_thread(lambda: (stt_provider.create(), tts_provider.create(), llm_provider.create())),
)
```

Or simpler — just call `get_providers(config)` before `load_debtor` so ADC resolution starts immediately while the DB query runs:

```python
# Start provider init (triggers ADC) before the DB query
stt_provider, tts_provider, llm_provider = get_providers(config)
session = CallSession()
await session.load_debtor(deudor_id, config)
```

---

## Bug 2 — `verify_identity` called twice for the same input (Issue #2)

**Symptom:**
```
23:01:45 executing tool verify_identity {"dni_digits": "4821"} → verified=True
23:01:47 executing tool verify_identity {"dni_digits": "4821"} → verified=True
```

**Root cause:** STT split "4821 señorita" into two transcripts. Preemptive generation fired on the first partial transcript, then again on the full one. The tool ran twice with no guard.

**File:** `src/tools_logic.py`

**Current code (`verify_identity_logic`, line ~18):**
```python
async def verify_identity_logic(self, dni_digits: str) -> dict:
    logger.info("verify_identity_logic called with dni_digits=%s", dni_digits)
    expected = self.session.deudor_data.get("dni") if self.session.deudor_data else None
    ...
```

**Fix:** Add an early-return guard at the top of the method:

```python
async def verify_identity_logic(self, dni_digits: str) -> dict:
    # Idempotency guard: already verified in this session
    if self.session.identity_verified:
        logger.info("verify_identity called but identity already verified — skipping")
        return {"status": "ok", "verified": True}
    ...
```

---

## Bug 3 — `schedule_callback` accepts natural language dates (Issue #3)

**Symptom:**
```
executing tool schedule_callback {"fecha": "mañana", "motivo": "Seguimiento de opciones de pago"}
```

**Root cause:** The LLM passed `"mañana"` instead of an ISO 8601 date. `schedule_callback_logic` has no date validation and stored the invalid value in the DB.

**Files:** `src/tools_logic.py` and `src/prompt.py`

**Current code (`schedule_callback_logic`, line ~145):**
```python
async def schedule_callback_logic(self, fecha: str, motivo: str) -> dict:
    def _insert():
        ...  # no validation before insert
```

**Fix 1 — Add validation in `src/tools_logic.py`:**
```python
async def schedule_callback_logic(self, fecha: str, motivo: str) -> dict:
    try:
        datetime.fromisoformat(fecha)
    except ValueError:
        return {
            "status": "error",
            "error": "La fecha debe estar en formato ISO 8601 (YYYY-MM-DD). Ejemplo: 2026-04-05"
        }
    ...
```

**Fix 2 — Reinforce in `src/prompt.py` under `## Políticas de negocio`:**
```
- Para `schedule_callback`, la fecha SIEMPRE debe ser formato ISO 8601 (YYYY-MM-DD).
  Nunca uses palabras como "mañana", "la próxima semana" u otras expresiones relativas.
  Calcula la fecha concreta antes de invocar la tool.
```

---

## Bug 4 — `preemptive_generation` active but not explicitly configured (Issue #8)

**Symptom:**
```
using preemptive generation {"preemptive_lead_time": 0.159}
```

**Root cause:** `preemptive_generation` is enabled by default when `MultilingualModel` is used. This is the direct cause of Bug 2 — the LLM fires on partial transcripts before the user finishes speaking, leading to duplicate tool calls.

**File:** `main.py`

**Current code (AgentSession constructor, line ~120):**
```python
agent_session = AgentSession(
    stt=stt_provider.create(),
    tts=tts_provider.create(),
    llm=llm_provider.create(),
    vad=ctx.proc.userdata["vad"],
    turn_handling=TurnHandlingOptions(
        turn_detection=multilingual.MultilingualModel(),
    ),
    userdata=session,
)
```

**Fix:** Explicitly disable preemptive generation. For a collections agent where tool calls have business consequences (registering agreements, scheduling callbacks), firing tools on partial transcripts is a risk:

```python
agent_session = AgentSession(
    stt=stt_provider.create(),
    tts=tts_provider.create(),
    llm=llm_provider.create(),
    vad=ctx.proc.userdata["vad"],
    turn_handling=TurnHandlingOptions(
        turn_detection=multilingual.MultilingualModel(),
    ),
    preemptive_generation=False,  # prevent duplicate tool calls on partial transcripts
    userdata=session,
)
```

---

## Bug 5 — Agent speaks for ~21 seconds after `get_debt_info` (Issue #6)

**Symptom:**
```
23:01:51 thinking → speaking
23:02:12 speaking → listening   (21 seconds)
```

**Root cause:** After `get_debt_info` returns, the LLM generates a very long response. The prompt says "2-3 oraciones cortas" but the instruction is too weak — the LLM ignores it when it has a lot of data to present.

**Files:** `src/config.yaml` and `src/prompt.py`

**Fix 1 — Cap token output in `src/config.yaml`:**
```yaml
google:
  llm_max_output_tokens: 120   # ~2-3 sentences; enforces brevity at the model level
```

**Fix 2 — Strengthen the instruction in `src/prompt.py` under `## Tono y Comportamiento`:**

Replace:
```
- Sé conciso: limita tus respuestas a 2 o 3 oraciones cortas.
```
With:
```
- Sé conciso: MÁXIMO 2 oraciones por turno. Si tienes más información, espera a que el deudor pregunte.
- NUNCA presentes todas las opciones de pago en un solo mensaje. Menciona que hay opciones y espera que el deudor pregunte por cada una.
```

---

## Bug 6 — Greeting uses `session.say()` after `start()` instead of `on_enter()` (Issue #9)

**Symptom:** The greeting is done via `await agent_session.say(saludo)` after `start()` with a manual `asyncio.sleep(1)`. The LiveKit docs and all official examples use `on_enter()` in the `Agent` subclass for initial greetings.

**Files:** `main.py` and `src/agent.py`

**Current code in `main.py` (lines ~155–165):**
```python
await asyncio.sleep(config.get("agent", {}).get("greeting_delay_seconds", 1))
nombre = session.deudor_data.get("nombre", "")
saludo = (...)
await agent_session.say(saludo)
```

**Fix 1 — Add `on_enter()` to `CobranzaAgent` in `src/agent.py`:**
```python
async def on_enter(self) -> None:
    nombre = self.call_session.deudor_data.get("nombre", "") if self.call_session.deudor_data else ""
    greeting = (
        f"Hola {nombre}, soy el asistente de gestión de cobranzas. "
        "Para continuar, por favor indíqueme los últimos 4 dígitos de su DNI."
        if nombre
        else "Hola, soy el asistente de gestión de cobranzas. "
             "Para continuar, por favor indíqueme los últimos 4 dígitos de su DNI."
    )
    await self.session.say(greeting, allow_interruptions=False)
```

**Fix 2 — Remove from `main.py`** the `asyncio.sleep` + `agent_session.say(saludo)` block and the `greeting_delay_seconds` config key (no longer needed).

**Reference:** [on_enter docs](https://docs.livekit.io/agents/logic/nodes.md#on-enter)

---

## Bug 7 — `get_debt_info` failure not handled in event handler (Issue #7)

**Symptom:** The `function_tools_executed` handler logs `get_debt_info` results but has no branch for when the tool returns `{"status": "error", ...}`. A DB failure mid-session would go unnoticed.

**File:** `main.py`

**Current code (`_tools_executed` handler, line ~130):**
```python
@agent_session.on("function_tools_executed")
def _tools_executed(ev):
    for call, output in ev.zipped():
        tool_name = getattr(call, "name", "unknown")
        logger.info("Tool ejecutado: %s → %s", tool_name, output.output)

        if tool_name == "verify_identity":
            ...
        elif tool_name == "escalate_to_human":
            ...
        # get_debt_info has no branch — errors are silently ignored
```

**Fix:** Add a `get_debt_info` branch that logs errors explicitly:

```python
elif tool_name == "get_debt_info":
    result = output.output if isinstance(output.output, dict) else {}
    if result.get("status") == "error":
        logger.error("get_debt_info falló: %s", result.get("error"))
    else:
        logger.info("Información de deuda recuperada correctamente.")
```

---

## Bug 8 — Turn detector `TimeoutError` at STT reconnect (Issue #5)

**Symptom:**
```
Google STT maximum connection time reached. Reconnecting...
ERROR Error predicting end of turn ... TimeoutError
using preemptive generation {"preemptive_lead_time": 4.852}
```

**Root cause:** The STT reconnect disrupted the turn detector inference pipeline. The framework already catches and logs it, but the `close` event handler currently logs `ev.error` without distinguishing recoverable from non-recoverable errors.

**File:** `main.py`

**Current code (`_session_closed` handler, line ~148):**
```python
@agent_session.on("close")
def _session_closed(ev):
    logger.info("Sesión cerrada. Razón: %s, Error: %s", ev.reason, ev.error)
```

**Fix:** Differentiate error severity in the close handler:

```python
@agent_session.on("close")
def _session_closed(ev):
    if ev.error:
        recoverable = getattr(ev.error, "recoverable", None)
        logger.error(
            "Sesión cerrada con error (recoverable=%s): %s — razón: %s",
            recoverable, ev.error, ev.reason,
        )
    else:
        logger.info("Sesión cerrada correctamente. Razón: %s", ev.reason)
```

Note: The `TimeoutError` itself is a framework-level issue triggered by the STT reconnect. No application-level fix is possible beyond this logging improvement. If it becomes frequent in production, consider reducing `stt_location` latency or switching to a lower-latency STT model.

---

## Bug 9 — Silero VAD slower than realtime on CPU (Issue #4)

**Symptom:**
```
livekit.…ns.silero inference is slower than realtime {"delay": 2.23}
```

**Root cause:** Silero VAD runs on CPU. On Windows without a GPU, inference takes 2.2s — well above realtime. This is expected in local dev but will cause turn detection degradation in production if deployed on burstable CPU instances.

**File:** No code change needed for local dev. Production deployment note only.

**Fix (production):** Deploy on compute-optimized instances (AWS c6i/c7i, GCP c2/c3) rather than burstable ones (t3, t4g). The LiveKit docs explicitly call this out:
> "Use compute-optimized instances rather than burstable instances to avoid inference timeouts due to CPU credit limits."

For local dev on Windows, this warning is expected and can be ignored.

---

## Summary

| # | Bug | Priority | Files to change |
|---|-----|----------|-----------------|
| 1 | ADC blocks entrypoint → room connection warning | High | `main.py` |
| 2 | `verify_identity` called twice (no idempotency guard) | High | `src/tools_logic.py` |
| 3 | `schedule_callback` accepts natural language dates | High | `src/tools_logic.py`, `src/prompt.py` |
| 4 | `preemptive_generation` not explicitly disabled | High | `main.py` |
| 5 | Agent speaks 21s — no response length enforcement | Medium | `src/config.yaml`, `src/prompt.py` |
| 6 | Greeting via `session.say()` instead of `on_enter()` | Medium | `src/agent.py`, `main.py` |
| 7 | `get_debt_info` errors silently ignored in event handler | Medium | `main.py` |
| 8 | Turn detector `TimeoutError` not differentiated in close handler | Low | `main.py` |
| 9 | Silero VAD slower than realtime (CPU bottleneck) | Low | Production deployment only |
