'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Track } from 'livekit-client';
import {
  type AgentState,
  type ReceivedMessage,
  useAgent,
  useSessionContext,
  useSessionMessages,
  useTrackToggle,
} from '@livekit/components-react';
import { MicrophoneIcon, MicrophoneSlashIcon } from '@phosphor-icons/react';
import { AgentAudioVisualizerBar } from '@/components/agents-ui/agent-audio-visualizer-bar';
import { Acta, type Turno } from '@/components/app/acta';
import { ExpedientePanel } from '@/components/app/expediente-panel';
import { useFocusOnMount } from '@/hooks/use-focus-on-mount';
import {
  type Deudor,
  EXPEDIENTE_VACIO,
  type Expediente,
  duracion,
  parseExpediente,
} from '@/lib/expediente';

/** Lo que queda de la llamada para la constancia. */
export type LlamadaTerminada = {
  deudor: Deudor;
  expediente: Expediente;
  turnos: Turno[];
  inicio: number;
  fin: number;
  colgo: 'agente' | 'usuario';
};

const ESTADOS: Partial<Record<AgentState, string>> = {
  listening: 'El agente escucha',
  thinking: 'El agente piensa',
  speaking: 'El agente habla',
};

// Números en cifras o con palabras, como los escribe el STT: «1234» o «uno dos tres cuatro».
// La misma lista que oculta el DNI en el log (src/session_log.py).
const NUMEROS = new RegExp(
  '\\d|(?<!\\p{L})(?:cero|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|' +
    'trece|catorce|quince|dieci\\p{L}+|veinte|veinti\\p{L}+|treinta|cuarenta|cincuenta|sesenta|' +
    'setenta|ochenta|noventa|cien|ciento|\\p{L}+cient[oa]s|quinient[oa]s|mil)(?!\\p{L})',
  'giu'
);

/** Lo que dice el deudor antes de verificar su identidad: el DNI no se muestra. */
function ocultarNumeros(texto: string): string {
  return texto.replace(NUMEROS, '#');
}

/** Junta los turnos seguidos de quien habla: el STT a veces parte una frase en dos. */
function juntarTurnos(turnos: Turno[]): Turno[] {
  const juntos: Turno[] = [];
  for (const turno of turnos) {
    const anterior = juntos.at(-1);
    if (anterior && anterior.quien === turno.quien) {
      juntos[juntos.length - 1] = { ...anterior, texto: `${anterior.texto} ${turno.texto}` };
    } else {
      juntos.push(turno);
    }
  }
  return juntos;
}

function aTurno(message: ReceivedMessage, ocultar: boolean): Turno {
  const esAgente =
    message.type === 'agentTranscript' ||
    (message.type !== 'userTranscript' && !message.from?.isLocal);
  const texto = message.message;
  return {
    id: message.id,
    quien: esAgente ? 'Agente' : 'Usted',
    texto: !esAgente && ocultar ? ocultarNumeros(texto) : texto,
  };
}

interface CallViewProps {
  deudor: Deudor;
  onTerminar: (llamada: LlamadaTerminada) => void;
  /** El agente no llegó a entrar a la sala. */
  onFallo: () => void;
}

