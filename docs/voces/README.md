# Voces para el agente

Muestras para elegir la voz si no te convence la de por defecto. Todas dicen las mismas frases:
una conversación y otra con montos y fechas. Los montos se dicen con letras, como en el agente.

Para escucharlas juntas, abre [`escuchar.html`](escuchar.html) en el navegador después de
clonar el repositorio. En GitHub, cada enlace de la tabla abre su audio.

| Voz | Proveedor | Descripción | Audio |
|---|---|---|---|
| `inworld-diego` | `livekit` | Hombre, español de México. La voz por defecto. | [conversacion](inworld-diego-conversacion.mp3) · [montos](inworld-diego-montos.mp3) |
| `cartesia-daniela` | `livekit` | Mujer, español de México. | [conversacion](cartesia-daniela-conversacion.mp3) · [montos](cartesia-daniela-montos.mp3) |
| `deepgram-aquila` | `livekit` | Hombre, español latino neutro. | [conversacion](deepgram-aquila-conversacion.mp3) · [montos](deepgram-aquila-montos.mp3) |
| `deepgram-selena` | `livekit` | Mujer, español latino neutro. | [conversacion](deepgram-selena-conversacion.mp3) · [montos](deepgram-selena-montos.mp3) |
| `deepgram-javier` | `livekit` | Hombre, español de México. | [conversacion](deepgram-javier-conversacion.mp3) · [montos](deepgram-javier-montos.mp3) |
| `deepgram-celeste` | `livekit` | Mujer, español de Colombia. En las pruebas, algunas palabras se entendieron mal. | [conversacion](deepgram-celeste-conversacion.mp3) · [montos](deepgram-celeste-montos.mp3) |
| `google-charon` | `google` | Hombre. La voz de Google por defecto. | [conversacion](google-charon-conversacion.mp3) · [montos](google-charon-montos.mp3) |
| `google-orus` | `google` | Hombre. | [conversacion](google-orus-conversacion.mp3) · [montos](google-orus-montos.mp3) |
| `google-kore` | `google` | Mujer. | [conversacion](google-kore-conversacion.mp3) · [montos](google-kore-montos.mp3) |
| `google-aoede` | `google` | Mujer. | [conversacion](google-aoede-conversacion.mp3) · [montos](google-aoede-montos.mp3) |

## Cómo usar una voz

Cambia en `src/config.yaml` los valores de su configuración, dentro de las secciones que
ya existen: no hace falta tocar el resto. Después comprueba la conexión con
`uv run python -m src.diagnostics`. Las voces de `livekit` usan los créditos de LiveKit
Inference; las de `google` necesitan una sesión de Google Cloud (ADC).

### `inworld-diego`

```yaml
providers:
  tts: livekit
livekit:
  tts:
    model: inworld/inworld-tts-2
    voice: Diego
    language: es
```

### `cartesia-daniela`

```yaml
providers:
  tts: livekit
livekit:
  tts:
    model: cartesia/sonic-3.5
    voice: 5c5ad5e7-1020-476b-8b91-fdcbe9cc313c
    language: es
```

### `deepgram-aquila`

```yaml
providers:
  tts: livekit
livekit:
  tts:
    model: deepgram/aura-2
    voice: aquila
    language: es
```

### `deepgram-selena`

```yaml
providers:
  tts: livekit
livekit:
  tts:
    model: deepgram/aura-2
    voice: selena
    language: es
```

### `deepgram-javier`

```yaml
providers:
  tts: livekit
livekit:
  tts:
    model: deepgram/aura-2
    voice: javier
    language: es
```

### `deepgram-celeste`

```yaml
providers:
  tts: livekit
livekit:
  tts:
    model: deepgram/aura-2
    voice: celeste
    language: es
```

### `google-charon`

```yaml
providers:
  tts: google
google:
  tts_language: es-US
  tts_voice_name: es-US-Chirp3-HD-Charon
  tts_model_name: chirp_3
  tts_location: us
```

### `google-orus`

```yaml
providers:
  tts: google
google:
  tts_language: es-US
  tts_voice_name: es-US-Chirp3-HD-Orus
  tts_model_name: chirp_3
  tts_location: us
```

### `google-kore`

```yaml
providers:
  tts: google
google:
  tts_language: es-US
  tts_voice_name: es-US-Chirp3-HD-Kore
  tts_model_name: chirp_3
  tts_location: us
```

### `google-aoede`

```yaml
providers:
  tts: google
google:
  tts_language: es-US
  tts_voice_name: es-US-Chirp3-HD-Aoede
  tts_model_name: chirp_3
  tts_location: us
```

## Regenerar las muestras

```bash
uv run python scripts/voice_samples.py
```

Necesita ffmpeg, las credenciales de LiveKit y, para las voces de Google, ADC. Para añadir
una voz, agrégala a `VOICES` en `scripts/voice_samples.py`.
