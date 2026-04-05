Before you run the agent, make sure you've done these two steps:

1. Initialize the DB:
```powershell
Get-Content data\seed.sql | uv run python -c "import sqlite3,sys; conn=sqlite3.connect('data/deudores.db'); conn.executescript(sys.stdin.read()); conn.close()"
```

2. Authenticate with Google Cloud:
```powershell
gcloud auth application-default login
```

Then start the worker:
```powershell
uv run python .\main.py dev
```
 ejecutar:
 uv run python main.py download-files

para obtener el modelo de deteccion de turnos

References:
- STT: https://docs.livekit.io/agents/models/stt/google/
- google speech to text: https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages
- trasncription models: https://docs.cloud.google.com/speech-to-text/docs/transcription-model
- livekit gemini LLM: https://docs.livekit.io/agents/models/llm/gemini/
- gemini models: https://ai.google.dev/gemini-api/docs/models/gemini
- TTS : https://docs.livekit.io/agents/models/tts/google/
- TTS google supoorted voices: https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types

