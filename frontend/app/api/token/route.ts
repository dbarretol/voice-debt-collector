import { NextResponse } from 'next/server';
import { AccessToken, TrackSource, type VideoGrant } from 'livekit-server-sdk';
import { listDeudores } from '@/lib/deudores';

// Las claves se leen del .env de la raíz (ver package.json) y nunca llegan al navegador.
const API_KEY = process.env.LIVEKIT_API_KEY;
const API_SECRET = process.env.LIVEKIT_API_SECRET;
const LIVEKIT_URL = process.env.LIVEKIT_URL;

// Cada llamada pide un token nuevo.
export const revalidate = 0;

/**
 * Da el token para entrar a una sala nueva, con el deudor elegido como atributo.
 * El agente lo lee al empezar (main.py) para saber a quién llama.
 *
 * Es solo para la demo en local: no pide autenticación.
 */
export async function POST(req: Request) {
  if (process.env.NODE_ENV !== 'development') {
    return new NextResponse('Esta ruta solo funciona en modo desarrollo (pnpm dev).', {
      status: 403,
    });
  }
  if (!LIVEKIT_URL || !API_KEY || !API_SECRET) {
    return new NextResponse(
      'Faltan LIVEKIT_URL, LIVEKIT_API_KEY o LIVEKIT_API_SECRET en el .env de la raíz.',
      { status: 500 }
    );
  }

  const body = await req.json().catch(() => ({}));
  const deudorId = typeof body?.deudor_id === 'string' ? body.deudor_id : '';
  if (!listDeudores().some((deudor) => deudor.id === deudorId)) {
    return new NextResponse('Ese deudor no está en la base de datos.', { status: 400 });
  }

  const suffix = Math.floor(Math.random() * 100_000);
  const roomName = `cobranza_${suffix}`;
  const token = new AccessToken(API_KEY, API_SECRET, {
    identity: `deudor_${suffix}`,
    name: 'Deudor',
    ttl: '15m',
    attributes: { deudor_id: deudorId },
  });
  const grant: VideoGrant = {
    room: roomName,
    roomJoin: true,
    canPublish: true,
    // Solo voz: el navegador publica el micrófono, ni cámara ni pantalla.
    canPublishSources: [TrackSource.MICROPHONE],
    canPublishData: true,
    canSubscribe: true,
  };
  token.addGrant(grant);
  // Sale en la terminal con el prefijo [web]; el log del agente registra la misma sala.
  console.info(`Token para ${deudorId} en la sala ${roomName}`);

  return NextResponse.json(
    { serverUrl: LIVEKIT_URL, participantToken: await token.toJwt() },
    { headers: { 'Cache-Control': 'no-store' } }
  );
}
