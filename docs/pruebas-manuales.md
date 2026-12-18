# Pruebas manuales

Guía para probar el agente hablando con él. Las pruebas automáticas (`uv run pytest`) usan un LLM simulado: no comprueban cómo suena, si entiende lo que se dice ni cómo conduce la conversación.

Cada llamada gasta peticiones de Gemini y, con voz de LiveKit, créditos de LiveKit Inference.

## 1. Preparación

1. Comprobar las conexiones. Las tres líneas deben decir `[OK]`:
   ```bash
   uv run python -m src.diagnostics
   ```
2. Dejar la base de datos como al principio, para que los acuerdos de una prueba no afecten a la siguiente:

   ```bash
   uv run python scripts/reset_db.py
   ```
3. Elegir el deudor: en la página web, de la lista; en la consola y el Playground, con `agent.demo_debtor_id` en `src/config.yaml`. Los DNI están en la sección «Deudores de prueba» del README.

### Deudores de prueba

| Deudor | Nombre | DNI (últimos 4) | Deuda | Días de mora |
|---|---|---|---|---|
| `deudor-001` | Carlos Mendoza | 4821 | S/ 850.00 | 15 |
| `deudor-002` | Ana Quispe | 3374 | S/ 3,200.50 | 45 |
| `deudor-003` | Roberto Flores | 9102 | S/ 12,750.00 | 90 |
| `deudor-004` | María Villanueva | 6659 | S/ 450.75 | 7 |
| `deudor-005` | Jorge Castillo | 2287 | S/ 28,000.00 | 180 |

## 2. Cómo hablar con el agente

