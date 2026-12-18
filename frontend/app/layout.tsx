import { IBM_Plex_Sans, IBM_Plex_Serif } from 'next/font/google';
import '@/styles/globals.css';

const plexSans = IBM_Plex_Sans({
  variable: '--font-plex-sans',
  subsets: ['latin'],
  weight: ['400', '500', '600'],
});

// Solo para montos y la constancia, como en un documento bancario.
const plexSerif = IBM_Plex_Serif({
  variable: '--font-plex-serif',
  subsets: ['latin'],
  weight: ['500', '600'],
});

export const metadata = {
  title: 'AnonyBank: cobranzas por voz (demo)',
  description: 'Demo de un agente de voz que cobra deudas, hecho con LiveKit Agents y Gemini.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es" className={`${plexSans.variable} ${plexSerif.variable} antialiased`}>
      <body className="bg-papel text-tinta flex min-h-svh flex-col font-sans">
        <header className="border-regla flex flex-wrap items-baseline justify-between gap-2 border-b px-6 py-5 md:px-12">
          <div className="flex items-baseline gap-3">
            <span translate="no" className="text-xl font-semibold">
              AnonyBank
            </span>
            <span className="text-lapiz text-sm">Cobranzas, demostración</span>
          </div>
          <span className="text-lapiz text-sm">Todos los datos son ficticios</span>
        </header>
        {children}
        <footer className="border-regla text-lapiz mt-auto border-t px-6 py-5 text-sm md:px-12">
          Agente de voz hecho con{' '}
          <a href="https://docs.livekit.io/agents/" className="enlace">
            LiveKit Agents
          </a>{' '}
          y Gemini.{' '}
          <a href="https://github.com/dbarretol/voice-debt-collector" className="enlace">
            Código en GitHub
          </a>
        </footer>
      </body>
    </html>
  );
}
