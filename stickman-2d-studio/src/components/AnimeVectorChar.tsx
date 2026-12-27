import React from 'react';
import {spring, useCurrentFrame, useVideoConfig} from 'remotion';
import type {ArmPose, Emotion, MouthShape, SpeakerSide} from '../types';
import {AnimeMouth} from './AnimeMouth';

export interface AnimeVectorCharProps {
  /** World X coordinate of seated hip / stool cushion center */
  x: number;
  /** World Y coordinate of stool cushion top surface */
  seatY: number;
  side: SpeakerSide;
  scale?: number;
  pose: ArmPose;
  poseStartFrame?: number;
  emotion: Emotion;
  mouthShape: MouthShape;
  isSpeaking: boolean;
  glasses?: boolean;
  seed?: number;
}

const INK = '#2A1D1B';
const SKIN = '#FFE3CE';
const SKIN_SHADE = '#EFC2A4';
const SKIN_BLUSH = '#F29A9A';

interface CharacterPalette {
  hairBase: string;
  hairShade: string;
  hairHi: string;
  irisTop: string;
  irisBot: string;
  topMain: string;
  topShade: string;
  topAccent: string;
  pantsMain: string;
  pantsShade: string;
  shoeMain: string;
  shoeSole: string;
  style: 'hoodie' | 'shirt_tie';
}

const SAM_PALETTE: CharacterPalette = {
  hairBase: '#6E452C',
  hairShade: '#4B2D1B',
  hairHi: '#A87452',
  irisTop: '#5E391D',
  irisBot: '#B87C44',
  topMain: '#2E4460',
  topShade: '#1E2E42',
  topAccent: '#F4F7FA',
  pantsMain: '#2C3340',
  pantsShade: '#1D222C',
  shoeMain: '#D8DEE6',
  shoeSole: '#242A33',
  style: 'hoodie',
};

const LEO_PALETTE: CharacterPalette = {
  hairBase: '#1F2638',
  hairShade: '#121622',
  hairHi: '#52658C',
  irisTop: '#1D3C63',
  irisBot: '#5697CF',
  topMain: '#D8ECFC',
  topShade: '#A9CBE8',
  topAccent: '#9A253B',
  pantsMain: '#2E313B',
  pantsShade: '#1E2028',
  shoeMain: '#4A3428',
  shoeSole: '#1E1612',
  style: 'shirt_tie',
};

function getBlinkAmount(frame: number, fps: number, seed: number): number {
  const period = Math.round(fps * (3.5 + (seed % 3) * 0.45));
  const phase = (frame + Math.round(seed * 41)) % period;
  if (phase === 0 || phase === 4) return 0.55;
  if (phase === 1 || phase === 2 || phase === 3) return 1.0;
  return 0;
}