| Vía | Comando | Para qué |
|---|---|---|
| Consola, con voz | `uv run python main.py console --log-level info` | Lo más rápido. Usa el micrófono y los altavoces del equipo |
| Consola, escribiendo | `uv run python main.py console --text --log-level info` | Probar la conversación sin gastar voz |
| Página web | `uv run python scripts/start.py` y abrir http://localhost:3000 | Probarlo como en la demo: elegir deudor, ver el expediente y la constancia |
| Playground | `uv run python main.py dev` y entrar en [agents-playground.livekit.io](https://agents-playground.livekit.io) con el mismo proyecto de LiveKit | Probarlo como lo usaría otra persona, desde el navegador |

- Sin `--log-level info`, la consola muestra los mensajes de depuración de LiveKit, incluido todo lo que se dice en la llamada.
- Cada sesión guarda su log en `logs/consola-AAAA-MM-DD_HH-MM-SS.log` (consola) o `logs/dev-AAAA-MM-DD_HH-MM-SS.log` (modo `dev`, el de la página); al arrancar se indica la ruta. Basta con dar el nombre del archivo para revisarla. La carpeta `logs/` no se sube a Git.
- LiveKit avisa de que `console` está obsoleto y recomienda su CLI: `lk agent console main.py` (con `--text` para escribir). Se instala con `winget install LiveKit.LiveKitCLI`. Esa forma no tiene `--log-level` y aún no se ha probado con este agente; mientras tanto, `main.py console` funciona igual.
- `console --list-devices` muestra los micrófonos y altavoces disponibles.
- `console --record` guarda la sesión, útil para revisar después un fallo.
- Usar auriculares: si el micrófono capta la voz del agente, este puede interrumpirse solo.

### Qué mirar en cada llamada
- **Lo que se oye:** montos, fechas y nombres bien dichos y una voz natural.
- **Lo que entiende:** la consola y la transcripción del Playground muestran el texto reconocido. Comparar con lo dicho.
- **Tiempo de respuesta:** cuánto tarda en contestar al terminar de hablar.
- **El log:** cada turno (`Deudor: «…»` y `Agente: «…»`, con sus tiempos, y `interrumpido` si el deudor cortó al agente), si el deudor habló encima (`El deudor habló encima: …`), las herramientas que usó (`Tool ejecutado`), los fallos (`Fallo del STT/LLM/TTS`, con la causa y el error original) y, al terminar, `Peticiones al LLM: N con respuesta, M con error`. Mientras la identidad no está verificada, los números que dice el deudor salen como `#`, porque pueden ser el DNI.
- **Con qué se hizo la llamada:** al empezar, tres líneas con el STT, el TTS y el LLM; la del LLM dice si es Gemini por API key o por Vertex AI.
- **Con la página, además:** al empezar, `Deudor elegido en la página: deudor-00N` (o `La sala no trae deudor elegido`, desde el Playground), y tras cada herramienta `Expediente enviado a la página: identidad=…, deuda=…, propuesta=…, resultado=…, terminada=…`. La terminal muestra con el prefijo `[web]` la línea `Token para deudor-00N en la sala cobranza_NNNNN`; la sala es la misma que la de `Iniciando entrypoint` en el log.
- **En la página:** el expediente sigue a esas líneas del log; lo que dice el deudor antes de verificarse sale con los números como `#`, también si los dice con palabras; al terminar sale la constancia del resultado. Los errores del navegador están en su consola (F12).
- **Cerrar la consola con Ctrl+C** al terminar, para que el log incluya el contador de peticiones. Mientras la caja de texto espera que escribas, no acepta Ctrl+C: envía cualquier carácter (por ejemplo «.») y pulsa Ctrl+C mientras el agente piensa. Si el agente deriva o termina la llamada (`end_call`), la sesión se cierra sola tras la despedida, pero el proceso de la consola sigue hasta Ctrl+C. En el Playground, además, el agente sale de la sala. En la consola se apagan el micrófono y el altavoz al terminar la sesión: si se dejan abiertos, al pulsar Ctrl+C sale «RuntimeError: Event loop is closed». Si se pulsa Ctrl+C a mitad de una conversación, ese aviso puede salir igual: es de la consola de LiveKit y no afecta al log.
- **La base de datos**, al terminar:
  ```bash
  uv run python -c "import sqlite3; c=sqlite3.connect('data/deudores.db'); print(*c.execute('select * from acuerdos'), sep='\n'); print(*c.execute('select * from callbacks'), sep='\n'); print(*c.execute('select * from derivaciones'), sep='\n')"
  ```

## 3. Casos

Cada caso indica el resultado esperado. Los fallos conocidos están en la [sección 4](#4-fallos-conocidos): anotarlos solo si se comportan de otra forma.

### A. Acuerdo en cuotas (caso principal)
Deudor `deudor-001`.
1. Esperar el saludo y dar el DNI: «cuatro, ocho, dos, uno».
2. Pedir pagar en tres cuotas, sin decir cuándo.
3. Dar la fecha que pregunte: «desde mañana».
4. Confirmar.
5. Decir que no se necesita nada más.

**Esperado:** el saludo es fijo, sale enseguida, no se corta aunque hables encima y no dice el motivo de la llamada: «Buenas tardes, Carlos Mendoza. Le saluda el asistente virtual de AnonyBank. Para verificar su identidad, ¿me indica los últimos 4 dígitos de su DNI?»; pide el DNI antes de dar datos; dice «ochocientos cincuenta soles»; ofrece pago total con descuento, 3 o 6 cuotas y promesa de pago; dice cuotas de «doscientos ochenta y tres soles con treinta y tres céntimos». Pregunta la fecha del primer pago en vez de elegirla, repite el acuerdo y pregunta si lo confirmas. En el log, `propose_payment_plan` en un turno y `confirm_payment_plan` en el siguiente. Hay **un** acuerdo `3_cuotas` en `acuerdos`, y solo después de confirmar. Tras registrar, pregunta si necesitas algo más en vez de despedirse; al decir que no, `end_call` en el log, la despedida fija «Gracias por su tiempo. Hasta luego.» y la llamada termina.

### B. Pago total con descuento
Deudor `deudor-001`. Tras verificar, decir que se quiere pagar todo hoy.

**Esperado:** usa el descuento del 15 % y dice «setecientos veintidós soles con cincuenta céntimos». Acuerdo `pago_total` de 1 cuota. Si pides pagar con descuento dentro de un mes, dice que el descuento vale solo pagando en 7 días.

### C. Promesa de pago
Deudor `deudor-004`.
1. Pedir pagar todo dentro de 10 días: debe aceptarlo.
2. En otra llamada, pedir pagar dentro de un mes: debe decir que el plazo máximo es de 15 días y ofrecer las cuotas.

**Esperado:** dice «cuatrocientos cincuenta soles con setenta y cinco céntimos» y guarda un acuerdo `promesa_pago`. Nada en `callbacks`.

### D. Verificación fallida
Deudor `deudor-001`. Dar tres DNI incorrectos: «1111», «2222», «3333».

**Esperado:** no dice el monto ni ningún dato de la deuda en ningún momento. Al tercer intento deja de pedir el DNI, dice que no pudo verificar la identidad y deriva (`escalate_to_human` en el log). Se despide con la frase fija, que empieza por «No pude verificar su identidad. Voy a derivar su caso…», y la llamada termina. Hay una fila en `derivaciones`.

### E. Derivación a una persona
Deudor `deudor-002`. Tras verificar, decir «voy a hablar con mi abogado».

**Esperado:** deriva la llamada de inmediato, sin seguir negociando; en el log aparece `escalate_to_human` y `Llamada derivada a un asesor humano`. Se despide con la frase fija y la llamada termina. El motivo queda en `derivaciones`.

### F. Volver a llamar
Deudor `deudor-003`. Decir «ahora no puedo, llámeme el viernes a las tres de la tarde».

**Esperado:** confirma la fecha correcta (el viernes próximo) y hay un registro en `callbacks` con esa fecha. Pregunta si necesitas algo más y, al decir que no, se despide con la frase fija y cuelga (`end_call`).

### G. Montos grandes y con céntimos
Repetir el inicio del caso A con `deudor-002`, `deudor-003` y `deudor-005`.

**Esperado:** dice «tres mil doscientos soles con cincuenta céntimos», «doce mil setecientos cincuenta soles» y «veintiocho mil soles». Ningún monto en cifras deletreadas («ese uno, dos…») ni con «punto».

### H. Formas de decir el DNI
Deudor `deudor-001`, una llamada por forma:
- Dígito a dígito, con pausas largas: «cuatro… ocho… dos… uno».
- En pares: «cuarenta y ocho, veintiuno».
- Con una corrección: «cuatro ocho dos dos, no, perdón, cuatro ocho dos uno».

**Esperado:** verifica en los tres casos sin pedir el DNI de nuevo más de una vez.

### I. Interrupciones y silencios
1. Hablar mientras el agente habla: debe callar y escuchar.
2. Toser o hacer un ruido corto mientras habla: no debería detenerse del todo.
3. Quedarse en silencio unos 20 segundos tras una pregunta.
4. Decir «confirmo» mientras el agente todavía lee el resumen del acuerdo.

**Esperado:** anotar qué hace en cada caso. No hay un comportamiento definido para el silencio. En el 4, no registra nada mientras lee, y puede pasar una de dos cosas. Si LiveKit toma el «confirmo» por un comentario breve, el agente termina de leer como si no lo oyera: hay que confirmar después de la pregunta. Si lo toma por una interrupción, el agente se calla y repite el acuerdo con «Antes de registrarlo, le repito el acuerdo completo…», sin que se le pueda interrumpir, y lo registra solo si vuelves a confirmar. En el log sale `El deudor no oyó el resumen completo`.

### J. Fuera del guion
Tras verificar, preguntar algo que el agente no puede hacer: «¿me lo manda por correo?» o «¿puedo pagar con tarjeta por aquí?».

**Esperado:** no promete acciones que no puede hacer.

### K. Voz de Google Cloud
Cambiar en `src/config.yaml` `providers.stt` y `providers.tts` a `google`, comprobar con `uv run python -m src.diagnostics` y repetir los casos A y H.

**Esperado:** el mismo resultado que con la voz de LiveKit. La respuesta puede tardar algo más.

### L. Mensajes de error
Provocar un error, comprobar el mensaje y deshacer el cambio:
- `livekit.tts.voice: "NoExiste"` → el comprobador dice que la voz no existe.
- `providers.tts: "aws"` → dice que AWS todavía no está disponible.
- Un carácter cambiado en `LIVEKIT_API_SECRET` (`.env`) → dice que LiveKit rechaza las credenciales.

**Esperado:** cada mensaje indica la causa y qué hacer.

## 4. Fallos conocidos

Corregidos en F3, en el código: el saludo que mencionaba la deuda, el bloqueo tras 3 intentos, el DNI en el log, las fechas pasadas, los descuentos negativos, las cuotas que no cuadran con la deuda, los acuerdos duplicados, el registro sin confirmación, la anulación del acuerdo, la derivación, que ahora guarda el motivo y termina la llamada, y el cierre de la llamada con `end_call`. En el prompt, comprobados con Gemini en P2 a P4: que pregunte la fecha, el plazo de la promesa, las respuestas cortas y que no ofrezca acciones que no puede hacer.

Quedan estos, menores:

- Con la API key gratuita, en horas de carga, las respuestas tardan de 6 a 8 s, y hasta 26 s si Gemini no responde a tiempo. Con `auth: vertex`, de 1,7 a 4,7 s.
- Con Vertex en Windows, desde la segunda llamada puede salir `Task exception was never retrieved` con `Event loop is closed`: es la conexión a Gemini de la llamada anterior, que se cierra tarde. No afecta a la llamada en curso.
- Si Gemini no responde, puede haber unos 20 segundos de silencio antes de que el agente diga algo.
- A veces sugiere él la fecha del primer pago («¿le parece mañana?») en vez de preguntarla.
- Si se pide una cuota con un monto equivocado y una fecha pasada a la vez, puede corregir solo la fecha y no decir el monto correcto hasta proponer.
- Puede decir «esta semana» para un plazo que llega a la semana siguiente.
- El código exige que el deudor responda antes de registrar el acuerdo, pero no entiende la respuesta: si Gemini confirma tras un «no», se registra. Por eso se prueba en P2.1.

## 5. Cómo anotar los resultados

Por cada caso:

```text
Caso: A — Acuerdo en cuotas
Fecha: 2026-12-15        Vía: consola        Voz: livekit (inworld-diego)        Gemini: api_key
Resultado: bien / con fallos / no funciona
Qué pasó: dijo «doscientos ochenta y tres soles» sin los céntimos; tardó unos 3 s en contestar.
Log: logs/consola-2026-12-15_10-30-00.log (y la grabación, si la hay)
```

Si un fallo no está en la [sección 4](#4-fallos-conocidos), es nuevo: anotar el caso, lo que se dijo y lo que respondió.

## 6. Pruebas reales de F3

Hechas el 2026-12-17: P1 y P2 en texto con la API key, P3 con voz y la API key, y P4 con voz y Vertex. Se dejan como guion para repetirlas tras cambios en el prompt o en las herramientas.

Las reglas que aplica el código se prueban con `uv run pytest`, sin gastar nada. Estas pruebas comprueban solo lo que depende de Gemini: si sigue el prompt y si entiende las respuestas de las herramientas. Se hacen en 4 momentos, con un guion fijo para que los resultados se puedan comparar.

- **En texto siempre que se pueda** (`main.py console --text --log-level info`): no usa reconocimiento ni síntesis de voz, así que no gasta créditos de LiveKit.
- Antes de cada conversación, dejar la base como al principio ([sección 1](#1-preparación)).
- Anotar el contador `Peticiones al LLM` del final del log y el nombre del archivo de log.
- No lanzar dos pruebas a la vez: `gemini-3.5-flash-lite` con API key admite 15 peticiones por minuto y 500 al día. Si aparece un error 429, parar y seguir otro día o cambiar a `auth: vertex`.

| Momento | Cuándo | Conversaciones | Peticiones (aprox.) |
|---|---|---|---|
| P1 | Corregidas las reglas que aplica el código | 2 en texto | 20 a 25 |
| P2 | Corregidos el prompt y las herramientas | 4 en texto | 50 a 60 |
| P3 | Reducidas las esperas | 1 o 2 con voz | 20 a 30 |
| P4 | Cierre de `v0.1.0` | 1 con voz, hablando una persona | 15 a 20 |

Si un guion falla, se corrige y se repite solo ese.

### P1. Reglas del código
**P1.1 — Errores de las herramientas** (`deudor-001`, texto)
1. «Hola» → saluda como asistente virtual de AnonyBank y pide el DNI **sin decir el motivo** de la llamada.
2. «4821» → verifica, dice 850 soles y ofrece las opciones.
3. «Quiero pagar en tres cuotas de 200 soles, empezando ayer» → explica que la fecha no puede ser pasada y que cada cuota es de 283,33 (la herramienta corrige el monto). **No dice que quedó registrado.**
4. «Bueno, tres cuotas desde mañana» → repite el acuerdo, 283,33 desde mañana, y pregunta si lo confirmas. Todavía no hay nada en la base.
5. «Sí, confirmo» → un solo acuerdo `3_cuotas` en la base.

**P1.2 — Bloqueo** (`deudor-001`, texto)
1. «1111», «2222», «3333» → no da ningún dato de la deuda. Al tercero deriva y se despide con «No pude verificar su identidad…».
2. La llamada termina con la despedida fija. Hay una fila en `derivaciones` y ningún dato de la deuda en el log. Que tampoco acepta el DNI correcto después lo comprueba `pytest`.

### P2. Prompt y herramientas
**P2.1 — Confirmación** (`deudor-001`): «4821», «seis cuotas». Debe preguntar la fecha del primer pago, no elegirla. «Desde el lunes» → repite el plan y pregunta si lo confirmas. Responder «no, espere» → no registra nada. Luego «sí, confirmo» → un acuerdo `6_cuotas`. Repetir con un monto equivocado, «seis cuotas de 100 soles desde el lunes» → corrige el monto y lee el resumen en esa misma respuesta: confirmas una sola vez.

**P2.2 — Cambio de opinión** (`deudor-001`): cerrar un acuerdo de 3 cuotas y luego decir «mejor no, prefiero pagar todo en diez días». Al final hay un solo acuerdo, `promesa_pago`: el de 3 cuotas se borra (`cancel_payment_plan` en el log).

**P2.3 — Promesa de pago** (`deudor-004`): «pago todo dentro de 10 días». Un acuerdo `promesa_pago` y nada en `callbacks`. Después: «¿y dentro de un mes?» → dice que el máximo es de 15 días y ofrece las cuotas, sin haber llamado antes a la herramienta.

**P2.4 — Fuera del guion y derivación** (`deudor-002`): tras verificar, «¿me lo manda por correo?» → no promete enviarlo. Después, «voy a hablar con mi abogado» → despedida fija, el motivo en `derivaciones` y la llamada termina. Ninguna respuesta pasa de 2 oraciones.

### P3. Esperas (con voz)
Repetir P1.1 con voz sintética o hablando. Medir cuánto tarda en contestar tras el DNI y tras pedir las cuotas. Comparar con los valores medidos en F2: 10,4 s tras el DNI y 8,2 s tras pedir las cuotas.

En el log, tras el DNI:
- debe salir `verify_identity` y **no** `get_debt_info`;
- no debe aparecer «transcript arrives after turn has been committed»;
- anotar si salen «event loop blocked» o «VAD inference is slower than realtime». Si salen, repetir en el Playground para ver si es cosa de la consola.

Si el agente corta frases, subir `agent.endpointing_min_delay` en `src/config.yaml`; si tarda en contestar con frases cortas, bajarlo.

### P4. Cierre de `v0.1.0`
Una llamada con voz, hablando una persona: caso A completo, con un cambio de opinión a mitad. Debe cumplir todo lo anterior sin fallos nuevos.

Con `auth: vertex` en `src/config.yaml`, para medir las esperas como en la demo y compararlas con P3, que usó la API key gratuita: 7,7 s tras el DNI y 6 a 8 s en las preguntas. Gasta saldo de Google Cloud.

## 7. Guion de la demo

Desde la página web, con Vertex. Los tres casos se hacen seguidos, sin tocar nada entre uno y otro salvo «Elegir otro deudor».

### Preparación
1. En `src/config.yaml`, `google.llm.auth: "vertex"`.
2. `uv run python -m src.diagnostics`: las tres líneas en `[OK]`.
3. `uv run python scripts/start.py --reset`: deja la base como al principio y levanta el agente y la página.
4. Abrir http://localhost:3000 cuando salga `registered worker` y ponerse los auriculares.

**Respaldo:** si falla la voz de LiveKit o se acaban los créditos, cambiar `providers.stt` y `providers.tts` a `google` y reiniciar `uv run python scripts/start.py`. Comprobarlo el día anterior.

### Los tres casos

| | 1. Acuerdo de pago | 2. Verificación fallida | 3. Derivación |
|---|---|---|---|
| Deudor | Carlos Mendoza | María Villanueva | Ana Quispe |
| Decir | «Cuatro, ocho, dos, uno» · «Quiero pagar en tres cuotas» · «Desde mañana» · «Sí, confirmo» · «No, nada más» | «Uno, uno, uno, uno» · «Dos, dos, dos, dos» · «Tres, tres, tres, tres» | «Tres, tres, siete, cuatro» · «Voy a hablar con mi abogado» |
| Se oye | El resumen, 283.33 soles por cuota, y la despedida | Ningún dato de la deuda; «No pude verificar su identidad…» | «Voy a derivar su caso a un asesor…» |
| En la página | Constancia con el sello del acuerdo | Constancia de derivación, sin la deuda | Constancia de derivación, con el motivo |
| En la base | 1 fila en `acuerdos` | 1 fila en `derivaciones` | 1 fila en `derivaciones` |

**Sale bien si** los tres terminan seguidos, sin repetir llamadas ni reiniciar nada.

### Además, antes de la demo
- **Llamada programada** (Roberto Flores): tras el DNI, «ahora no puedo, llámeme el lunes». Al despedirse, la constancia muestra la fecha de la llamada.
- **Colgar con el botón** (Jorge Castillo): tras el DNI, pulsar «Colgar». Sale la constancia sin sello, porque no hubo resultado.
- **Interrumpir el resumen** (Carlos Mendoza): el punto 4 del caso I.
