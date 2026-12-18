import { App } from '@/components/app/app';
import { listDeudores } from '@/lib/deudores';
import type { Deudor } from '@/lib/expediente';

// La lista se lee de la base en cada visita, no al compilar.
export const dynamic = 'force-dynamic';

export default function Page() {
  let deudores: Deudor[] = [];
  try {
    deudores = listDeudores();
  } catch (error) {
    console.error(error);
  }

  if (deudores.length === 0) {
    return (
      <main className="mx-auto w-full max-w-[760px] px-6 py-16">
        <h1 className="text-[32px] leading-10 font-semibold">No hay deudores de prueba</h1>
        <p role="alert" className="text-lapiz mt-2 max-w-[60ch]">
          No se pudo leer <code>data/deudores.db</code>. Créela desde la raíz del proyecto con{' '}
          <code>uv run python scripts/reset_db.py</code> y recargue la página.
        </p>
      </main>
    );
  }

  return <App deudores={deudores} />;
}