const AnimeEyes: React.FC<{
  emotion: Emotion;
  blink: number;
  dir: number;
  pal: CharacterPalette;
  uid: string;
  glasses: boolean;
}> = ({emotion, blink, dir, pal, uid, glasses}) => {
  const lx = -38 + dir * 7;
  const rx = 38 + dir * 7;
  const eyeY = -6;
  const gx = dir * 3;
  const gradId = `iris-${uid}`;

  const renderSingleEye = (cx: number, isBack: boolean) => {
    const scaleX = isBack ? 0.92 : 1.0;
    const isClosed = blink >= 0.95;

    if (isClosed) {
      return (
        <g key={cx} transform={`translate(${cx}, ${eyeY}) scale(${scaleX}, 1)`}>
          <path
            d="M -18 2 Q 0 9 18 2"
            fill="none"
            stroke={INK}
            strokeWidth={4.5}
            strokeLinecap="round"
          />
          <path
            d="M -18 2 L -22 -1 M 18 2 L 22 -1"
            stroke={INK}
            strokeWidth={3}
            strokeLinecap="round"
          />
        </g>
      );
    }

    const eyeH =
      emotion === 'shocked'
        ? 24
        : emotion === 'squint'
          ? 12
          : emotion === 'annoyed'
            ? 16
            : emotion === 'smug'
              ? 15
              : 20;
    const clampedH = Math.max(4, eyeH * (1 - blink * 0.72));
    const irisR = emotion === 'shocked' ? 6.5 : 12;
    const pupilR = emotion === 'shocked' ? 3.2 : 5.8;

    const clipId = `eye-clip-${uid}-${isBack ? 'b' : 'f'}`;

    return (
      <g key={cx} transform={`translate(${cx}, ${eyeY}) scale(${scaleX}, 1)`}>
        <defs>
          <clipPath id={clipId}>
            <ellipse cx={0} cy={0} rx={19} ry={clampedH} />
          </clipPath>
        </defs>

        {/* Sclera */}
        <ellipse cx={0} cy={0} rx={19} ry={clampedH} fill="#FFFFFF" />

        {/* Soft upper sclera shadow */}
        <g clipPath={`url(#${clipId})`}>
          <rect
            x={-22}
            y={-clampedH - 2}
            width={44}
            height={clampedH * 0.45}
            fill="#DCE4F0"
            opacity={0.75}
          />

          {/* Anime Iris + Pupil + Specular Catchlights */}
          <ellipse
            cx={gx}
            cy={emotion === 'shocked' ? 0 : 1}
            rx={irisR}
            ry={Math.min(irisR * 1.15, clampedH * 0.92)}
            fill={`url(#${gradId})`}
          />
          <circle
            cx={gx}
            cy={emotion === 'shocked' ? 0 : 1.5}
            r={pupilR}
            fill="#14131A"
          />
          {/* Main bright anime catchlight */}
          <circle cx={gx - 5} cy={-5} r={emotion === 'shocked' ? 2.5 : 4.6} fill="#FFFFFF" />
          {/* Secondary lower catchlight */}
          {emotion !== 'shocked' && (
            <circle cx={gx + 5} cy={6} r={2.2} fill="#FFFFFF" opacity={0.9} />
          )}

          {/* Annoyed / smug half-lid */}
          {(emotion === 'annoyed' || emotion === 'smug') && (
            <rect
              x={-24}
              y={-clampedH - 4}
              width={48}
              height={clampedH * 0.65}
              fill={SKIN}
            />
          )}
        </g>

        {/* Thick expressive upper anime eyelash */}
        <path
          d={
            emotion === 'annoyed' || emotion === 'smug'
              ? `M -20 ${-clampedH * 0.35} Q 0 ${-clampedH * 0.42} 20 ${-clampedH * 0.35}`
              : `M -21 ${-clampedH * 0.25} Q 0 ${-clampedH * 1.3} 21 ${-clampedH * 0.25}`
          }
          fill="none"
          stroke={INK}
          strokeWidth={5.2}
          strokeLinecap="round"
        />

        {/* Delicate lower lash line */}
        <path
          d={`M -13 ${clampedH * 0.92} Q 0 ${clampedH * 1.08} 13 ${clampedH * 0.92}`}
          fill="none"
          stroke={INK}
          strokeWidth={2.2}
          strokeLinecap="round"
          opacity={0.75}
        />

        {/* Subtle eyelid crease */}
        {emotion !== 'squint' && (
          <path
            d={`M -12 ${-clampedH - 6} Q 0 ${-clampedH - 11} 12 ${-clampedH - 6}`}
            fill="none"
            stroke="#8B624E"
            strokeWidth={1.8}
            strokeLinecap="round"
            opacity={0.65}
          />
        )}
      </g>
    );
  };

  const renderBrows = () => {
    const browColor = pal.hairShade;
    switch (emotion) {
      case 'angry':
        return (
          <g stroke={browColor} strokeWidth={5.2} strokeLinecap="round" fill="none">
            <path d={`M ${lx - 18} -42 L ${lx + 16} -28`} />
            <path d={`M ${rx + 18} -42 L ${rx - 16} -28`} />
          </g>
        );
      case 'shocked':
        return (
          <g stroke={browColor} strokeWidth={4.2} strokeLinecap="round" fill="none">
            <path d={`M ${lx - 17} -46 Q ${lx} -56 ${lx + 15} -46`} />
            <path d={`M ${rx - 15} -46 Q ${rx} -56 ${rx + 17} -46`} />
          </g>
        );
      case 'squint':
        return (
          <g stroke={browColor} strokeWidth={4.6} strokeLinecap="round" fill="none">
            <path d={`M ${lx - 18} -27 L ${lx + 16} -24`} />
            <path d={`M ${rx - 16} -24 L ${rx + 18} -31`} />
          </g>
        );
      case 'smug':
        return (
          <g stroke={browColor} strokeWidth={4.5} strokeLinecap="round" fill="none">
            <path d={`M ${lx - 17} -32 Q ${lx} -39 ${lx + 15} -31`} />
            <path d={`M ${rx - 15} -37 Q ${rx} -45 ${rx + 17} -36`} />
          </g>
        );
      case 'annoyed':
        return (
          <g stroke={browColor} strokeWidth={4.6} strokeLinecap="round" fill="none">
            <path d={`M ${lx - 17} -30 L ${lx + 16} -27`} />
            <path d={`M ${rx - 16} -27 L ${rx + 17} -30`} />
          </g>
        );
      default:
        return (
          <g stroke={browColor} strokeWidth={4.2} strokeLinecap="round" fill="none">
            <path d={`M ${lx - 16} -37 Q ${lx} -43 ${lx + 14} -37`} />
            <path d={`M ${rx - 14} -37 Q ${rx} -43 ${rx + 16} -37`} />
          </g>
        );
    }
  };

  return (
    <g>
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={pal.irisTop} />
          <stop offset="100%" stopColor={pal.irisBot} />
        </linearGradient>
      </defs>

      {renderSingleEye(lx, dir > 0)}
      {renderSingleEye(rx, dir < 0)}
      {renderBrows()}

      {/* Anime Glasses (sleek rectangular half-rim frames with diagonal shine) */}
      {glasses && (
        <g>
          <rect
            x={lx - 26}
            y={eyeY - 21}
            width={52}
            height={38}
            rx={8}
            fill="#E8F6FF"
            fillOpacity={0.28}
            stroke="#1B1E28"
            strokeWidth={4.5}
          />
          <rect
            x={rx - 26}
            y={eyeY - 21}
            width={52}
            height={38}
            rx={8}
            fill="#E8F6FF"
            fillOpacity={0.28}
            stroke="#1B1E28"
            strokeWidth={4.5}
          />
          {/* Bridge */}
          <path
            d={`M ${lx + 26} ${eyeY - 4} Q ${(lx + rx) / 2} ${eyeY - 9} ${rx - 26} ${eyeY - 4}`}
            fill="none"
            stroke="#1B1E28"
            strokeWidth={4}
          />
          {/* Lens glints */}
          <path
            d={`M ${lx - 17} ${eyeY - 14} L ${lx - 7} ${eyeY + 10}`}
            stroke="#FFFFFF"
            strokeWidth={3.5}
            strokeLinecap="round"
            opacity={0.65}
          />
          <path
            d={`M ${rx - 17} ${eyeY - 14} L ${rx - 7} ${eyeY + 10}`}
            stroke="#FFFFFF"
            strokeWidth={3.5}
            strokeLinecap="round"
            opacity={0.65}
          />
        </g>
      )}

      {/* Anime anger vein mark when angry */}
      {emotion === 'angry' && (
        <g
          transform={`translate(${dir > 0 ? -74 : 74}, -52) scale(0.85)`}
          stroke="#D9363E"
          strokeWidth={4}
          fill="none"
          strokeLinecap="round"
        >
          <path d="M -12 -4 Q -4 -4 -4 -12" />
          <path d="M 12 -4 Q 4 -4 4 -12" />
          <path d="M -12 4 Q -4 4 -4 12" />
          <path d="M 12 4 Q 4 4 4 12" />
        </g>
      )}

      {/* Anime sweatdrop when annoyed/shocked */}
      {emotion === 'shocked' && (
        <path
          d={`M ${dir > 0 ? -78 : 78} -42 C ${dir > 0 ? -88 : 88} -22, ${dir > 0 ? -68 : 68} -22, ${dir > 0 ? -78 : 78} -42 Z`}
          fill="#8CD4FF"
          stroke="#2C6B9E"
          strokeWidth={2.5}
        />
      )}
    </g>
  );
};