/** Durante la llamada: la llamada a la izquierda y el expediente a la derecha. */
export function CallView({ deudor, onTerminar, onFallo }: CallViewProps) {
  const { end } = useSessionContext();
  const agent = useAgent();
  const { messages } = useSessionMessages();
  const microfono = useTrackToggle({ source: Track.Source.Microphone });
  const titulo = useFocusOnMount<HTMLHeadingElement>();

  // El agente manda el expediente como atributo. Se guarda el último: cuando el agente
  // sale de la sala, sus atributos desaparecen.
  const [expediente, setExpediente] = useState<Expediente>(EXPEDIENTE_VACIO);
  const atributo = agent.attributes?.expediente;
  useEffect(() => {
    const nuevo = parseExpediente(atributo);
    if (nuevo) setExpediente(nuevo);
  }, [atributo]);

  // Lo que dijo el deudor mientras no estaba verificado se muestra sin dígitos.
  const verificado = expediente.identidad.estado === 'verificada';
  const ocultos = useRef(new Set<string>());
  useEffect(() => {
    if (verificado) return;
    for (const message of messages) ocultos.current.add(message.id);
  }, [messages, verificado]);
  const turnos = useMemo(
    () =>
      juntarTurnos(
        messages
          .filter((message) => message.message.trim())
          .map((message) => aTurno(message, !verificado || ocultos.current.has(message.id)))
      ),
    [messages, verificado]
  );

  const [inicio] = useState(() => Date.now());
  const [ahora, setAhora] = useState(inicio);
  useEffect(() => {
    const reloj = setInterval(() => setAhora(Date.now()), 1000);
    return () => clearInterval(reloj);
  }, []);

  const terminada = useRef(false);
  const terminar = useCallback(
    (colgo: LlamadaTerminada['colgo']) => {
      if (terminada.current) return;
      terminada.current = true;
      end();
      onTerminar({ deudor, expediente, turnos, inicio, fin: Date.now(), colgo });
    },
    [end, onTerminar, deudor, expediente, turnos, inicio]
  );

  // Cuando el agente sale de la sala, la llamada terminó. Si nunca entró, es un fallo.
  const agenteEntro = useRef(false);
  if (agent.isConnected) agenteEntro.current = true;
  useEffect(() => {
    if (agent.state !== 'failed' || terminada.current) return;
    if (agenteEntro.current) {
      terminar('agente');
    } else {
      terminada.current = true;
      end();
      onFallo();
    }
  }, [agent.state, terminar, end, onFallo]);

  const estado = ESTADOS[agent.state] ?? 'Conectando con el agente…';

  return (
    <main className="mx-auto flex w-full max-w-[1180px] flex-col gap-6 px-4 py-6 md:flex-row md:items-stretch md:px-6 md:py-8">
      <section
        aria-label="Llamada"
        className="border-regla bg-hoja flex min-w-0 flex-col rounded-md border md:h-[min(720px,calc(100svh-200px))] md:min-h-[520px] md:flex-[999_1_560px]"
      >
        <div className="border-regla flex flex-wrap items-center justify-between gap-4 border-b px-6 py-5">
          <div className="flex flex-col gap-0.5">
            <h1
              ref={titulo}
              tabIndex={-1}
              className="text-2xl leading-8 font-semibold focus:outline-none"
            >
              {deudor.nombre}
            </h1>
            <span className="cifras text-lapiz text-sm">
              En llamada, {duracion(ahora - inicio)}
            </span>
          </div>
          <div className="bg-sello-claro text-sello flex items-center gap-3 rounded-full px-3.5 py-2">
            <AgentAudioVisualizerBar
              size="icon"
              barCount={4}
              state={agent.state}
              audioTrack={agent.microphoneTrack}
              aria-hidden
              className="h-5 gap-[3px]"
            />
            <span className="text-[15px] font-semibold">{estado}</span>
          </div>
        </div>

        <div className="min-h-[280px] flex-1 overflow-y-auto px-6 py-5">
          <Acta
            turnos={turnos}
            hablando={agent.state === 'speaking'}
            enVivo
            vacio="El agente saluda en cuanto entra a la llamada."
          />
        </div>

        <div className="border-regla flex flex-wrap items-center justify-between gap-3 border-t px-6 py-4">
          <button
            type="button"
            onClick={() => microfono.toggle()}
            disabled={microfono.pending}
            className="border-regla hover:bg-papel inline-flex min-h-11 items-center gap-2 rounded-md border bg-white px-4.5 text-[15px] font-medium disabled:opacity-60"
          >
            {microfono.enabled ? (
              <MicrophoneIcon weight="bold" className="size-[18px]" aria-hidden />
            ) : (
              <MicrophoneSlashIcon
                weight="bold"
                className="text-derivacion size-[18px]"
                aria-hidden
              />
            )}
            {microfono.enabled ? 'Silenciar micrófono' : 'Activar micrófono'}
          </button>
          <button
            type="button"
            onClick={() => terminar('usuario')}
            className="bg-derivacion hover:bg-derivacion-oscuro min-h-11 rounded-md px-5.5 text-[15px] font-semibold text-white"
          >
            Colgar
          </button>
        </div>
      </section>

      <ExpedientePanel
        expediente={expediente}
        className="order-first min-w-0 md:order-none md:flex-[1_1_340px] md:self-start"
      />
    </main>
  );
}
