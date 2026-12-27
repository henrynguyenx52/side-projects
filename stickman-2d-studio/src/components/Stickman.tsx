import React from 'react';
import {spring, useCurrentFrame, useVideoConfig} from 'remotion';
import type {ArmPose, Emotion, MouthShape, SpeakerSide} from '../types';

export interface StickmanProps {
  /** World X coordinate of the seated hip / stool cushion center */
  x: number;
  /** World Y coordinate of the top surface center of the stool cushion */
  seatY: number;
  /** Which side of the frame the character sits on (determines facing direction) */
  side: SpeakerSide;
  /** Overall rig scale (1.0 matches 1080x1920 reference reel proportions) */
  scale?: number;
  /** Current arm pose */
  pose: ArmPose;
  /** Previous arm pose (for subtle spring pop when switching) */
  prevPose?: ArmPose;
  /** Frame when the current pose started */
  poseStartFrame?: number;
  /** Facial eye/brow expression */
  emotion: Emotion;
  /** Current Rhubarb viseme mouth shape */
  mouthShape: MouthShape;
  /** True while this character is actively speaking */
  isSpeaking: boolean;
  /** Optional glasses accessory */
  glasses?: boolean;
  /** Optional necktie color */
  tieColor?: string;
  /** Unique numeric seed offset so both characters blink/breathe independently */
  seed?: number;
}

const INK = '#111111';
const SKIN = '#EFE6D5';
const SKIN_SHADOW = '#D9CCB4';
const SKIN_HI = '#F7F1E6';
const MOUTH_DARK = '#261414';
const TONGUE = '#E06B6B';
const TEETH = '#FFFFFF';
const LENS = '#EBF6FC';

/**
 * Deterministic auto-blink returning 0 (open) to 1 (closed).
 */
function getBlinkAmount(frame: number, fps: number, seed: number): number {
  const period = Math.round(fps * (3.6 + (seed % 3) * 0.45));
  const phase = (frame + Math.round(seed * 37)) % period;
  // Blink lasts ~5 frames (~0.16s)
  if (phase === 0 || phase === 4) return 0.55;
  if (phase === 1 || phase === 2 || phase === 3) return 1.0;
  return 0;
}

/**
 * Crisp 9-shape Rhubarb viseme mouth sprites (A–H, X), centered around (0, 0),
 * designed facing right (+X). Pass dir = -1 when facing left so asymmetrical shapes stay natural.
 */
