'use client';

import { useState } from 'react';
import { Acta } from '@/components/app/acta';
import type { LlamadaTerminada } from '@/components/app/call-view';
import { ExpedientePanel } from '@/components/app/expediente-panel';
import { useFocusOnMount } from '@/hooks/use-focus-on-mount';
import {
  type Expediente,
  duracion,
  fecha,
  fechaYHora,
  mayuscula,
  nombrePlan,
  soles,
} from '@/lib/expediente';

type Sello = { titulo: string; detalle: string; color: string };

function Dato({ etiqueta, children }: { etiqueta: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-lapiz text-sm">{etiqueta}</dt>
      <dd className="text-[17px] font-medium">{children}</dd>
    </div>
  );
}

function Monto({ valor, grande = false }: { valor: number; grande?: boolean }) {
  return (
    <span
      className={`cifras font-serif ${grande ? 'text-[40px] leading-[44px] font-semibold' : 'font-medium'}`}
    >
      {soles(valor)}
    </span>
  );
}

/** Título, datos, explicación y sello según cómo terminó la llamada. */
function contenido(llamada: LlamadaTerminada) {
  const { expediente, deudor } = llamada;
  const { resultado, propuesta } = expediente;
  const dia = new Date(llamada.fin).toLocaleDateString('es-PE', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
  const deudaTotal = (
    <Dato etiqueta="Deuda total">
      <Monto valor={expediente.deuda?.monto_total ?? deudor.montoTotal} />
    </Dato>
  );

  if (resultado?.tipo === 'acuerdo' && propuesta) {
    const cuotas = propuesta.num_cuotas > 1;
    return {
      titulo: `Acuerdo de pago con ${deudor.nombre}`,
      datos: (
        <>
          <Dato etiqueta="Plan">{nombrePlan(propuesta.tipo_plan)}</Dato>
          <Dato etiqueta={cuotas ? 'Cada cuota' : 'Monto'}>
            <Monto valor={propuesta.monto_cuota} grande />
          </Dato>
          <Dato etiqueta={cuotas ? 'Primer pago' : 'Fecha de pago'}>
            {mayuscula(fecha(propuesta.fecha_primer_pago))}
          </Dato>
          {deudaTotal}
        </>
      ),
      texto: `El deudor confirmó el resumen que leyó el agente. El acuerdo quedó guardado en la base de datos de la demo con el número ${resultado.acuerdo_id}.`,
      sello: {
        titulo: 'Acuerdo registrado',
        detalle: `N.º ${resultado.acuerdo_id}, ${dia}`,
        color: 'var(--color-sello)',
      } satisfies Sello,
    };
  }

  if (resultado?.tipo === 'llamada_programada') {
    return {
      titulo: `Llamada programada con ${deudor.nombre}`,
      datos: (
        <>
          <Dato etiqueta="Fecha de la llamada">{mayuscula(fecha(resultado.fecha))}</Dato>
          <Dato etiqueta="Motivo">{mayuscula(resultado.motivo)}</Dato>
          {deudaTotal}
        </>
      ),
      texto: 'El deudor pidió que lo llamen otro día para decidir. No hay acuerdo de pago todavía.',
      sello: {
        titulo: 'Llamada programada',
        detalle: dia,
        color: 'var(--color-aviso)',
      } satisfies Sello,
    };
  }

  if (resultado?.tipo === 'derivacion') {
    return {
      titulo: `Llamada de ${deudor.nombre} derivada a un asesor`,
      datos: <Dato etiqueta="Motivo">{mayuscula(resultado.motivo)}</Dato>,
      texto:
        'Un asesor de AnonyBank se comunicará con el deudor. En la demo la derivación es simulada: se guarda el motivo, pero no se transfiere la llamada.',
      sello: {
        titulo: 'Derivada a un asesor',
        detalle: dia,
        color: 'var(--color-derivacion)',
      } satisfies Sello,
    };
  }

  return {
    titulo: `Llamada con ${deudor.nombre} sin acuerdo`,
    datos: deudaTotal,
    texto:
      llamada.colgo === 'usuario'
        ? 'Usted colgó antes de llegar a un acuerdo. No se guardó nada.'
        : 'El agente terminó la llamada sin registrar un acuerdo.',
    sello: null,
  };
}

function cierre(expediente: Expediente, colgo: LlamadaTerminada['colgo']): string {
  if (colgo === 'usuario') return 'Usted colgó.';
  return expediente.resultado?.tipo === 'derivacion'
    ? 'El agente colgó tras derivar la llamada.'
    : 'El agente colgó tras despedirse.';
}

interface ConstanciaProps {
  llamada: LlamadaTerminada;
  onLlamarDeNuevo: () => void;
  onElegirOtro: () => void;
}

/** Al terminar: el resultado queda como una constancia sellada. */
export function Constancia({ llamada, onLlamarDeNuevo, onElegirOtro }: ConstanciaProps) {
  const [verActa, setVerActa] = useState(false);
  const tituloRef = useFocusOnMount<HTMLHeadingElement>();
  const { titulo, datos, texto, sello } = contenido(llamada);

  return (
    <main className="mx-auto flex w-full max-w-[1180px] flex-col gap-6 px-4 py-6 md:flex-row md:items-start md:px-6 md:py-8">
      <div className="flex min-w-0 flex-col gap-6 md:flex-[999_1_560px]">
        <article
          aria-label="Constancia"
          className="border-regla bg-hoja relative flex flex-col gap-7 overflow-hidden rounded-md border px-6 pt-8 pb-10 md:px-12 md:pt-10 md:pb-11"
        >
          <div className="flex flex-col gap-1">
            <span className="text-lapiz text-sm">
              Constancia de llamada, {fechaYHora(new Date(llamada.fin))}
            </span>
            <h1
              ref={tituloRef}
              tabIndex={-1}
              className="font-serif text-[32px] leading-10 font-semibold text-balance focus:outline-none"
            >
              {titulo}
            </h1>
          </div>

          <dl className="grid max-w-[560px] grid-cols-1 gap-x-8 gap-y-6 sm:grid-cols-2">{datos}</dl>

          <p className="text-lapiz max-w-[56ch] text-[15px] leading-6">{texto}</p>

          {sello && (
            <div
              role="img"
              aria-label={`Sello: ${sello.titulo.toLowerCase()}, ${sello.detalle}`}
              style={{ color: sello.color, borderColor: sello.color }}
              className="animate-sello pointer-events-none flex min-w-[196px] rotate-[-8deg] flex-col gap-0.5 self-end rounded-[10px] border-[3px] border-double px-4 py-3.5 text-center whitespace-nowrap mix-blend-multiply sm:absolute sm:right-10 sm:bottom-9"
            >
              <span className="text-[13px] font-medium">AnonyBank, cobranzas</span>
              <span className="font-serif text-2xl leading-[30px] font-semibold">
                {sello.titulo}
              </span>
              <span className="cifras text-sm">{sello.detalle}</span>
            </div>
          )}

          {/* A la derecha queda el sello. */}
          <div className={`flex flex-wrap gap-3 pt-1 ${sello ? 'sm:pr-60' : ''}`}>
            <button
              type="button"
              onClick={onLlamarDeNuevo}
              className="bg-sello hover:bg-sello-oscuro min-h-12 rounded-md px-6.5 font-semibold text-white"
            >
              Llamar de nuevo
            </button>
            <button
              type="button"
              onClick={() => setVerActa(!verActa)}
              aria-expanded={verActa}
              aria-controls="acta"
              className="border-regla hover:bg-papel min-h-12 rounded-md border bg-white px-5.5 font-medium"
            >
              {verActa ? 'Ocultar la transcripción' : 'Ver la transcripción'}
            </button>
            <button
              type="button"
              onClick={onElegirOtro}
              className="enlace min-h-12 px-2 font-medium"
            >
              Elegir otro deudor
            </button>
          </div>
        </article>

        {verActa && (
          <section
            id="acta"
            aria-label="Transcripción de la llamada"
            className="border-regla bg-hoja rounded-md border px-6 py-5"
          >
            <h2 className="mb-4 text-[17px] leading-6 font-semibold">Transcripción</h2>
            <Acta turnos={llamada.turnos} vacio="La llamada terminó antes de que nadie hablara." />
          </section>
        )}
      </div>

      <ExpedientePanel
        expediente={llamada.expediente}
        resumen
        className="min-w-0 md:flex-[1_1_320px]"
        pie={
          <p className="border-linea cifras text-lapiz mt-4 border-t pt-3 text-sm">
            Duración {duracion(llamada.fin - llamada.inicio)}.{' '}
            {cierre(llamada.expediente, llamada.colgo)}
          </p>
        }
      />
    </main>
  );
}