const AnimeHairBack: React.FC<{pal: CharacterPalette; dir: number}> = ({
  pal,
  dir,
}) => {
  if (pal.style === 'hoodie') {
    // Sam: fuller messy chestnut back hair
    return (
      <g transform={`scale(${dir}, 1)`}>
        <path
          d="M -112 -20 C -124 -90, -76 -144, 6 -144 C 86 -144, 126 -86, 114 -14 C 122 14, 108 48, 86 64 L -84 64 C -108 46, -118 14, -112 -20 Z"
          fill={pal.hairShade}
          stroke={INK}
          strokeWidth={4.5}
          strokeLinejoin="round"
        />
      </g>
    );
  }
  // Leo: sleek tapered dark hair
  return (
    <g transform={`scale(${dir}, 1)`}>
      <path
        d="M -106 -22 C -114 -92, -68 -142, 4 -142 C 78 -142, 118 -88, 108 -18 C 110 10, 96 42, 74 56 L -74 56 C -98 40, -108 10, -106 -22 Z"
        fill={pal.hairShade}
        stroke={INK}
        strokeWidth={4.5}
        strokeLinejoin="round"
      />
    </g>
  );
};

const AnimeHairFront: React.FC<{pal: CharacterPalette; dir: number}> = ({
  pal,
  dir,
}) => {
  if (pal.style === 'hoodie') {
    // Sam: soft layered curved chestnut bangs + ahoge tuft + warm specular band
    return (
      <g transform={`scale(${dir}, 1)`}>
        <path
          d="M -104 -18
             C -108 -96, -60 -138, 6 -138
             C 76 -138, 114 -90, 108 -14
             Q 104 16 92 26
             Q 90 -8 82 -34
             Q 70 -16 58 -24
             Q 52 -42 38 -56
             Q 30 -24 18 -20
             Q 10 -44 -2 -58
             Q -12 -22 -24 -18
             Q -32 -42 -46 -54
             Q -58 -24 -70 -20
             Q -78 -36 -84 -42
             Q -90 -8 -94 24
             Q -104 10 -104 -18 Z"
          fill={pal.hairBase}
          stroke={INK}
          strokeWidth={4.2}
          strokeLinejoin="round"
        />
        {/* Playful stray ahoge on top */}
        <path
          d="M -6 -134 Q 14 -164 36 -146 Q 14 -144 4 -132"
          fill={pal.hairBase}
          stroke={INK}
          strokeWidth={3.8}
          strokeLinejoin="round"
        />
        {/* Soft curved anime highlight band */}
        <path
          d="M -64 -78 Q -32 -96 -4 -82 Q 26 -96 64 -76"
          fill="none"
          stroke={pal.hairHi}
          strokeWidth={8}
          strokeLinecap="round"
          opacity={0.72}
        />
      </g>
    );
  }

  // Leo: sleek side-parted dark anime bangs + sharp cool sheen
  return (
    <g transform={`scale(${dir}, 1)`}>
      <path
        d="M -102 -20
           C -106 -94, -56 -136, 6 -136
           C 72 -136, 110 -90, 104 -18
           Q 100 10 90 18
           Q 86 -16 78 -40
           Q 62 -22 46 -28
           Q 38 -48 24 -62
           Q 12 -28 -2 -26
           Q -14 -48 -28 -64
           Q -42 -28 -58 -28
           Q -72 -44 -82 -24
           Q -88 0 -92 18
           Q -102 4 -102 -20 Z"
        fill={pal.hairBase}
        stroke={INK}
        strokeWidth={4.2}
        strokeLinejoin="round"
      />
      <path
        d="M -60 -80 Q -10 -100 58 -80"
        fill="none"
        stroke={pal.hairHi}
        strokeWidth={7.5}
        strokeLinecap="round"
        opacity={0.7}
      />
    </g>
  );
};