const MouthSprite: React.FC<{
  shape: MouthShape;
  emotion: Emotion;
  dir: number;
  uid: string;
}> = ({shape, emotion, dir, uid}) => {
  const sx = dir;
  switch (shape) {
    case 'A':
      // Closed lips (M, B, P)
      return (
        <g transform={`scale(${sx}, 1)`}>
          <path
            d="M -28 2 Q 0 -3 28 2"
            fill="none"
            stroke={INK}
            strokeWidth={7.5}
            strokeLinecap="round"
          />
          <path
            d="M -31 -3 Q -27 3 -26 7"
            fill="none"
            stroke={INK}
            strokeWidth={4.5}
            strokeLinecap="round"
          />
          <path
            d="M 31 -3 Q 27 3 26 7"
            fill="none"
            stroke={INK}
            strokeWidth={4.5}
            strokeLinecap="round"
          />
        </g>
      );

    case 'B':
      // Slightly open, clenched white teeth (K, S, T, EE, etc.)
      return (
        <g transform={`scale(${sx}, 1)`}>
          <rect
            x={-30}
            y={-11}
            width={60}
            height={22}
            rx={9}
            fill={TEETH}
            stroke={INK}
            strokeWidth={6.5}
          />
          <line
            x1={-28}
            y1={1}
            x2={28}
            y2={1}
            stroke={INK}
            strokeWidth={3.8}
          />
          <line x1={-12} y1={-10} x2={-12} y2={10} stroke="#CCCCCC" strokeWidth={2} />
          <line x1={6} y1={-10} x2={6} y2={10} stroke="#CCCCCC" strokeWidth={2} />
        </g>
      );

    case 'C':
      // Medium open vowel (EH, AE)
      return (
        <g transform={`scale(${sx}, 1)`}>
          <defs>
            <clipPath id={`mc-clip-${uid}`}>
              <path d="M -32 -12 Q 0 -17 32 -12 Q 30 22 0 24 Q -30 22 -32 -12 Z" />
            </clipPath>
          </defs>
          <path
            d="M -32 -12 Q 0 -17 32 -12 Q 30 22 0 24 Q -30 22 -32 -12 Z"
            fill={MOUTH_DARK}
          />
          <g clipPath={`url(#mc-clip-${uid})`}>
            <rect x={-34} y={-18} width={68} height={15} rx={3} fill={TEETH} />
            <ellipse cx={0} cy={22} rx={20} ry={12} fill={TONGUE} />
          </g>
          <path
            d="M -32 -12 Q 0 -17 32 -12 Q 30 22 0 24 Q -30 22 -32 -12 Z"
            fill="none"
            stroke={INK}
            strokeWidth={6.5}
            strokeLinejoin="round"
          />
        </g>
      );

    case 'D':
      // Wide open vowel (AA, AI)
      return (
        <g transform={`scale(${sx}, 1)`}>
          <defs>
            <clipPath id={`md-clip-${uid}`}>
              <path d="M -36 -16 Q 0 -22 36 -16 Q 34 30 0 33 Q -34 30 -36 -16 Z" />
            </clipPath>
          </defs>
          <path
            d="M -36 -16 Q 0 -22 36 -16 Q 34 30 0 33 Q -34 30 -36 -16 Z"
            fill={MOUTH_DARK}
          />
          <g clipPath={`url(#md-clip-${uid})`}>
            <rect x={-38} y={-22} width={76} height={17} rx={4} fill={TEETH} />
            <ellipse cx={0} cy={28} rx={24} ry={15} fill={TONGUE} />
          </g>
          <path
            d="M -36 -16 Q 0 -22 36 -16 Q 34 30 0 33 Q -34 30 -36 -16 Z"
            fill="none"
            stroke={INK}
            strokeWidth={6.5}
            strokeLinejoin="round"
          />
        </g>
      );

    case 'E':
      // Rounded medium open (O, ER)
      return (
        <g transform={`scale(${sx}, 1)`}>
          <defs>
            <clipPath id={`me-clip-${uid}`}>
              <ellipse cx={0} cy={3} rx={22} ry={21} />
            </clipPath>
          </defs>
          <ellipse cx={0} cy={3} rx={22} ry={21} fill={MOUTH_DARK} />
          <g clipPath={`url(#me-clip-${uid})`}>
            <rect x={-24} y={-20} width={48} height={11} fill={TEETH} />
            <ellipse cx={0} cy={21} rx={15} ry={10} fill={TONGUE} />
          </g>
          <ellipse
            cx={0}
            cy={3}
            rx={22}
            ry={21}
            fill="none"
            stroke={INK}
            strokeWidth={6.5}
          />
        </g>
      );

    case 'F':
      // Tight puckered circle (W, UW, OO)
      return (
        <g transform={`scale(${sx}, 1)`}>
          <ellipse
            cx={0}
            cy={3}
            rx={13}
            ry={15}
            fill={MOUTH_DARK}
            stroke={INK}
            strokeWidth={6.5}
          />
          <ellipse cx={0} cy={12} rx={8} ry={5} fill={TONGUE} />
        </g>
      );

    case 'G':
      // Upper teeth touching lower lip (F, V)
      return (
        <g transform={`scale(${sx}, 1)`}>
          <path
            d="M -28 -6 Q 0 -10 28 -6 Q 24 12 0 13 Q -24 12 -28 -6 Z"
            fill={MOUTH_DARK}
            stroke={INK}
            strokeWidth={6}
          />
          <rect
            x={-23}
            y={-7}
            width={46}
            height={11}
            rx={3}
            fill={TEETH}
            stroke={INK}
            strokeWidth={3.5}
          />
          <path
            d="M -27 6 Q 0 14 27 6"
            fill="none"
            stroke={INK}
            strokeWidth={6}
            strokeLinecap="round"
          />
        </g>
      );

    case 'H':
      // Open with raised tongue (L)
      return (
        <g transform={`scale(${sx}, 1)`}>
          <defs>
            <clipPath id={`mh-clip-${uid}`}>
              <path d="M -30 -11 Q 0 -16 30 -11 Q 27 20 0 22 Q -27 20 -30 -11 Z" />
            </clipPath>
          </defs>
          <path
            d="M -30 -11 Q 0 -16 30 -11 Q 27 20 0 22 Q -27 20 -30 -11 Z"
            fill={MOUTH_DARK}
          />
          <g clipPath={`url(#mh-clip-${uid})`}>
            <rect x={-32} y={-16} width={64} height={13} fill={TEETH} />
            <path
              d="M -18 22 Q -2 -4 18 10 Q 12 25 -18 22 Z"
              fill={TONGUE}
            />
          </g>
          <path
            d="M -30 -11 Q 0 -16 30 -11 Q 27 20 0 22 Q -27 20 -30 -11 Z"
            fill="none"
            stroke={INK}
            strokeWidth={6.5}
            strokeLinejoin="round"
          />
        </g>
      );

    case 'X':
    default: {
      // Resting mouth shaped subtly by emotion
      let d = 'M -24 2 Q 0 4 24 0';
      if (emotion === 'smug') d = 'M -22 4 Q 4 10 28 -4';
      else if (emotion === 'angry') d = 'M -26 7 Q 0 -5 26 7';
      else if (emotion === 'annoyed') d = 'M -24 4 Q 0 0 24 4';
      else if (emotion === 'shocked') {
        return (
          <ellipse
            cx={0}
            cy={4}
            rx={14}
            ry={16}
            fill={MOUTH_DARK}
            stroke={INK}
            strokeWidth={6}
          />
        );
      } else if (emotion === 'squint') d = 'M -22 3 Q 0 -1 22 4';
      return (
        <g transform={`scale(${sx}, 1)`}>
          <path
            d={d}
            fill="none"
            stroke={INK}
            strokeWidth={7}
            strokeLinecap="round"
          />
        </g>
      );
    }
  }
};

