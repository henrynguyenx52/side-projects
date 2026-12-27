import React from 'react';
import {Img, spring, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import type {Emotion, MouthShape, SpeakerSide} from '../types';
import {AnimeMouth} from './AnimeMouth';

interface SpriteSpec {
  file: string;
  mouthX: number;
  mouthY: number;
}

const SPRITE_SIZE = 460;

const SAM_SPRITES: Record<'neutral' | 'squint' | 'shocked' | 'annoyed', SpriteSpec> = {
  neutral: {file: 'assets/anime/pngtuber/sam_neutral.png', mouthX: 230, mouthY: 270},
  squint: {file: 'assets/anime/pngtuber/sam_squint.png', mouthX: 220, mouthY: 271},
  shocked: {file: 'assets/anime/pngtuber/sam_shocked.png', mouthX: 230, mouthY: 275},
  annoyed: {file: 'assets/anime/pngtuber/sam_annoyed.png', mouthX: 230, mouthY: 274},
};

const LEO_SPRITES: Record<'smug' | 'neutral' | 'angry' | 'wink', SpriteSpec> = {
  smug: {file: 'assets/anime/pngtuber/leo_smug.png', mouthX: 230, mouthY: 270},
  neutral: {file: 'assets/anime/pngtuber/leo_neutral.png', mouthX: 205, mouthY: 274},
  angry: {file: 'assets/anime/pngtuber/leo_angry.png', mouthX: 230, mouthY: 276},
  wink: {file: 'assets/anime/pngtuber/leo_wink.png', mouthX: 230, mouthY: 272},
};

function resolveSprite(
  side: SpeakerSide,
  emotion: Emotion,
  isSpeaking: boolean
): SpriteSpec {
  if (side === 'left') {
    switch (emotion) {
      case 'squint':
      case 'smug':
        return SAM_SPRITES.squint;
      case 'shocked':
        return SAM_SPRITES.shocked;
      case 'annoyed':
      case 'angry':
        return SAM_SPRITES.annoyed;
      case 'neutral':
      default:
        return SAM_SPRITES.neutral;
    }
  }

  // Right (Leo)
  switch (emotion) {
    case 'smug':
      return isSpeaking ? LEO_SPRITES.smug : LEO_SPRITES.wink;
    case 'angry':
    case 'shocked':
      return LEO_SPRITES.angry;
    case 'neutral':
    case 'squint':
    case 'annoyed':
    default:
      return LEO_SPRITES.neutral;
  }
}

export interface AnimePngTuberCharProps {
  /** Center X in 1080x1920 stage coordinates */
  x: number;
  /** Bottom Y baseline (tucked cleanly behind foreground bar counter) */
  bottomY: number;
  side: SpeakerSide;
  /** Render width/height in stage pixels */
  size?: number;
  emotion: Emotion;
  mouthShape: MouthShape;
  isSpeaking: boolean;
  turnStartFrame?: number;
  seed?: number;
}

/**
 * Detailed 2D Anime PNG-tuber sprite character with expression swapping,
 * Rhubarb 9-viseme AnimeMouth SVG overlay, and lively PNG-tuber bounce motion.
 */
export const AnimePngTuberChar: React.FC<AnimePngTuberCharProps> = ({
  x,
  bottomY,
  side,
  size = 540,
  emotion,
  mouthShape,
  isSpeaking,
  turnStartFrame = 0,
  seed = 1,
}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();

  const sprite = resolveSprite(side, emotion, isSpeaking);
  const dir = side === 'left' ? 1 : -1;

  // Classic PNG-tuber lively speaking bounce & gentle breathing
  const breathY = Math.sin((frame / fps) * 2.0 + seed) * 3.5;
  const openBoost =
    mouthShape === 'D' || mouthShape === 'C' || mouthShape === 'E' ? 1 : 0.35;
  const speakBounce = isSpeaking
    ? Math.abs(Math.sin((frame / fps) * 9.5 + seed)) * -9.5 * openBoost
    : 0;
  const speakTilt = isSpeaking
    ? Math.sin((frame / fps) * 5.2 + seed) * 1.4 * dir
    : Math.sin((frame / fps) * 1.2 + seed) * 0.45;

  // Pop spring when switching turns / expressions
  const pop = spring({
    frame: Math.max(0, frame - turnStartFrame),
    fps,
    config: {damping: 14, stiffness: 170, mass: 0.75},
  });
  const speakScale = isSpeaking ? 1.03 : 0.97;
  const scaleX = speakScale * (1 - (1 - pop) * 0.025);
  const scaleY = speakScale * (1 + (1 - pop) * 0.035);

  // Subtle listener dim so active speaker pops cleanly in Visual Novel style
  const brightness = isSpeaking ? 1.03 : 0.88;

  return (
    <div
      style={{
        position: 'absolute',
        left: x - size / 2,
        top: bottomY - size,
        width: size,
        height: size,
        transformOrigin: '50% 95%',
        transform: `translateY(${breathY + speakBounce}px) rotate(${speakTilt}deg) scale(${scaleX}, ${scaleY})`,
        filter: `brightness(${brightness}) drop-shadow(0px 14px 20px rgba(10, 6, 4, 0.42))`,
      }}
    >
      {/* Studio-grade anime expression portrait (mouth cleanly erased) */}
      <Img
        src={staticFile(sprite.file)}
        style={{
          width: '100%',
          height: '100%',
          display: 'block',
          objectFit: 'contain',
        }}
      />

      {/* Exact Rhubarb 9-viseme AnimeMouth SVG mapped into sprite's 460x460 space */}
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${SPRITE_SIZE} ${SPRITE_SIZE}`}
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          pointerEvents: 'none',
          overflow: 'visible',
        }}
      >
        <g transform={`translate(${sprite.mouthX}, ${sprite.mouthY})`}>
          <AnimeMouth
            shape={mouthShape}
            emotion={emotion}
            dir={dir}
            uid={`png-${side}`}
            scale={0.78}
          />
        </g>
      </svg>
    </div>
  );
};
