'use client';

import { useEffect, useRef } from 'react';

export type Turno = {
  id: string;
  quien: 'Agente' | 'Usted';
  texto: string;
};

interface ActaProps {
  turnos: Turno[];
  /** El agente sigue diciendo el último turno: va en Lápiz hasta que termina. */
  hablando?: boolean;
  /** Durante la llamada, los lectores de pantalla anuncian cada turno nuevo. */
  enVivo?: boolean;
  vacio: string;
  className?: string;
}

/** La transcripción como un acta: quién habla en una columna fija, sin burbujas de chat. */
export function Acta({ turnos, hablando = false, enVivo = false, vacio, className }: ActaProps) {
  const final = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (enVivo) final.current?.scrollIntoView({ block: 'nearest' });
  }, [turnos, enVivo]);

  if (turnos.length === 0) {
    return <p className={`text-lapiz ${className ?? ''}`}>{vacio}</p>;
  }

  return (
    <ol
      aria-live={enVivo ? 'polite' : undefined}
      aria-label="Transcripción"
      className={`flex flex-col gap-4 ${className ?? ''}`}
    >
      {turnos.map((turno, index) => {
        const enCurso = hablando && index === turnos.length - 1 && turno.quien === 'Agente';
        return (
          <li
            key={turno.id}
            ref={index === turnos.length - 1 ? final : undefined}
            className="grid grid-cols-[64px_minmax(0,1fr)] items-baseline gap-4 sm:grid-cols-[72px_minmax(0,1fr)]"
          >
            <span
              className={`text-sm font-semibold ${turno.quien === 'Agente' ? 'text-sello' : 'text-lapiz'}`}
            >
              {turno.quien}
            </span>
            <p className={`max-w-[62ch] ${enCurso ? 'text-lapiz' : ''}`}>{turno.texto}</p>
          </li>
        );
      })}
    </ol>
  );
}
