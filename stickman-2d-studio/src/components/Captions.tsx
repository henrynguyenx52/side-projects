import React from 'react';
import {loadFont} from '@remotion/google-fonts/Nunito';
import {interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';
import type {TimelineTurn} from '../types';

const {fontFamily} = loadFont('normal', {
  weights: ['700', '800', '900'],
  subsets: ['latin'],
});

export const TitlePill: React.FC<{text: string}> = ({text}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const enter = spring({
    frame,
    fps,
    config: {damping: 14, stiffness: 180},
  });
  const scale = interpolate(enter, [0, 1], [0.95, 1]);

  return (
    <div
      style={{
        position: 'absolute',
        top: 230,
        left: 0,
        right: 0,
        display: 'flex',
        justifyContent: 'center',
        pointerEvents: 'none',
        zIndex: 30,
        transform: `scale(${scale})`,
      }}
    >
      <div
        style={{
          backgroundColor: '#FFFFFF',
          borderRadius: 24,
          padding: '22px 46px',
          boxShadow: '0 8px 24px rgba(0, 0, 0, 0.16)',
          border: '3px solid rgba(17, 17, 17, 0.08)',
        }}
      >
        <span
          style={{
            fontFamily,
            fontSize: 54,
            fontWeight: 900,
            color: '#111111',
            letterSpacing: '-0.02em',
            lineHeight: 1.05,
            whiteSpace: 'nowrap',
          }}
        >
          {text}
        </span>
      </div>
    </div>
  );
};

export const TurnCaption: React.FC<{turn: TimelineTurn | null}> = ({turn}) => {
  const frame = useCurrentFrame();
  if (!turn || turn.words.length === 0) return null;

  // Group long lines into tidy chunks of max 5 words so captions never crowd the frame
  const words = turn.words;
  let activeIndex = words.findIndex(
    (w) => frame >= w.startFrame && frame < w.endFrame
  );
  if (activeIndex === -1) {
    if (frame >= words[words.length - 1].endFrame) {
      activeIndex = words.length - 1;
    } else {
      activeIndex = 0;
    }
  }

  const chunkSize = 5;
  const chunkIndex = Math.floor(activeIndex / chunkSize);
  const chunkStart = chunkIndex * chunkSize;
  const visibleWords = words.slice(chunkStart, chunkStart + chunkSize);

  return (
    <div
      style={{
        position: 'absolute',
        bottom: 92,
        left: 60,
        right: 60,
        display: 'flex',
        justifyContent: 'center',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: '10px 26px',
        pointerEvents: 'none',
        zIndex: 30,
      }}
    >
      {visibleWords.map((w, i) => {
        const globalIdx = chunkStart + i;
        const isActive = globalIdx === activeIndex;
        const isPast = globalIdx < activeIndex;

        const wordScale = isActive
          ? interpolate(
              frame - w.startFrame,
              [0, 3, 7],
              [1.0, 1.09, 1.04],
              {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}
            )
          : 1;

        return (
          <span
            key={`${turn.id}-${globalIdx}`}
            style={{
              fontFamily,
              fontSize: 62,
              fontWeight: 900,
              lineHeight: 1.1,
              color: isActive ? '#FFE14D' : isPast ? '#FFFFFF' : 'rgba(255,255,255,0.92)',
              WebkitTextStroke: '11px #111111',
              paintOrder: 'stroke fill',
              textShadow: '0 6px 14px rgba(0, 0, 0, 0.45)',
              transform: `scale(${wordScale})`,
              margin: isActive ? '0 8px' : '0 2px',
              display: 'inline-block',
              letterSpacing: '0em',
            }}
          >
            {w.word}
          </span>
        );
      })}
    </div>
  );
};
