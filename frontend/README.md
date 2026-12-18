# Interfaz web

Página para hablar con el agente de cobranzas desde el navegador. Es una app de Next.js (React) que se conecta a la sala de LiveKit donde entra el agente de Python.

Tiene tres pantallas:

1. **Elegir deudor:** la lista de deudores de prueba, leída de `data/deudores.db`, sin el DNI.
2. **Llamada:** la transcripción como un acta y, al lado, el expediente, que se llena mientras se habla: identidad, deuda, propuesta y resultado.
3. **Constancia:** cómo terminó la llamada (acuerdo, llamada programada o derivación), con un sello.

El diseño está en [`DESIGN.md`](DESIGN.md).

Parte de la plantilla oficial [`agent-starter-react`](https://github.com/livekit-examples/agent-starter-react) de LiveKit (licencia MIT, ver [`LICENSE`](LICENSE)), en el commit `a22e1ba`. De ella quedan la conexión a la sesión, el visualizador de barras y el botón para activar el audio; las pantallas son propias.

## Cómo se comunica con el agente

- **El deudor elegido:** la página pide el token a `app/api/token/route.ts` con el id del deudor. El endpoint comprueba que existe y lo pone como atributo `deudor_id` del participante. El agente lo lee al empezar (`main.py`).
- **El expediente:** el agente lo publica como atributo `expediente` suyo, un JSON, cada vez que usa una herramienta (`src/expediente.py`). Nunca lleva el DNI, y la deuda solo va tras verificar la identidad.
- **El DNI en la transcripción:** lo que dice el deudor antes de verificarse se muestra con los dígitos ocultos.

## Requisitos

- Node 24 o posterior: la lista de deudores se lee con `node:sqlite`.
- La base de prueba creada (`uv run python scripts/reset_db.py`, desde la raíz).
- pnpm 9, solo para usar la página a mano: `npm install -g pnpm@9.15.9`. Node 26 ya no trae `corepack`. Sin instalarlo, se puede anteponer `npx pnpm@9.15.9` a cada comando.
- El `.env` de la raíz del repo, con las claves de LiveKit. La página usa el mismo archivo que el agente.

## Uso

Desde la raíz, un solo comando instala las dependencias si faltan y levanta el agente y la página. No hace falta instalar pnpm:

```bash
uv run python scripts/start.py   # --reset: base como al principio; --vertex: Gemini por Vertex AI
```

O a mano, con pnpm:

```bash
cd frontend
pnpm install
pnpm dev:all    # levanta el agente y la página; abre http://localhost:3000
```

Los últimos 4 dígitos del DNI de cada deudor están en la sección [Deudores de prueba](../README.md#deudores-de-prueba) del README principal.

`pnpm dev:all` arranca a la vez el agente (`uv run python main.py dev`, desde la raíz) y la página. Las líneas de cada uno salen con el prefijo `[agente]` o `[web]`. Ctrl+C cierra los dos. El log del agente se guarda en `logs/dev-AAAA-MM-DD_HH-MM-SS.log`, en la raíz.

Para levantar solo la página, con el agente ya en marcha en otra terminal: `pnpm dev`.

## Depurar

- **Log del agente** (`logs/dev-…log`): el deudor que llegó de la página, cada expediente enviado, los turnos y las herramientas. Qué buscar está en la [guía de pruebas manuales](../docs/pruebas-manuales.md#2-cómo-hablar-con-el-agente).
- **Terminal, líneas `[web]`:** `Token para deudor-00N en la sala cobranza_NNNNN` en cada llamada, y los errores del servidor de Next.js. No se guardan en archivo.
- **Consola del navegador (F12):** errores de la página y de la conexión con LiveKit.

## Claves

`pnpm dev` y `pnpm start` cargan el `.env` de la raíz con la opción `--env-file-if-exists` de Node, antes de arrancar Next.js. Solo el endpoint del token (`app/api/token/route.ts`) lee las claves de LiveKit, en el servidor. Next.js solo envía al navegador las variables que empiezan por `NEXT_PUBLIC_`, y el `.env` no tiene ninguna.

> ⚠️ El endpoint del token no tiene autenticación y responde solo en modo desarrollo. Sirve solo en local.

## Comandos

| Comando        | Qué hace                                    |
| -------------- | ------------------------------------------- |
| `pnpm dev:all` | Agente y página a la vez                    |
| `pnpm dev`     | Solo la página, en modo desarrollo          |
| `pnpm build`   | Compila para producción y pasa lint y tipos |
| `pnpm lint`    | ESLint                                      |
| `pnpm format`  | Formatea con Prettier                       |
