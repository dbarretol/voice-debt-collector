# Troubleshooting

Common issues encountered when running this agent with the LiveKit Google plugin.

---

## 1. `RuntimeError: trying to generate reply without an LLM model`

**Cause:** `Agent` was instantiated without `stt`, `tts`, and `llm` providers. This affects any branch that creates an `Agent`, including fallback paths (e.g. debtor not found).

**Fix:** Every `Agent` instance must receive `stt`, `tts`, and `llm`:

```python
Agent(
    instructions="...",
    stt=stt_provider.create(),
    tts=tts_provider.create(),
    llm=llm_provider.create(),
)
```

---

## 2. STT: `The requested model is currently not supported for language: es-419`

**Cause:** `latest_long` and `latest_short` STT models do not support `es-419` (Latin American Spanish).

**Fix:** Use `chirp_2` or `chirp_3` in `config.yaml`:

```yaml
stt_model: "chirp_2"
```

---

## 3. STT: `The model "chirp_2" does not exist in the location named "global"`

**Cause:** Chirp 2 and Chirp 3 are regional models. They are not available at the `global` endpoint.

**Fix:** Set `stt_location` to a specific region:

```yaml
stt_location: "us-central1"
```

---

## 4. LLM: `Publisher Model gemini-2.0-flash-001 was not found` (404)

**Cause:** The versioned `-001` suffix was deprecated and removed from Vertex AI.

**Fix:**

```yaml
llm_model: "gemini-2.0-flash"
```

---

## 5. LLM: `Publisher Model gemini-3-flash-preview was not found` (404)

**Cause:** Preview models appear in `models.list()` but require explicit allowlist access per GCP project. The model being listed does not mean your project can invoke it.

**How to check which models actually work on your project:**

```python
import asyncio, os
from dotenv import load_dotenv
from google import genai

load_dotenv()

async def test():
    client = genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"], location="us-central1")
    for model in ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-pro"]:
        try:
            r = await client.aio.models.generate_content(model=model, contents="hola")
            print(f"OK: {model}")
        except Exception as e:
            print(f"FAIL: {model} — {e}")

asyncio.run(test())
```

**Fix:** Use a confirmed working model. As of April 2026, `gemini-2.5-flash` is stable and available:

```yaml
llm_model: "gemini-2.5-flash"
```

To request access to preview models, see the [Vertex AI early access program](https://cloud.google.com/vertex-ai/generative-ai/docs/learn/model-versions).

---

## 6. TTS: `Currently, only Chirp 3: HD voices are supported for streaming synthesis`

**Cause:** The LiveKit Google TTS plugin defaults to `use_streaming=True`. Gemini TTS models (`gemini-2.5-flash-tts`) do not support streaming — only Chirp 3 HD voices do.

**Fix:** Switch to a Chirp 3 HD voice and set the model accordingly:

```yaml
tts_model_name: "chirp_3"
tts_voice_name: "es-US-Chirp3-HD-Charon"  # or any es-US-Chirp3-HD-* voice
```

To list available Spanish Chirp voices on your project:

```python
from google.cloud import texttospeech
client = texttospeech.TextToSpeechClient()
voices = client.list_voices(language_code="es")
for v in voices.voices:
    if "chirp" in v.name.lower():
        print(v.name, list(v.language_codes))
```

---

## 7. Agent always hits "debtor not found" when using LiveKit Playground

**Cause:** The LiveKit Playground generates random room names like `playground-rMdF-nSDk`. The agent was using `ctx.room.name` as the debtor ID, which never matches a real record.

**Fix (demo mode):** Set the debtor ID directly in `config.yaml`:

```yaml
agent:
  demo_debtor_id: "deudor-001"  # change to test different debtors
```

Available test debtors: `deudor-001` through `deudor-005`.

---

## 8. LLM calls `get_debt_info` with the DNI digits instead of verifying identity

**Cause:** `get_debt_info` accepted a `deudor_id` parameter, so the LLM confused the DNI digits provided by the user with the internal debtor ID and passed them directly to the wrong tool.

**Fix:** 
- Add a dedicated `verify_identity(dni_digits)` tool that compares against the session's stored DNI internally.
- Remove `deudor_id` as a parameter from all tools — tools should read it from `context.userdata` (the `CallSession`), not from LLM-supplied arguments.
- Pass the session via `AgentSession(userdata=session)` so tools can access it through `context.userdata`.

The correct flow:
1. Agent asks for last 4 digits of DNI
2. User provides digits
3. LLM calls `verify_identity(dni_digits="XXXX")`
4. Tool compares against `session.deudor_data["dni"]` internally
5. Returns `{"verified": true}` or `{"verified": false}`

---

## 9. Google LLM config alignment with LiveKit plugin

The `google.LLM` plugin constructor accepts many parameters that are `NOT_GIVEN` by default. Key ones to set explicitly for a voice agent:

| Parameter | Recommended | Reason |
|---|---|---|
| `model` | `gemini-2.5-flash` | Stable, fast, available |
| `vertexai` | `True` | Use ADC auth via GCP project |
| `location` | `us-central1` | Required for Vertex AI |
| `project` | from env `GOOGLE_CLOUD_PROJECT` | Required for Vertex AI |
| `temperature` | `0.3` | Low temp for deterministic collections responses |

---

## 10. Google STT config alignment with LiveKit plugin

| Parameter | Recommended | Reason |
|---|---|---|
| `languages` | `es-419` | Latin American Spanish |
| `model` | `chirp_2` | Supports `es-419`, regional only |
| `location` | `us-central1` | Chirp 2/3 require a region, not `global` |
| `detect_language` | `False` | Fixed language, no auto-detection needed |
| `interim_results` | `True` | Lower latency in streaming |
| `use_streaming` | `True` | Required for real-time voice |

---

## 11. Google TTS config alignment with LiveKit plugin

| Parameter | Recommended | Reason |
|---|---|---|
| `model_name` | `chirp_3` | Only model supporting streaming synthesis |
| `voice_name` | `es-US-Chirp3-HD-Charon` | Spanish Chirp 3 HD male voice |
| `language` | `es-US` | Chirp 3 HD Spanish voices use `es-US` locale |
| `location` | `global` | TTS supports global endpoint (unlike STT) |
| `use_streaming` | `True` (default) | Keep for low latency |