/**
 * Draws eyes + pupils + brows for each emotion + auto-blink overlay.
 */
const EyesAndBrows: React.FC<{
  emotion: Emotion;
  dir: number;
  blink: number;
  glasses?: boolean;
}> = ({emotion, dir, blink, glasses}) => {
  // Slight offset toward the other character
  const faceShiftX = dir * 18;
  const eyeY = -492;
  const leftEyeX = faceShiftX - 33;
  const rightEyeX = faceShiftX + 33;

  // Eye sizing by emotion
  let rx = 25;
  let ry = 31;
  let pupilR = 7.5;
  let pupilOffsetX = dir * 7;
  let pupilOffsetY = 1;

  if (emotion === 'shocked') {
    rx = 29;
    ry = 36;
    pupilR = 5.5;
    pupilOffsetY = 0;
  } else if (emotion === 'squint') {
    ry = 20;
    pupilR = 6.5;
  } else if (emotion === 'annoyed') {
    ry = 27;
    pupilOffsetY = 2;
  } else if (emotion === 'smug') {
    ry = 26;
    pupilOffsetY = 3;
  } else if (emotion === 'angry') {
    ry = 29;
    pupilOffsetY = 2;
  }

  // Eyelid droop heights (top flat lid mask)
  const droop =
    emotion === 'annoyed'
      ? 0.36
      : emotion === 'smug'
        ? 0.42
        : emotion === 'squint'
          ? 0.25
          : 0;

  // Brow lines relative to eye center
  const getBrowPath = (ex: number, isInnerLeft: boolean) => {
    const sign = isInnerLeft ? 1 : -1; // points toward bridge of nose
    switch (emotion) {
      case 'angry':
        return `M ${ex - 26} ${eyeY - (isInnerLeft ? 50 : 32)} Q ${ex} ${eyeY - 40} ${ex + 26} ${eyeY - (isInnerLeft ? 32 : 50)}`;
      case 'annoyed':
        return `M ${ex - 26} ${eyeY - 36} L ${ex + 26} ${eyeY - 36}`;
      case 'shocked':
        return `M ${ex - 25} ${eyeY - 56} Q ${ex} ${eyeY - 72} ${ex + 25} ${eyeY - 56}`;
      case 'smug':
        return isInnerLeft
          ? `M ${ex - 26} ${eyeY - 34} Q ${ex} ${eyeY - 38} ${ex + 24} ${eyeY - 34}`
          : `M ${ex - 24} ${eyeY - 44} Q ${ex} ${eyeY - 58} ${ex + 26} ${eyeY - 42}`;
      case 'squint':
        return `M ${ex - 26} ${eyeY - (isInnerLeft ? 40 : 30)} Q ${ex} ${eyeY - 34} ${ex + 26} ${eyeY - (isInnerLeft ? 30 : 40)}`;
      case 'neutral':
      default:
        return `M ${ex - 24} ${eyeY - 44 - sign * 1} Q ${ex} ${eyeY - 51} ${ex + 24} ${eyeY - 44 + sign * 1}`;
    }
  };

  const renderEye = (ex: number, idKey: string) => {
    const isClosed = blink >= 0.9;
    if (isClosed) {
      return (
        <path
          key={idKey}
          d={`M ${ex - rx + 2} ${eyeY + 2} Q ${ex} ${eyeY + 12} ${ex + rx - 2} ${eyeY + 2}`}
          fill="none"
          stroke={INK}
          strokeWidth={7}
          strokeLinecap="round"
        />
      );
    }

    const effRy = ry * (1 - blink * 0.65);
    const lidY = eyeY - effRy + effRy * 2 * droop;

    return (
      <g key={idKey}>
        <defs>
          <clipPath id={`eye-clip-${idKey}`}>
            <ellipse cx={ex} cy={eyeY} rx={rx} ry={effRy} />
          </clipPath>
        </defs>
        <ellipse cx={ex} cy={eyeY} rx={rx} ry={effRy} fill="#FFFFFF" />
        <g clipPath={`url(#eye-clip-${idKey})`}>
          <circle
            cx={ex + pupilOffsetX}
            cy={eyeY + pupilOffsetY}
            r={pupilR}
            fill={INK}
          />
          {droop > 0 && (
            <rect
              x={ex - rx - 4}
              y={eyeY - effRy - 4}
              width={rx * 2 + 8}
              height={lidY - (eyeY - effRy - 4)}
              fill={SKIN}
            />
          )}
          {droop > 0 && (
            <line
              x1={ex - rx - 2}
              y1={lidY}
              x2={ex + rx + 2}
              y2={lidY}
              stroke={INK}
              strokeWidth={6}
            />
          )}
        </g>
        <ellipse
          cx={ex}
          cy={eyeY}
          rx={rx}
          ry={effRy}
          fill="none"
          stroke={INK}
          strokeWidth={6}
        />
      </g>
    );
  };

  const uid = `${dir > 0 ? 'L' : 'R'}`;

  return (
    <g>
      {renderEye(leftEyeX, `${uid}-l`)}
      {renderEye(rightEyeX, `${uid}-r`)}

      {/* Optional cartoon rectangular glasses */}
      {glasses && (
        <g>
          {/* Temple arm going back toward side of head */}
          <line
            x1={dir < 0 ? rightEyeX + 30 : leftEyeX - 30}
            y1={eyeY - 2}
            x2={dir < 0 ? 114 : -114}
            y2={eyeY - 10}
            stroke={INK}
            strokeWidth={6}
            strokeLinecap="round"
          />
          {/* Left lens */}
          <rect
            x={leftEyeX - 33}
            y={eyeY - 17}
            width={63}
            height={38}
            rx={7}
            fill={LENS}
            fillOpacity={0.32}
            stroke={INK}
            strokeWidth={6.5}
          />
          {/* Bridge */}
          <path
            d={`M ${leftEyeX + 30} ${eyeY - 4} Q ${faceShiftX} ${eyeY - 11} ${rightEyeX - 30} ${eyeY - 4}`}
            fill="none"
            stroke={INK}
            strokeWidth={6.5}
          />
          {/* Right lens */}
          <rect
            x={rightEyeX - 30}
            y={eyeY - 17}
            width={63}
            height={38}
            rx={7}
            fill={LENS}
            fillOpacity={0.32}
            stroke={INK}
            strokeWidth={6.5}
          />
          {/* Subtle lens shine */}
          <line
            x1={leftEyeX - 18}
            y1={eyeY - 8}
            x2={leftEyeX - 6}
            y2={eyeY + 12}
            stroke="#FFFFFF"
            strokeWidth={3.5}
            strokeOpacity={0.75}
            strokeLinecap="round"
          />
          <line
            x1={rightEyeX - 16}
            y1={eyeY - 8}
            x2={rightEyeX - 4}
            y2={eyeY + 12}
            stroke="#FFFFFF"
            strokeWidth={3.5}
            strokeOpacity={0.75}
            strokeLinecap="round"
          />
        </g>
      )}

      {/* Eyebrows */}
      <path
        d={getBrowPath(leftEyeX, true)}
        fill="none"
        stroke={INK}
        strokeWidth={7.5}
        strokeLinecap="round"
      />
      <path
        d={getBrowPath(rightEyeX, false)}
        fill="none"
        stroke={INK}
        strokeWidth={7.5}
        strokeLinecap="round"
      />
    </g>
  );
};

