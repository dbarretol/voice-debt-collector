'use client';

import { useCallback, useMemo, useRef, useState } from 'react';
import { TokenSource } from 'livekit-client';
import { useSession } from '@livekit/components-react';
import { AgentSessionProvider } from '@/components/agents-ui/agent-session-provider';
import { StartAudioButton } from '@/components/agents-ui/start-audio-button';
import { CallView, type LlamadaTerminada } from '@/components/app/call-view';
import { Constancia } from '@/components/app/constancia';
import { DebtorPicker } from '@/components/app/debtor-picker';
import type { Deudor } from '@/lib/expediente';

type Fase = 'elegir' | 'llamada' | 'constancia';

const AGENTE_NO_RESPONDE =
  'El agente no respondió. Compruebe que está en marcha con pnpm dev:all y vuelva a llamar.';

function mensajeDeError(error: unknown): string {
  if (error instanceof Error && error.name === 'NotAllowedError') {
    return 'El navegador no dio permiso para usar el micrófono. Permítalo junto a la barra de direcciones y vuelva a llamar.';
  }
  if (error instanceof Error && error.name === 'NotFoundError') {
    return 'No se encontró ningún micrófono. Conecte uno y vuelva a llamar.';
  }
  const detalle = error instanceof Error ? error.message : String(error);
  return `No se pudo conectar con LiveKit: ${detalle}`;
}

export function App({ deudores }: { deudores: Deudor[] }) {
  const [deudorId, setDeudorId] = useState(deudores[0].id);
  // El token se pide al llamar; el ref le dice a quién, sin rehacer la sesión.
  const deudorRef = useRef(deudorId);
  const elegir = useCallback((id: string) => {
    deudorRef.current = id;
    setDeudorId(id);
  }, []);

  const tokenSource = useMemo(
    () =>
      TokenSource.literal(async () => {
        const res = await fetch('/api/token', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ deudor_id: deudorRef.current }),
        });
        if (!res.ok) throw new Error(await res.text());
        return res.json();
      }),
    []
  );
  const session = useSession(tokenSource);

  const [fase, setFase] = useState<Fase>('elegir');
  const [error, setError] = useState<string | null>(null);
  const [ultima, setUltima] = useState<LlamadaTerminada | null>(null);
  const deudor = deudores.find((d) => d.id === deudorId) ?? deudores[0];

  const { start, end } = session;
  const llamar = useCallback(() => {
    setError(null);
    setFase('llamada');
    start().catch((e: unknown) => {
      setError(mensajeDeError(e));
      setFase('elegir');
      end();
    });
  }, [start, end]);

  const terminar = useCallback((llamada: LlamadaTerminada) => {
    setUltima(llamada);
    setFase('constancia');
  }, []);

  const fallar = useCallback(() => {
    setError(AGENTE_NO_RESPONDE);
    setFase('elegir');
  }, []);

  return (
    <AgentSessionProvider session={session}>
      {fase === 'elegir' && (
        <DebtorPicker
          deudores={deudores}
          elegido={deudorId}
          onElegir={elegir}
          onLlamar={llamar}
          error={error}
        />
      )}
      {fase === 'llamada' && <CallView deudor={deudor} onTerminar={terminar} onFallo={fallar} />}
      {fase === 'constancia' && ultima && (
        <Constancia
          llamada={ultima}
          onLlamarDeNuevo={llamar}
          onElegirOtro={() => setFase('elegir')}
        />
      )}
      <StartAudioButton
        label="Activar el audio del agente"
        className="bg-sello fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-md px-5 py-3 font-semibold text-white"
      />
    </AgentSessionProvider>
  );
}