const AnimeArm: React.FC<{
  points: [number, number, number, number, number, number];
  pal: CharacterPalette;
  handType: 'open' | 'point' | 'fist' | 'rest';
  dir: number;
}> = ({points, pal, handType, dir}) => {
  const [x1, y1, x2, y2, x3, y3] = points;
  const sleeveColor = pal.topMain;
  const forearmColor = pal.style === 'shirt_tie' ? SKIN : pal.topMain;

  return (
    <g>
      {/* Upper arm sleeve */}
      <path
        d={`M ${x1} ${y1} L ${x2} ${y2}`}
        stroke={INK}
        strokeWidth={42}
        strokeLinecap="round"
      />
      <path
        d={`M ${x1} ${y1} L ${x2} ${y2}`}
        stroke={sleeveColor}
        strokeWidth={33}
        strokeLinecap="round"
      />

      {/* Forearm (rolled sleeve shows skin for Leo) */}
      <path
        d={`M ${x2} ${y2} L ${x3} ${y3}`}
        stroke={INK}
        strokeWidth={pal.style === 'shirt_tie' ? 32 : 36}
        strokeLinecap="round"
      />
      <path
        d={`M ${x2} ${y2} L ${x3} ${y3}`}
        stroke={forearmColor}
        strokeWidth={pal.style === 'shirt_tie' ? 24 : 27}
        strokeLinecap="round"
      />

      {/* Rolled cuff band on shirt_tie */}
      {pal.style === 'shirt_tie' && (
        <circle
          cx={x2}
          cy={y2}
          r={18}
          fill={pal.topShade}
          stroke={INK}
          strokeWidth={3.8}
        />
      )}

      {/* Stylized cute anime hand */}
      <g transform={`translate(${x3}, ${y3})`}>
        {handType === 'open' ? (
          <path
            d={`M ${-dir * 12} 10 C ${-dir * 16} -6, ${-dir * 6} -16, ${dir * 6} -14 C ${dir * 16} -12, ${dir * 22} -6, ${dir * 20} 4 C ${dir * 18} 13, ${dir * 4} 16, ${-dir * 12} 10 Z`}
            fill={SKIN}
            stroke={INK}
            strokeWidth={3.8}
            strokeLinejoin="round"
          />
        ) : (
          <ellipse
            cx={0}
            cy={0}
            rx={16}
            ry={14}
            fill={SKIN}
            stroke={INK}
            strokeWidth={3.8}
          />
        )}
        {handType === 'point' && (
          <>
            <line
              x1={dir * 8}
              y1={-4}
              x2={dir * 31}
              y2={-7}
              stroke={INK}
              strokeWidth={11}
              strokeLinecap="round"
            />
            <line
              x1={dir * 8}
              y1={-4}
              x2={dir * 29}
              y2={-7}
              stroke={SKIN}
              strokeWidth={5.5}
              strokeLinecap="round"
            />
          </>
        )}
      </g>
    </g>
  );
};