/**
 * Draws a crisp thick stickman arm with rounded mitten hand.
 */
const ArmPath: React.FC<{
  d: string;
  handX?: number;
  handY?: number;
}> = ({d, handX, handY}) => (
  <g>
    <path
      d={d}
      fill="none"
      stroke={INK}
      strokeWidth={22}
      strokeLinecap="round"
      strokeLinejoin="round"
    />
    {handX !== undefined && handY !== undefined && (
      <circle cx={handX} cy={handY} r={13} fill={INK} />
    )}
  </g>
);

/**
 * 6 Expressive arm poses anchored to torso shoulders (~(-36, -325) and (36, -325))
 * designed facing right (+X) and cleanly mirrored via scale(dir, 1).
 */
const Arms: React.FC<{
  pose: ArmPose;
  dir: number;
  gestureWave: number;
}> = ({pose, dir, gestureWave}) => {
  const wave = gestureWave * 14;
  switch (pose) {
    case 'crossed':
      return (
        <g transform={`scale(${dir}, 1)`}>
          {/* Back arm looping across lower chest with crisp diagonal */}
          <ArmPath d="M 38 -318 Q 92 -254 66 -196 L -50 -152" />
          <circle cx={-56} cy={-150} r={13} fill={INK} />
          {/* Tiny inner cream separation line so crossed arms clearly overlap */}
          <path
            d="M -52 -194 L 54 -158"
            fill="none"
            stroke={SKIN}
            strokeWidth={30}
            strokeLinecap="round"
          />
          {/* Front arm crisscrossing cleanly over the back arm */}
          <ArmPath d="M -38 -318 Q -88 -244 -56 -196 L 58 -154" />
          <circle cx={62} cy={-152} r={13} fill={INK} />
        </g>
      );

    case 'point':
      return (
        <g transform={`scale(${dir}, 1)`}>
          {/* Rear arm curving smoothly down to rest on edge of stool seat */}
          <ArmPath d="M -38 -318 Q -88 -195 -68 -52 Q -62 -12 -32 6" handX={-28} handY={8} />
          {/* Expressive pointing arm angled forward & up */}
          <g transform={`rotate(${wave * 0.45}, 38, -318)`}>
            <ArmPath d="M 38 -318 Q 108 -292 184 -340" />
            {/* Open pointing hand */}
            <circle cx={186} cy={-340} r={14} fill={INK} />
            <line
              x1={190}
              y1={-344}
              x2={224}
              y2={-358}
              stroke={INK}
              strokeWidth={11}
              strokeLinecap="round"
            />
          </g>
        </g>
      );

    case 'explain':
      return (
        <g transform={`scale(${dir}, 1)`}>
          {/* Both arms gesturing forward dynamically */}
          <g transform={`rotate(${-wave * 0.5}, -38, -318)`}>
            <ArmPath d="M -38 -318 Q 18 -216 96 -212 L 154 -250" handX={158} handY={-252} />
            <line x1={156} y1={-252} x2={178} y2={-270} stroke={INK} strokeWidth={9} strokeLinecap="round" />
            <line x1={158} y1={-246} x2={186} y2={-252} stroke={INK} strokeWidth={9} strokeLinecap="round" />
          </g>
          <g transform={`rotate(${wave * 0.6}, 38, -318)`}>
            <ArmPath d="M 38 -318 Q 92 -232 146 -196 L 194 -226" handX={198} handY={-228} />
            <line x1={196} y1={-230} x2={218} y2={-248} stroke={INK} strokeWidth={9} strokeLinecap="round" />
            <line x1={198} y1={-224} x2={226} y2={-230} stroke={INK} strokeWidth={9} strokeLinecap="round" />
          </g>
        </g>
      );

    case 'shrug':
      return (
        <g transform={`scale(${dir}, 1)`}>
          <g transform={`rotate(${-wave * 0.35}, -38, -318)`}>
            <ArmPath d="M -38 -318 Q -114 -312 -128 -254 L -180 -286" handX={-184} handY={-288} />
            <path d="M -182 -290 L -210 -298 M -186 -284 L -206 -272 M -178 -294 L -196 -312" fill="none" stroke={INK} strokeWidth={8.5} strokeLinecap="round" />
          </g>
          <g transform={`rotate(${wave * 0.35}, 38, -318)`}>
            <ArmPath d="M 38 -318 Q 114 -312 128 -254 L 180 -286" handX={184} handY={-288} />
            <path d="M 182 -290 L 210 -298 M 186 -284 L 206 -272 M 178 -294 L 196 -312" fill="none" stroke={INK} strokeWidth={8.5} strokeLinecap="round" />
          </g>
        </g>
      );

    case 'chin_think':
      return (
        <g transform={`scale(${dir}, 1)`}>
          {/* Supporting arm tucked cleanly under elbow across chest */}
          <ArmPath d="M -38 -318 Q -78 -236 -38 -178 L 62 -178" handX={66} handY={-178} />
          {/* Elbow rests on supporting arm; forearm rises clearly in front of jawline */}
          <ArmPath d="M 38 -318 Q 92 -260 68 -178" />
        </g>
      );

    case 'rest_lap':
    default:
      return (
        <g transform={`scale(${dir}, 1)`}>
          {/* Back arm curving gently forward onto thigh */}
          <ArmPath d="M -38 -318 Q -80 -195 -48 -68 Q 18 -34 102 -8" handX={106} handY={-6} />
          {/* Front arm hanging straight down alongside stool cushion */}
          <ArmPath d="M 38 -318 Q 90 -195 76 -48 Q 72 -18 52 -6" handX={50} handY={-4} />
        </g>
      );
  }
};

