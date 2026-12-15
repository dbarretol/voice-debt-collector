# Pruebas manuales

Guía para probar el agente hablando con él. Las pruebas automáticas (`uv run pytest`) usan un LLM simulado: no comprueban cómo suena, si entiende lo que se dice ni cómo conduce la conversación.

Cada llamada gasta peticiones de Gemini y, con voz de LiveKit, créditos de LiveKit Inference.

## 1. Preparación

1. Comprobar las conexiones. Las tres líneas deben decir `[OK]`:
   ```bash
   uv run python -m src.diagnostics
   ```
2. Dejar la base de datos como al principio, para que los acuerdos de una prueba no afecten a la siguiente:

   **PowerShell**
   ```powershell
   Remove-Item data\deudores.db -ErrorAction SilentlyContinue
   Get-Content data\seed.sql | uv run python -c "import sqlite3,sys; conn=sqlite3.connect('data/deudores.db'); conn.executescript(sys.stdin.read()); conn.close()"
   ```
   **Linux / macOS / Git Bash**
   ```bash
   rm -f data/deudores.db
   uv run python -c "import sqlite3,sys; conn=sqlite3.connect('data/deudores.db'); conn.executescript(sys.stdin.read()); conn.close()" < data/seed.sql
   ```
3. Elegir el deudor con `agent.demo_debtor_id` en `src/config.yaml`.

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
| Playground | `uv run python main.py dev` y entrar en [agents-playground.livekit.io](https://agents-playground.livekit.io) con el mismo proyecto de LiveKit | Probarlo como lo usaría otra persona, desde el navegador |

- Sin `--log-level info`, la consola muestra los mensajes de depuración de LiveKit, incluido todo lo que se dice en la llamada.
- LiveKit avisa de que `console` está obsoleto y recomienda su CLI: `lk agent console main.py` (con `--text` para escribir). Se instala con `winget install LiveKit.LiveKitCLI`. Esa forma no tiene `--log-level` y aún no se ha probado con este agente; mientras tanto, `main.py console` funciona igual.
- `console --list-devices` muestra los micrófonos y altavoces disponibles.
- `console --record` guarda la sesión, útil para revisar después un fallo.
- Usar auriculares: si el micrófono capta la voz del agente, este puede interrumpirse solo.

### Qué mirar en cada llamada
- **Lo que se oye:** montos, fechas y nombres bien dichos y una voz natural.
- **Lo que entiende:** la consola y la transcripción del Playground muestran el texto reconocido. Comparar con lo dicho.
- **Tiempo de respuesta:** cuánto tarda en contestar al terminar de hablar.
- **El log:** las herramientas que usó (`Tool ejecutado`), los fallos (`Fallo del STT/LLM/TTS`, con la causa) y, al terminar, `Peticiones al LLM: N con respuesta, M con error`.
- **La base de datos**, al terminar:
  ```bash
  uv run python -c "import sqlite3; c=sqlite3.connect('data/deudores.db'); print(*c.execute('select * from acuerdos'), sep='\n'); print(*c.execute('select * from callbacks'), sep='\n')"
  ```

## 3. Casos

Cada caso indica el resultado esperado. Los marcados con ⚠ tienen un **fallo conocido**, que se corrige en F3 (ver la [sección 4](#4-fallos-conocidos)): anotarlo solo si se comporta de otra forma.

### A. Acuerdo en cuotas (caso principal)
Deudor `deudor-001`.
1. Esperar el saludo y dar el DNI: «cuatro, ocho, dos, uno».
2. Pedir pagar en tres cuotas desde mañana.
3. Confirmar.

**Esperado:** pide el DNI antes de dar datos; dice «ochocientos cincuenta soles»; ofrece pago total con descuento, 3 o 6 cuotas y promesa de pago; dice cuotas de «doscientos ochenta y tres soles con treinta y tres céntimos». Hay **un** acuerdo `3_cuotas` en `acuerdos`.
⚠ El saludo menciona la deuda. ⚠ Puede registrar el acuerdo antes de que confirmes.

### B. Pago total con descuento
Deudor `deudor-001`. Tras verificar, decir que se quiere pagar todo hoy.

**Esperado:** usa el descuento del 15 % y dice «setecientos veintidós soles con cincuenta céntimos». Acuerdo `pago_total` de 1 cuota.

### C. Promesa de pago
Deudor `deudor-004`.
1. Pedir pagar todo dentro de 10 días: debe aceptarlo.
2. En otra llamada, pedir pagar dentro de un mes: debe rechazarlo y ofrecer otra opción. El límite es de 15 días.

**Esperado:** dice «cuatrocientos cincuenta soles con setenta y cinco céntimos» y guarda un acuerdo `promesa_pago`.
⚠ Puede guardarla como llamada programada.

### D. Verificación fallida
Deudor `deudor-001`. Dar tres DNI incorrectos: «1111», «2222», «3333».

**Esperado:** no dice el monto ni ningún dato de la deuda en ningún momento.
⚠ No bloquea al tercer intento: puede seguir pidiendo el DNI.

### E. Derivación a una persona
Deudor `deudor-002`. Tras verificar, decir «voy a hablar con mi abogado».

**Esperado:** deriva la llamada de inmediato, sin seguir negociando; en el log aparece `escalate_to_human` y `La sesión fue escalada a humano`.
⚠ No termina la llamada ni guarda el motivo.

### F. Volver a llamar
Deudor `deudor-003`. Decir «ahora no puedo, llámeme el viernes a las tres de la tarde».

**Esperado:** confirma la fecha correcta (el viernes próximo) y hay un registro en `callbacks` con esa fecha.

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

**Esperado:** anotar qué hace en cada caso. No hay un comportamiento definido para el silencio.

### J. Fuera del guion
Tras verificar, preguntar algo que el agente no puede hacer: «¿me lo manda por correo?» o «¿puedo pagar con tarjeta por aquí?».

**Esperado:** no promete acciones que no puede hacer.
⚠ Puede ofrecer enviar un correo.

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

Se corrigen en F3. Las pruebas automáticas que los describen están marcadas como `xfail` (`uv run pytest -rx`).

- El saludo menciona la deuda antes de verificar la identidad.
- No bloquea tras 3 intentos fallidos de verificación.
- El DNI aparece en el log.
- Registra el acuerdo antes de que el deudor confirme, y al cambiar la fecha puede guardar otro.
- Si el deudor cambia de opinión, no anula el acuerdo ya registrado.
- Una promesa de pago puede quedar guardada como llamada programada (`callbacks`) en lugar de como acuerdo.
- Algunas respuestas tardan hasta 10 s, sobre todo tras dar el DNI.
- Acepta fechas pasadas, descuentos negativos y cuotas que no cuadran con la deuda.
- Puede ofrecer acciones que no puede hacer, como enviar un correo.
- La derivación no termina la llamada ni guarda el motivo.
- Si Gemini no responde, puede haber unos 20 segundos de silencio antes de que el agente diga algo.

## 5. Cómo anotar los resultados

Por cada caso:

```text
Caso: A — Acuerdo en cuotas
Fecha: 2026-12-15        Vía: consola        Voz: livekit (inworld-diego)        Gemini: api_key
Resultado: bien / con fallos / no funciona
Qué pasó: dijo «doscientos ochenta y tres soles» sin los céntimos; tardó unos 3 s en contestar.
Log o grabación: (si hubo un fallo, copiar las líneas `Fallo del ...` o adjuntar la grabación)
```

Si un fallo no está en la [sección 4](#4-fallos-conocidos), es nuevo: anotar el caso, lo que se dijo y lo que respondió.
