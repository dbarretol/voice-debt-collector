/** Un deudor de la lista, tal como lo recibe el navegador: sin el DNI. */
export type Deudor = {
  id: string;
  nombre: string;
  montoTotal: number;
  diasMora: number;
};

export type TipoPlan = 'pago_total' | '3_cuotas' | '6_cuotas' | 'promesa_pago';

export type Plan = {
  tipo_plan: TipoPlan;
  monto_cuota: number;
  num_cuotas: number;
  fecha_primer_pago: string;
};

export type Resultado =
  | { tipo: 'acuerdo'; acuerdo_id: number }
  | { tipo: 'llamada_programada'; fecha: string; motivo: string }
  | { tipo: 'derivacion'; motivo: string };

/** El expediente que publica el agente (src/expediente.py) como atributo suyo. */
export type Expediente = {
  identidad: { estado: 'pendiente' | 'verificada' | 'bloqueada'; intentos_fallidos: number };
  deuda: {
    monto_total: number;
    dias_mora: number;
    descuento_maximo_porcentaje: number;
    pago_total_con_descuento_maximo: number;
  } | null;
  propuesta: (Plan & { estado: 'pendiente' | 'registrada' }) | null;
  resultado: Resultado | null;
  terminada: boolean;
};

export const EXPEDIENTE_VACIO: Expediente = {
  identidad: { estado: 'pendiente', intentos_fallidos: 0 },
  deuda: null,
  propuesta: null,
  resultado: null,
  terminada: false,
};

/** Lee el atributo del agente. Si no llegó o no se puede leer, devuelve null. */
export function parseExpediente(raw: string | undefined): Expediente | null {
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Expediente;
  } catch {
    return null;
  }
}

const SOLES = new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN' });

/** «S/ 1,250.00» */
export function soles(monto: number): string {
  return SOLES.format(monto);
}

const DIAS = ['domingo', 'lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado'];
const MESES = [
  'enero',
  'febrero',
  'marzo',
  'abril',
  'mayo',
  'junio',
  'julio',
  'agosto',
  'septiembre',
  'octubre',
  'noviembre',
  'diciembre',
];

/** «viernes 18 de diciembre», a partir de «2026-12-18». */
export function fecha(iso: string): string {
  const [year, month, day] = iso.slice(0, 10).split('-').map(Number);
  const date = new Date(year, month - 1, day);
  return `${DIAS[date.getDay()]} ${day} de ${MESES[month - 1]}`;
}

/** «jueves 17 de diciembre de 2026, 17:33» */
export function fechaYHora(date: Date): string {
  const hora = date.toLocaleTimeString('es-PE', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  return `${DIAS[date.getDay()]} ${date.getDate()} de ${MESES[date.getMonth()]} de ${date.getFullYear()}, ${hora}`;
}

/** «03:10» */
export function duracion(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutos = String(Math.floor(total / 60)).padStart(2, '0');
  const segundos = String(total % 60).padStart(2, '0');
  return `${minutos}:${segundos}`;
}

export function mayuscula(texto: string): string {
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

const NOMBRES_PLAN: Record<TipoPlan, string> = {
  pago_total: 'Pago total',
  '3_cuotas': '3 cuotas mensuales',
  '6_cuotas': '6 cuotas mensuales',
  promesa_pago: 'Promesa de pago',
};

export function nombrePlan(tipo: TipoPlan): string {
  return NOMBRES_PLAN[tipo] ?? tipo;
}

/** «3 cuotas de S/ 1,066.83, la primera el lunes 21 de diciembre» */
export function describirPlan(plan: Plan): string {
  if (plan.num_cuotas > 1) {
    return `${plan.num_cuotas} cuotas de ${soles(plan.monto_cuota)}, la primera el ${fecha(plan.fecha_primer_pago)}`;
  }
  return `${nombrePlan(plan.tipo_plan)} de ${soles(plan.monto_cuota)}, el ${fecha(plan.fecha_primer_pago)}`;
}

const ORDINALES = ['primer', 'segundo', 'tercer'];

/** «Verificada en el segundo intento» */
export function describirIdentidad(identidad: Expediente['identidad']): string {
  if (identidad.estado === 'verificada') {
    const intento =
      ORDINALES[identidad.intentos_fallidos] ?? `${identidad.intentos_fallidos + 1}.º`;
    return `Verificada en el ${intento} intento`;
  }
  if (identidad.estado === 'bloqueada') return 'No se pudo verificar tras 3 intentos';
  if (identidad.intentos_fallidos > 0) {
    const restantes = 3 - identidad.intentos_fallidos;
    return `DNI incorrecto. ${restantes === 1 ? 'Queda 1 intento' : `Quedan ${restantes} intentos`}`;
  }
  return 'El agente pide los últimos 4 dígitos del DNI';
}
