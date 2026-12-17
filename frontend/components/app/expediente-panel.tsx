'use client';

import { useState } from 'react';
import { CaretDownIcon, CheckIcon, ClockIcon, XIcon } from '@phosphor-icons/react';
import { type Expediente, describirIdentidad, describirPlan, fecha, soles } from '@/lib/expediente';

type Tono = 'acuerdo' | 'aviso' | 'derivacion' | 'lapiz';

const COLOR: Record<Tono, string> = {
  acuerdo: 'text-acuerdo',
  aviso: 'text-aviso',
  derivacion: 'text-derivacion',
  lapiz: 'text-lapiz',
};

const ICONO: Record<Exclude<Tono, 'lapiz'>, typeof CheckIcon> = {
  acuerdo: CheckIcon,
  aviso: ClockIcon,
  derivacion: XIcon,
};

/** Un estado con color, icono y texto: nunca solo el color. */
function Estado({ tono, children }: { tono: Tono; children: React.ReactNode }) {
  const Icono = tono === 'lapiz' ? null : ICONO[tono];
  return (
    <span className={`inline-flex items-start gap-1.5 text-sm ${COLOR[tono]}`}>
      {Icono && <Icono weight="bold" className="mt-[3px] size-4 shrink-0" aria-hidden />}
      <span>{children}</span>
    </span>
  );
}

function Paso({
  numero,
  titulo,
  hecho,
  children,
}: {
  numero: number;
  titulo: string;
  hecho: boolean;
  children: React.ReactNode;
}) {
  return (
    <li className="border-linea grid grid-cols-[28px_minmax(0,1fr)] gap-3 border-t py-3.5">
      <span className="text-lapiz text-[15px] font-semibold">{numero}</span>
      <div className="flex flex-col gap-1">
        <span className={`text-[15px] font-semibold ${hecho ? '' : 'text-lapiz'}`}>{titulo}</span>
        {children}
      </div>
    </li>
  );
}

function identidadTono(expediente: Expediente): Tono {
  const { estado, intentos_fallidos } = expediente.identidad;
  if (estado === 'verificada') return 'acuerdo';
  if (estado === 'bloqueada') return 'derivacion';
  return intentos_fallidos > 0 ? 'aviso' : 'lapiz';
}

export function describirResultado(resultado: NonNullable<Expediente['resultado']>): {
  texto: string;
  tono: Tono;
} {
  switch (resultado.tipo) {
    case 'acuerdo':
      return { texto: `Acuerdo registrado, N.º ${resultado.acuerdo_id}`, tono: 'acuerdo' };
    case 'llamada_programada':
      return { texto: `Llamada programada para el ${fecha(resultado.fecha)}`, tono: 'aviso' };
    case 'derivacion':
      return { texto: 'Derivada a un asesor', tono: 'derivacion' };
  }
}

function pasoActual(expediente: Expediente): string {
  if (expediente.resultado) return 'paso 4 de 4, resultado';
  if (expediente.propuesta) return 'paso 3 de 4, propuesta';
  if (expediente.deuda) return 'paso 2 de 4, deuda';
  return 'paso 1 de 4, identidad';
}

interface ExpedientePanelProps {
  expediente: Expediente;
  /** Al terminar: los mismos pasos, sin el monto grande. */
  resumen?: boolean;
  pie?: React.ReactNode;
  className?: string;
}

/** Los cuatro pasos de la cobranza. Cada uno muestra su dato cuando el agente lo obtiene. */
export function ExpedientePanel({
  expediente,
  resumen = false,
  pie,
  className,
}: ExpedientePanelProps) {
  // En el móvil va plegado en una línea con el paso actual.
  const [abierto, setAbierto] = useState(false);
  const { identidad, deuda, propuesta, resultado } = expediente;

  return (
    <aside
      aria-label="Expediente"
      className={`border-regla bg-hoja rounded-md border px-6 py-5 ${className ?? ''}`}
    >
      <h2 className="text-[17px] leading-6 font-semibold">
        <button
          type="button"
          onClick={() => setAbierto(!abierto)}
          aria-expanded={abierto}
          className="flex w-full items-center justify-between gap-3 text-left md:hidden"
        >
          <span>
            Expediente<span className="text-lapiz font-normal">: {pasoActual(expediente)}</span>
          </span>
          <CaretDownIcon
            aria-hidden
            className={`size-4 shrink-0 transition-transform ${abierto ? 'rotate-180' : ''}`}
          />
        </button>
        <span className="hidden md:inline">Expediente</span>
      </h2>

      <div className={`${abierto ? 'block' : 'hidden'} mt-3 md:block`}>
        <ol>
          <Paso numero={1} titulo="Identidad" hecho={identidad.estado !== 'pendiente'}>
            <span
              key={`${identidad.estado}-${identidad.intentos_fallidos}`}
              className="animate-aparece"
            >
              <Estado tono={identidadTono(expediente)}>{describirIdentidad(identidad)}</Estado>
            </span>
          </Paso>

          <Paso numero={2} titulo="Deuda" hecho={deuda !== null}>
            {deuda === null ? (
              <Estado tono="lapiz">Se muestra al verificar la identidad</Estado>
            ) : resumen ? (
              <span className="cifras text-lapiz text-sm">
                {soles(deuda.monto_total)}, {deuda.dias_mora} días de mora
              </span>
            ) : (
              <div className="animate-aparece flex flex-col gap-1">
                <span className="cifras font-serif text-[28px] leading-[34px] font-semibold">
                  {soles(deuda.monto_total)}
                </span>
                <span className="cifras text-lapiz text-sm">
                  {deuda.dias_mora} días de mora. Pago total con {deuda.descuento_maximo_porcentaje}{' '}
                  % de descuento: {soles(deuda.pago_total_con_descuento_maximo)}
                </span>
              </div>
            )}
          </Paso>

          <Paso numero={3} titulo="Propuesta" hecho={propuesta !== null}>
            {propuesta === null ? (
              <Estado tono="lapiz">Cuando el deudor elija cómo pagar</Estado>
            ) : (
              <div key={propuesta.estado} className="animate-aparece flex flex-col gap-1">
                {!resumen && (
                  <span className="cifras text-[15px] leading-[22px]">
                    {describirPlan(propuesta)}
                  </span>
                )}
                {propuesta.estado === 'pendiente' ? (
                  <Estado tono="aviso">Esperando su confirmación</Estado>
                ) : (
                  <Estado tono="acuerdo">Confirmada por el deudor</Estado>
                )}
              </div>
            )}
          </Paso>

          <Paso numero={4} titulo="Resultado" hecho={resultado !== null}>
            {resultado === null ? (
              <Estado tono="lapiz">Se completa al terminar la llamada</Estado>
            ) : (
              <span key={resultado.tipo} className="animate-aparece">
                <Estado tono={describirResultado(resultado).tono}>
                  {describirResultado(resultado).texto}
                </Estado>
              </span>
            )}
          </Paso>
        </ol>
        {pie}
      </div>
    </aside>
  );
}

export { Estado };
