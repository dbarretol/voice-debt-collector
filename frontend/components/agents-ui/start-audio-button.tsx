import { type ComponentProps } from 'react';
import { useEnsureRoom, useStartAudio } from '@livekit/components-react';

/**
 * Aparece solo si el navegador bloqueó el audio del agente (autoplay): al pulsarlo, suena.
 * Basado en el StartAudioButton de la plantilla.
 */
export function StartAudioButton({
  label,
  className,
  ...props
}: ComponentProps<'button'> & { label: string }) {
  const room = useEnsureRoom();
  const { mergedProps } = useStartAudio({ room, props });

  return (
    <button type="button" {...props} {...mergedProps} className={className}>
      {label}
    </button>
  );
}
