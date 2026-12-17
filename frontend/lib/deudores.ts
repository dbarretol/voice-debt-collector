import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import type { Deudor } from '@/lib/expediente';

// La misma base que usa el agente. Solo se lee: el agente es quien escribe.
const DB_PATH = path.resolve(process.cwd(), '..', 'data', 'deudores.db');

/** Los deudores de prueba, sin el DNI: ese dato nunca sale del servidor. */
export function listDeudores(): Deudor[] {
  const db = new DatabaseSync(DB_PATH, { readOnly: true });
  try {
    const rows = db
      .prepare('SELECT id, nombre, monto_total, dias_mora FROM deudores ORDER BY id')
      .all() as Array<{ id: string; nombre: string; monto_total: number; dias_mora: number }>;
    return rows.map((row) => ({
      id: row.id,
      nombre: row.nombre,
      montoTotal: row.monto_total,
      diasMora: row.dias_mora,
    }));
  } finally {
    db.close();
  }
}