export const AnimeVectorChar: React.FC<AnimeVectorCharProps> = ({
  x,
  seatY,
  side,
  scale = 1,
  pose,
  poseStartFrame = 0,
  emotion,
  mouthShape,
  isSpeaking,
  glasses = false,
  seed = 1,
}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dir = side === 'left' ? 1 : -1;
  const pal = side === 'left' ? SAM_PALETTE : LEO_PALETTE;

  // Breathing & lively speaking bounce
  const breathY = Math.sin((frame / fps) * 2.1 + seed) * 2.8;
  const speakBob = isSpeaking
    ? Math.sin((frame / fps) * 11.5 + seed) * 3.4
    : 0;
  const speakTilt = isSpeaking
    ? Math.sin((frame / fps) * 6.5 + seed) * 1.9 * dir
    : Math.sin((frame / fps) * 1.3 + seed) * 0.7;

  const posePop = spring({
    frame: Math.max(0, frame - poseStartFrame),
    fps,
    config: {damping: 14, stiffness: 175, mass: 0.75},
  });
  const bounceScaleY = 1 + (1 - posePop) * 0.035;
  const bounceScaleX = 1 - (1 - posePop) * 0.02;

  const blink = getBlinkAmount(frame, fps, seed);

  // Seated chibi-anime proportions relative to (0, 0) = top center of stool cushion
  const headCenterY = -368 + breathY + speakBob;

  // Arm endpoints for each pose (in local character coordinates, facing +X = dir)
  const shBackX = -dir * 58;
  const shFrontX = dir * 56;
  const shY = -226 + breathY;

  const renderBackArm = () => {
    switch (pose) {
      case 'shrug':
        return (
          <AnimeArm
            points={[shBackX, shY, -dir * 114, shY + 52, -dir * 158, shY + 8]}
            pal={pal}
            handType="open"
            dir={-dir}
          />
        );
      case 'explain':
        return (
          <AnimeArm
            points={[shBackX, shY, -dir * 72, shY + 82, dir * 82, shY + 66]}
            pal={pal}
            handType="open"
            dir={dir}
          />
        );
      case 'point':
        return (
          <AnimeArm
            points={[shBackX, shY, -dir * 76, shY + 115, -dir * 52, -26]}
            pal={pal}
            handType="rest"
            dir={-dir}
          />
        );
      case 'chin_think':
        return (
          <AnimeArm
            points={[shBackX, shY, -dir * 66, shY + 108, dir * 24, shY + 102]}
            pal={pal}
            handType="rest"
            dir={dir}
          />
        );
      case 'crossed':
        return null; // Rendered cleanly in front of torso
      case 'rest_lap':
      default:
        return (
          <AnimeArm
            points={[shBackX, shY, -dir * 72, shY + 116, -dir * 42, -24]}
            pal={pal}
            handType="rest"
            dir={-dir}
          />
        );
    }
  };

  const renderFrontArm = () => {
    switch (pose) {
      case 'point':
        return (
          <AnimeArm
            points={[shFrontX, shY, dir * 102, shY + 26, dir * 184, shY - 14]}
            pal={pal}
            handType="point"
            dir={dir}
          />
        );
      case 'explain':
        return (
          <AnimeArm
            points={[shFrontX, shY, dir * 94, shY + 68, dir * 158, shY + 24]}
            pal={pal}
            handType="open"
            dir={dir}
          />
        );
      case 'shrug':
        return (
          <AnimeArm
            points={[shFrontX, shY, dir * 116, shY + 50, dir * 164, shY + 4]}
            pal={pal}
            handType="open"
            dir={dir}
          />
        );
      case 'chin_think':
        return (
          <AnimeArm
            points={[shFrontX, shY, dir * 98, shY + 72, dir * 24, headCenterY + 98]}
            pal={pal}
            handType="fist"
            dir={dir}
          />
        );
      case 'crossed':
        return (
          <g>
            {/* Crossed anime sleeves cleanly layered across chest */}
            <path
              d={`M ${shBackX} ${shY} Q ${-dir * 86} ${shY + 76} ${dir * 62} ${shY + 86}`}
              fill="none"
              stroke={INK}
              strokeWidth={40}
              strokeLinecap="round"
            />
            <path
              d={`M ${shBackX} ${shY} Q ${-dir * 86} ${shY + 76} ${dir * 62} ${shY + 86}`}
              fill="none"
              stroke={pal.topShade}
              strokeWidth={31}
              strokeLinecap="round"
            />
            <path
              d={`M ${shFrontX} ${shY} Q ${dir * 88} ${shY + 78} ${-dir * 64} ${shY + 72}`}
              fill="none"
              stroke={INK}
              strokeWidth={40}
              strokeLinecap="round"
            />
            <path
              d={`M ${shFrontX} ${shY} Q ${dir * 88} ${shY + 78} ${-dir * 64} ${shY + 72}`}
              fill="none"
              stroke={pal.topMain}
              strokeWidth={31}
              strokeLinecap="round"
            />
          </g>
        );
      case 'rest_lap':
      default:
        return (
          <AnimeArm
            points={[shFrontX, shY, dir * 74, shY + 114, dir * 46, -24]}
            pal={pal}
            handType="rest"
            dir={dir}
          />
        );
    }
  };

  return (
    <g
      transform={`translate(${x}, ${seatY}) scale(${scale * bounceScaleX}, ${scale * bounceScaleY})`}
    >
      {/* Contact shadow on stool cushion */}
      <ellipse cx={0} cy={4} rx={84} ry={16} fill="#000000" opacity={0.22} />

      {/* Seated Anime Legs (pants + sneakers/shoes resting toward footrest) */}
      <g>
        {/* Back leg */}
        <path
          d={`M ${-dir * 26} -8 Q ${-dir * 38} 82 ${-dir * 42} 196`}
          fill="none"
          stroke={INK}
          strokeWidth={44}
          strokeLinecap="round"
        />
        <path
          d={`M ${-dir * 26} -8 Q ${-dir * 38} 82 ${-dir * 42} 196`}
          fill="none"
          stroke={pal.pantsShade}
          strokeWidth={35}
          strokeLinecap="round"
        />
        {/* Back shoe */}
        <ellipse
          cx={-dir * 24}
          cy={204}
          rx={34}
          ry={15}
          fill={pal.shoeMain}
          stroke={INK}
          strokeWidth={4.5}
        />

        {/* Front leg */}
        <path
          d={`M ${dir * 24} -6 Q ${dir * 46} 84 ${dir * 42} 198`}
          fill="none"
          stroke={INK}
          strokeWidth={46}
          strokeLinecap="round"
        />
        <path
          d={`M ${dir * 24} -6 Q ${dir * 46} 84 ${dir * 42} 198`}
          fill="none"
          stroke={pal.pantsMain}
          strokeWidth={37}
          strokeLinecap="round"
        />
        {/* Front shoe */}
        <ellipse
          cx={dir * 62}
          cy={206}
          rx={36}
          ry={16}
          fill={pal.shoeMain}
          stroke={INK}
          strokeWidth={4.5}
        />
        <path
          d={`M ${dir * 28} 214 L ${dir * 96} 214`}
          stroke={pal.shoeSole}
          strokeWidth={6}
          strokeLinecap="round"
        />
      </g>

      {/* Back arm behind torso */}
      {renderBackArm()}

      {/* Anime Torso (Hoodie for Sam, Shirt + Tie for Leo) */}
      <g transform={`translate(0, ${breathY})`}>
        {/* Main torso silhouette with softer chibi-anime shoulders */}
        <path
          d="M -66 -238
             Q 0 -254 66 -238
             C 82 -172, 76 -80, 66 -6
             Q 0 12 -66 -6
             C -76 -80, -82 -172, -66 -238 Z"
          fill={pal.topMain}
          stroke={INK}
          strokeWidth={5}
          strokeLinejoin="round"
        />

        {/* Side cel shadow on torso */}
        <path
          d={`M ${-dir * 64} -236 C ${-dir * 78} -168, ${-dir * 72} -78, ${-dir * 62} -8 L ${-dir * 22} -2 C ${-dir * 32} -84, ${-dir * 34} -168, ${-dir * 24} -244 Z`}
          fill={pal.topShade}
          opacity={0.72}
        />

        {pal.style === 'hoodie' ? (
          <>
            {/* Inner white t-shirt triangle */}
            <path
              d="M -28 -244 L 0 -192 L 28 -244 Z"
              fill={pal.topAccent}
              stroke={INK}
              strokeWidth={4}
              strokeLinejoin="round"
            />
            {/* Hoodie zip seam */}
            <line
              x1={0}
              y1={-192}
              x2={0}
              y2={2}
              stroke={pal.topShade}
              strokeWidth={4}
            />
            {/* Hoodie drawstrings */}
            <path
              d="M -16 -222 Q -20 -184 -14 -158"
              fill="none"
              stroke={pal.topAccent}
              strokeWidth={4.5}
              strokeLinecap="round"
            />
            <path
              d="M 16 -222 Q 20 -184 14 -158"
              fill="none"
              stroke={pal.topAccent}
              strokeWidth={4.5}
              strokeLinecap="round"
            />
            {/* Hood collar roll */}
            <path
              d="M -52 -244 Q 0 -218 52 -244"
              fill="none"
              stroke={INK}
              strokeWidth={5}
              strokeLinecap="round"
            />
          </>
        ) : (
          <>
            {/* Crisp shirt collar */}
            <path
              d="M -36 -250 L -12 -204 L 0 -224 L 12 -204 L 36 -250"
              fill="#FFFFFF"
              stroke={INK}
              strokeWidth={4}
              strokeLinejoin="round"
            />
            {/* Loosened burgundy anime necktie */}
            <polygon
              points="-10,-222 10,-222 15,-202 0,-192 -15,-202"
              fill={pal.topAccent}
              stroke={INK}
              strokeWidth={3.8}
              strokeLinejoin="round"
            />
            <polygon
              points="-9,-196 9,-196 16,-76 0,-52 -16,-76"
              fill={pal.topAccent}
              stroke={INK}
              strokeWidth={3.8}
              strokeLinejoin="round"
            />
            {/* Pocket detail */}
            <path
              d={`M ${dir * 24} -168 L ${dir * 52} -168 L ${dir * 52} -140 Q ${dir * 38} -132 ${dir * 24} -140 Z`}
              fill={pal.topShade}
              opacity={0.55}
              stroke={INK}
              strokeWidth={2.5}
            />
          </>
        )}
      </g>

      {/* Short natural anime neck overlapping cleanly into head */}
      <g transform={`translate(0, ${breathY})`}>
        <rect
          x={-18}
          y={-282}
          width={36}
          height={44}
          rx={12}
          fill={SKIN}
          stroke={INK}
          strokeWidth={4.2}
        />
        <path
          d="M -16 -278 Q 0 -256 16 -278 L 16 -262 Q 0 -248 -16 -262 Z"
          fill={SKIN_SHADE}
        />
      </g>

      {/* Front arm (except chin_think rendered above head) */}
      {pose !== 'chin_think' && renderFrontArm()}

      {/* Anime Head Group (pivots gently around neck) */}
      <g
        transform={`translate(0, ${headCenterY}) rotate(${speakTilt}, 0, 108)`}
      >
        {/* Back hair volume behind face */}
        <AnimeHairBack pal={pal} dir={dir} />

        {/* Back ear */}
        <ellipse
          cx={-dir * 92}
          cy={14}
          rx={16}
          ry={22}
          fill={SKIN}
          stroke={INK}
          strokeWidth={4.2}
        />
        <path
          d={`M ${-dir * 96} 8 Q ${-dir * 86} 14 ${-dir * 94} 22`}
          fill="none"
          stroke={SKIN_SHADE}
          strokeWidth={3}
          strokeLinecap="round"
        />

        {/* Anime Head / Soft V-chin Face Contour */}
        <path
          d="M -92 -28
             C -96 -96, -54 -124, 0 -124
             C 54 -124, 96 -96, 92 -28
             C 90 30, 68 72, 26 96
             Q 0 108 -26 96
             C -68 72, -90 30, -92 -28 Z"
          fill={SKIN}
          stroke={INK}
          strokeWidth={4.8}
          strokeLinejoin="round"
        />

        {/* Subtle cel-shaded cheek & chin shadow */}
        <path
          d={`M ${-dir * 88} -20 C ${-dir * 86} 34, ${-dir * 62} 72, ${-dir * 18} 94 Q ${-dir * 52} 70 ${-dir * 68} 10 Z`}
          fill={SKIN_SHADE}
          opacity={0.55}
        />

        {/* Soft anime cheek blush */}
        <ellipse cx={-52 + dir * 7} cy={28} rx={15} ry={7} fill={SKIN_BLUSH} opacity={0.34} />
        <ellipse cx={52 + dir * 7} cy={28} rx={15} ry={7} fill={SKIN_BLUSH} opacity={0.34} />

        {/* Minimalist anime nose */}
        <path
          d={`M ${dir * 10} 18 L ${dir * 15} 30 L ${dir * 9} 33`}
          fill="none"
          stroke="#A8745B"
          strokeWidth={2.8}
          strokeLinecap="round"
          strokeLinejoin="round"
        />

        {/* Expressive Anime Eyes + Brows + Glasses */}
        <AnimeEyes
          emotion={emotion}
          blink={blink}
          dir={dir}
          pal={pal}
          uid={`vec-${side}`}
          glasses={glasses}
        />

        {/* Rhubarb Lip-Sync Anime Mouth */}
        <g transform={`translate(${dir * 8}, 60)`}>
          <AnimeMouth
            shape={mouthShape}
            emotion={emotion}
            dir={dir}
            uid={`vec-${side}`}
            scale={1.18}
          />
        </g>

        {/* Front Layered Anime Hair Bangs & Highlight */}
        <AnimeHairFront pal={pal} dir={dir} />
      </g>

      {/* Chin-think forearm layered cleanly in front of chin */}
      {pose === 'chin_think' && renderFrontArm()}
    </g>
  );
};