export const Stickman: React.FC<StickmanProps> = ({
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
  tieColor,
  seed = 1,
}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();

  // Left character faces right (+1), right character faces left (-1)
  const dir = side === 'left' ? 1 : -1;

  // Gentle breathing bob
  const breath = Math.sin((frame / fps) * 2.1 + seed * 1.9);
  const torsoScaleY = 1 + breath * 0.012;
  const breathY = -breath * 3.5;

  // Subtle lively head bounce & tilt while speaking
  const speakBounce = isSpeaking
    ? Math.abs(Math.sin((frame / fps) * 10.5 + seed)) * -4.5
    : 0;
  const headTilt = isSpeaking
    ? Math.sin((frame / fps) * 3.8 + seed) * 2.4 * dir
    : Math.sin((frame / fps) * 0.9 + seed) * 0.8 * dir;

  // Spring pop on pose transitions
  const poseSpring = spring({
    frame: Math.max(0, frame - poseStartFrame),
    fps,
    config: {damping: 12, stiffness: 220, mass: 0.7},
  });
  const posePopScale = 0.96 + 0.04 * poseSpring;

  // Gentle talking gesture oscillation
  const gestureWave = isSpeaking ? Math.sin((frame / fps) * 6.5 + seed) : 0;

  // Deterministic auto-blink
  const blink = getBlinkAmount(frame, fps, seed);

  // Cream pear torso path (origin y=0 sits squarely on top of the bar stool cushion)
  const torsoPath =
    'M -24 -366 C -54 -280 -90 -118 -76 -16 C -66 26 -30 34 0 34 C 30 34 66 26 76 -16 C 90 -118 54 -280 24 -366 Z';

  return (
    <g transform={`translate(${x}, ${seatY}) scale(${scale})`}>
      {/* Subtle contact shadow right under hips on stool cushion */}
      <ellipse
        cx={0}
        cy={20}
        rx={94}
        ry={22}
        fill="#2B140C"
        fillOpacity={0.32}
      />

      {/* SEATED STICK LEGS & CREAM OVAL SHOES (rendered in front of stool cushion/legs) */}
      <g transform={`scale(${dir}, 1)`}>
        {/* Back leg */}
        <path
          d="M 18 14 Q 108 18 122 68 L 122 390"
          fill="none"
          stroke={INK}
          strokeWidth={22}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {/* Back shoe */}
        <g transform="translate(178, 396)">
          <ellipse
            cx={0}
            cy={0}
            rx={74}
            ry={40}
            fill={SKIN_SHADOW}
            stroke={INK}
            strokeWidth={10}
          />
          <ellipse cx={-12} cy={-11} rx={38} ry={16} fill={SKIN_HI} fillOpacity={0.45} />
        </g>

        {/* Front leg */}
        <path
          d="M -22 16 Q 78 24 94 74 L 94 416"
          fill="none"
          stroke={INK}
          strokeWidth={23}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {/* Front shoe */}
        <g transform="translate(154, 422)">
          <ellipse
            cx={0}
            cy={0}
            rx={78}
            ry={42}
            fill={SKIN}
            stroke={INK}
            strokeWidth={10}
          />
          <path
            d="M 18 -38 C 68 -32 82 14 58 34 C 36 46 -22 46 -58 28 C 6 24 44 2 18 -38 Z"
            fill={SKIN_SHADOW}
          />
          <ellipse
            cx={0}
            cy={0}
            rx={78}
            ry={42}
            fill="none"
            stroke={INK}
            strokeWidth={10}
          />
        </g>
      </g>

      {/* BREATHING TORSO */}
      <g transform={`translate(0, ${breathY}) scale(1, ${torsoScaleY})`}>
        <defs>
          <clipPath id={`torso-clip-${side}`}>
            <path d={torsoPath} />
          </clipPath>
        </defs>
        <path d={torsoPath} fill={SKIN} />
        <g clipPath={`url(#torso-clip-${side})`}>
          {/* Consistent upper-left key light -> subtle shadow on right side */}
          <path
            d="M 22 -380 C 32 -230 14 -70 -50 48 L 120 48 L 120 -380 Z"
            fill={SKIN_SHADOW}
          />
          {/* Subtle top-left rim highlight */}
          <path
            d="M -20 -358 C -46 -275 -74 -130 -60 -35"
            fill="none"
            stroke={SKIN_HI}
            strokeWidth={12}
            strokeLinecap="round"
            opacity={0.65}
          />
          {/* Optional necktie */}
          {tieColor && (
            <g transform={`translate(${dir * 14}, -358)`}>
              <polygon
                points="-14,0 14,0 9,22 -9,22"
                fill={tieColor}
                stroke={INK}
                strokeWidth={5}
                strokeLinejoin="round"
              />
              <polygon
                points="-9,22 9,22 22,155 0,185 -22,155"
                fill={tieColor}
                stroke={INK}
                strokeWidth={5.5}
                strokeLinejoin="round"
              />
            </g>
          )}
        </g>
        <path
          d={torsoPath}
          fill="none"
          stroke={INK}
          strokeWidth={11}
          strokeLinejoin="round"
        />

        {/* ARMS (with subtle spring pop on pose changes) */}
        <g
          transform={`translate(0, -310) scale(${posePopScale}) translate(0, 310)`}
        >
          <Arms pose={pose} dir={dir} gestureWave={gestureWave} />
        </g>
      </g>

      {/* HEAD (tilts & bounces lightly when speaking) */}
      <g
        transform={`translate(0, ${breathY + speakBounce}) rotate(${headTilt}, 0, -385)`}
      >
        <defs>
          <clipPath id={`head-clip-${side}`}>
            <circle cx={0} cy={-486} r={116} />
          </clipPath>
        </defs>
        <circle cx={0} cy={-486} r={116} fill={SKIN} />
        <g clipPath={`url(#head-clip-${side})`}>
          {/* Consistent right-side cel shadow crescent */}
          <path
            d="M 48 -606 C 88 -538 80 -428 -44 -370 L 140 -370 L 140 -606 Z"
            fill={SKIN_SHADOW}
          />
          {/* Subtle upper-left specular crescent */}
          <path
            d="M -78 -540 C -58 -572 -24 -588 8 -590"
            fill="none"
            stroke={SKIN_HI}
            strokeWidth={12}
            strokeLinecap="round"
            opacity={0.7}
          />
        </g>
        <circle
          cx={0}
          cy={-486}
          r={116}
          fill="none"
          stroke={INK}
          strokeWidth={11}
        />

        {/* Facial Features: Eyes + Brows + Glasses */}
        <EyesAndBrows
          emotion={emotion}
          dir={dir}
          blink={blink}
          glasses={glasses}
        />

        {/* Lip-synced Rhubarb Mouth Sprite */}
        <g transform={`translate(${dir * 20}, -408)`}>
          <MouthSprite shape={mouthShape} emotion={emotion} dir={dir} uid={side} />
        </g>

        {/* Chin-think forearm rendered above jawline so hand sits clearly on chin */}
        {pose === 'chin_think' && (
          <g transform={`scale(${dir}, 1)`}>
            <path
              d="M 68 -178 L 44 -370"
              fill="none"
              stroke={INK}
              strokeWidth={22}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle cx={42} cy={-374} r={14} fill={INK} />
          </g>
        )}
      </g>
    </g>
  );
};
