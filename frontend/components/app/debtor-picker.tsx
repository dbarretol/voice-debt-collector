'use client';

import { PhoneIcon, WarningIcon } from '@phosphor-icons/react';
import { useFocusOnMount } from '@/hooks/use-focus-on-mount';
import { type Deudor, soles } from '@/lib/expediente';

interface DebtorPickerProps {
  deudores: Deudor[];
  elegido: string;
  onElegir: (id: string) => void;
  onLlamar: () => void;
  error: string | null;
}

const COLUMNAS =
  'grid grid-cols-[28px_minmax(0,1fr)_auto] gap-x-4 sm:grid-cols-[32px_minmax(0,1fr)_140px_96px]';

/** Antes de la llamada: una lista de deudores ficticios, sin el DNI. */
export function DebtorPicker({ deudores, elegido, onElegir, onLlamar, error }: DebtorPickerProps) {
  const nombre = deudores.find((d) => d.id === elegido)?.nombre;
  // El foco va al título, también al volver de una llamada.
  const titulo = useFocusOnMount<HTMLHeadingElement>();

  return (
    <main className="mx-auto flex w-full max-w-[760px] flex-col gap-8 px-6 pt-12 pb-12 md:pt-16">
      <div className="flex flex-col gap-2">
        <h1
          ref={titulo}
          tabIndex={-1}
          className="text-[32px] leading-10 font-semibold focus:outline-none"
        >
          Elija a quién llamar
        </h1>
        <p className="text-lapiz max-w-[60ch]">
          Usted hará de deudor. El agente le pedirá los últimos 4 dígitos del DNI; los de cada
          deudor de prueba están en el{' '}
          <a
            href="https://github.com/dbarretol/voice-debt-collector#deudores-de-prueba"
            className="enlace"
          >
            README del proyecto
          </a>
          .
        </p>
      </div>

      {error && (
        <p
          role="alert"
          className="border-derivacion/40 text-derivacion flex items-start gap-2 rounded-md border bg-white px-4 py-3"
        >
          <WarningIcon weight="bold" className="mt-1 size-4 shrink-0" aria-hidden />
          {error}
        </p>
      )}

      <fieldset className="border-regla bg-hoja overflow-hidden rounded-md border">
        <legend className="sr-only">Deudor</legend>
        <div className={`${COLUMNAS} border-regla text-lapiz border-b px-5 py-3 text-sm`}>
          <span />
          <span>Nombre</span>
          <span className="text-right">Deuda</span>
          <span className="hidden text-right sm:block">Mora</span>
        </div>
        {deudores.map((deudor) => {
          const activo = deudor.id === elegido;
          return (
            <label
              key={deudor.id}
              className={`${COLUMNAS} border-linea has-[:focus-visible]:outline-sello min-h-14 cursor-pointer items-center border-b px-5 py-2 last:border-b-0 has-[:focus-visible]:outline-2 has-[:focus-visible]:-outline-offset-2 ${activo ? 'bg-sello-claro' : 'hover:bg-[#f7f8fa]'}`}
            >
              <input
                type="radio"
                name="deudor"
                value={deudor.id}
                checked={activo}
                onChange={() => onElegir(deudor.id)}
                className="accent-sello size-[18px] focus-visible:outline-none"
              />
              <span className={activo ? 'font-semibold' : undefined}>{deudor.nombre}</span>
              <span className="cifras text-right font-serif text-[17px]">
                {soles(deudor.montoTotal)}
                <span className="text-lapiz block font-sans text-sm sm:hidden">
                  {deudor.diasMora} días de mora
                </span>
              </span>
              <span className="cifras text-lapiz hidden text-right text-[15px] sm:block">
                {deudor.diasMora} días
              </span>
            </label>
          );
        })}
      </fieldset>

      <div className="flex flex-col items-start gap-3">
        <button
          type="button"
          onClick={onLlamar}
          className="bg-sello hover:bg-sello-oscuro inline-flex min-h-12 items-center gap-2.5 rounded-md px-7 font-semibold text-white"
        >
          <PhoneIcon weight="bold" className="size-[18px]" aria-hidden />
          Llamar a {nombre}
        </button>
        <p className="text-lapiz text-sm">El navegador le pedirá permiso para usar el micrófono.</p>
      </div>
    </main>
  );
}
