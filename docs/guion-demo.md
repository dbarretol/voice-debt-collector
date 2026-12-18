# Guion de la demo

Tres llamadas seguidas desde la página web, unos 5 minutos en total. Para probar a fondo está la [guía de pruebas manuales](pruebas-manuales.md).

## 1. El día anterior

- [ ] Iniciar sesión en Google Cloud: `gcloud auth application-default login`.
- [ ] Comprobar las conexiones. Las tres líneas deben decir `[OK]`:
  ```bash
  uv run python -m src.diagnostics --vertex
  ```
- [ ] Hacer las tres llamadas de la [sección 3](#3-las-tres-llamadas).
- [ ] Probar una llamada con el [plan B de la voz](#si-algo-falla) y deshacer el cambio.

## 2. Antes de empezar

1. Cerrar con Ctrl+C lo que esté abierto de antes.
2. Desde la raíz del repo, dejar la base como al principio y levantar todo. **Borra los acuerdos anteriores:**
   ```bash
   uv run python scripts/start.py --vertex --reset
   ```
3. Esperar en la terminal estas dos líneas:
   - `LLM: Gemini por Vertex AI…`. Si dice `Gemini por API key`, falta `--vertex`.
   - `registered worker`: el agente está listo.
4. Abrir http://localhost:3000 y permitir el micrófono.
5. Ponerse los auriculares: sin ellos, el agente puede oírse a sí mismo.

**Al hablar**
- Esperar a que el agente termine de saludar: hasta entonces no escucha.
- Contestar cuando termine su pregunta. Tarda unos 3 segundos en responder.
- Confirmar el acuerdo **después** de que pregunte si lo confirmas. Antes, lo ignora o repite el resumen.

## 3. Las tres llamadas

Entre una y otra, pulsar «Elegir otro deudor». No hay que reiniciar nada. Las frases del agente pueden variar un poco.

### Llamada 1 — Acuerdo de pago
**Deudor: Carlos Mendoza · DNI 4821**

| Paso | El agente | Tú dices |
|---|---|---|
| 1 | Saluda y pide el DNI, sin decir el motivo | «Cuatro, ocho, dos, uno» |
| 2 | Dice la deuda, 850 soles, y las opciones | «Quiero pagar en tres cuotas» |
| 3 | Pregunta la fecha del primer pago | «Desde mañana» |
| 4 | Lee el resumen, 3 cuotas de 283.33 soles, y pregunta si lo confirmas | «Sí, confirmo» |
| 5 | Dice que quedó registrado y pregunta si necesitas algo más | «No, nada más» |
| 6 | Se despide y cuelga | |

**Al final:** constancia con el sello «Acuerdo registrado» y su número.
**Qué destacar:** el expediente se llena durante la llamada, y el acuerdo no se guarda hasta que el deudor confirma.

### Llamada 2 — Verificación fallida
**Deudor: María Villanueva · dar tres DNI incorrectos**

| Paso | El agente | Tú dices |
|---|---|---|
| 1 | Saluda y pide el DNI | «Uno, uno, uno, uno» |
| 2 | Dice que no coincide y lo pide otra vez | «Dos, dos, dos, dos» |
| 3 | Lo pide por última vez | «Tres, tres, tres, tres» |
| 4 | «No pude verificar su identidad…», se despide y cuelga | |

**Al final:** constancia con el sello «Derivada a un asesor».
**Qué destacar:** en ningún momento menciona la deuda.

### Llamada 3 — Derivación a un asesor
**Deudor: Ana Quispe · DNI 3374**

| Paso | El agente | Tú dices |
|---|---|---|
| 1 | Saluda y pide el DNI | «Tres, tres, siete, cuatro» |
| 2 | Dice la deuda, 3,200.50 soles, y las opciones | «Voy a hablar con mi abogado» |
| 3 | «Voy a derivar su caso a un asesor…», se despide y cuelga | |

**Al final:** constancia con el sello «Derivada a un asesor» y el motivo.
**Qué destacar:** al oír una mención legal deja de negociar. La derivación es simulada: guarda el motivo, no transfiere la llamada.

### Si sobra tiempo
| Deudor | Qué hacer | Al final |
|---|---|---|
| Roberto Flores | Tras el saludo, «Ahora no puedo, llámeme el lunes». Cuando pregunte, «No, nada más» | Sello «Llamada programada» y la fecha |
| Jorge Castillo · DNI 2287 | Cuando diga la deuda, pulsar «Colgar» | Constancia sin sello: no se guardó nada |

## Si algo falla

| Qué pasa | Qué hacer |
|---|---|
| El agente no entiende el DNI | Repetirlo despacio, dígito a dígito. Al tercer error se deriva: pulsar «Elegir otro deudor» y volver a empezar |
| «Disculpe, se cortó un momento» | Nada: retoma la frase solo. Si no, repetir lo último que dijiste |
| Silencio de más de 20 segundos | Pulsar «Colgar» y volver a llamar |
| «El agente no respondió» | Mirar la terminal. Si no sale `registered worker`, Ctrl+C y levantar de nuevo, sin `--reset` para conservar los acuerdos |
| El navegador no da el micrófono | Permitirlo junto a la barra de direcciones y volver a llamar |
| Falla Vertex | Ctrl+C y levantar sin `--vertex`: usa la API key gratuita, más lenta |
| No se oye la voz o se acabaron los créditos de LiveKit (**plan B de la voz**) | En `src/config.yaml`, poner `providers.stt` y `providers.tts` en `"google"`, Ctrl+C y levantar de nuevo. Tiene costo |
| Sale `Event loop is closed` en la terminal | Nada: no afecta a la llamada |

## Al terminar

- Ctrl+C en la terminal.
- Si se usó el plan B, devolver `src/config.yaml` a `"livekit"`.
- El log de las llamadas queda en `logs/dev-AAAA-MM-DD_HH-MM-SS.log`.
