import { App } from '@/components/app/app';

// The token comes from the included endpoint (app/api/token/route.ts), which reads
// LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET on the server. The keys never reach
// the browser.
export default function Page() {
  return <App tokenEndpoint="/api/token" agentName={process.env.AGENT_NAME} />;
}
