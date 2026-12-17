# Interfaz web

Página para hablar con el agente de cobranzas desde el navegador. Es una app de Next.js (React) que se conecta a la sala de LiveKit donde entra el agente de Python.

Parte de la plantilla oficial [`agent-starter-react`](https://github.com/livekit-examples/agent-starter-react) de LiveKit (licencia MIT, ver [`LICENSE`](LICENSE)), en el commit `a22e1ba`. Se quitó lo que este agente no usa: cámara, pantalla compartida, avatar, el widget emergente y los visualizadores distintos del de barras.

## Requisitos

- Node 24 o posterior.
- pnpm 9. Si no lo tienes instalado, antepón `npx pnpm@9.15.9` a cada comando de `pnpm`.
- El `.env` de la raíz del repo, con las claves de LiveKit. La página usa el mismo archivo que el agente.

## Uso

```bash
cd frontend
pnpm install
pnpm dev:all    # levanta el agente y la página; abre http://localhost:3000
```

`pnpm dev:all` arranca a la vez el agente (`uv run python main.py dev`, desde la raíz) y la página. Las líneas de cada uno salen con el prefijo `[agente]` o `[web]`. Ctrl+C cierra los dos. El log del agente se guarda en `logs/dev-AAAA-MM-DD_HH-MM-SS.log`, en la raíz.

Para levantar solo la página, con el agente ya en marcha en otra terminal: `pnpm dev`.

## Claves

`pnpm dev` y `pnpm start` cargan el `.env` de la raíz con la opción `--env-file-if-exists` de Node, antes de arrancar Next.js. Solo el endpoint del token (`app/api/token/route.ts`) lee las claves de LiveKit, en el servidor. Next.js solo envía al navegador las variables que empiezan por `NEXT_PUBLIC_`, y el `.env` no tiene ninguna.

> ⚠️ El endpoint del token no tiene autenticación y la plantilla lo bloquea fuera de desarrollo. Sirve solo en local.

## Comandos

| Comando        | Qué hace                                    |
| -------------- | ------------------------------------------- |
| `pnpm dev:all` | Agente y página a la vez                    |
| `pnpm dev`     | Solo la página, en modo desarrollo          |
| `pnpm build`   | Compila para producción y pasa lint y tipos |
| `pnpm lint`    | ESLint                                      |
| `pnpm format`  | Formatea con Prettier                       |
