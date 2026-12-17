import React from 'react';
import { type MotionProps, motion } from 'motion/react';
import { cn } from '@/lib/shadcn/utils';
import { type AudioVisualizerConfig } from './agent-session-block';
import { AudioVisualizer } from './audio-visualizer';

const ANIMATION_TRANSITION: MotionProps['transition'] = {
  type: 'spring',
  stiffness: 675,
  damping: 75,
  mass: 1,
};

interface TileLayoutProps {
  isChatOpen: boolean;
  audioVisualizer?: AudioVisualizerConfig;
}

/**
 * Shows the agent's audio visualizer. The template also handled an avatar, the camera and
 * screen sharing; this agent is voice only, so that part was removed.
 */
export function TileLayout({ isChatOpen, audioVisualizer }: TileLayoutProps) {
  const animationDelay = isChatOpen ? 0 : 0.15;

  return (
    <div className="pointer-events-none absolute inset-x-0 top-8 bottom-24 z-50 @md/agent-session-block:top-12 @md/agent-session-block:bottom-40">
      <div className="relative mx-auto h-full max-w-2xl px-4 @md/agent-session-block:px-0">
        <div className="grid h-full w-full grid-cols-1 grid-rows-[90px_1fr_90px] place-content-center">
          <div
            className={cn(
              'col-start-1 row-start-1 grid place-content-center',
              !isChatOpen && 'row-span-3'
            )}
          >
            <motion.div
              key="agent"
              layoutId="agent"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ ...ANIMATION_TRANSITION, delay: animationDelay }}
              className="relative aspect-square h-[90px]"
            >
              <AudioVisualizer
                key="audio-visualizer"
                initial={{ scale: 1 }}
                animate={{ scale: isChatOpen ? 0.2 : 1 }}
                transition={{ ...ANIMATION_TRANSITION, delay: animationDelay }}
                config={audioVisualizer}
                isChatOpen={isChatOpen}
                className={cn(
                  'absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2',
                  'bg-background rounded-[50px] border border-transparent transition-[border,drop-shadow]',
                  isChatOpen && 'border-input shadow-2xl/10 delay-200'
                )}
                style={{ color: audioVisualizer?.color }}
              />
            </motion.div>
          </div>
        </div>
      </div>
    </div>
  );
}
