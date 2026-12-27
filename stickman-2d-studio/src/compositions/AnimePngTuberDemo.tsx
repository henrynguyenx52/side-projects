import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import {AnimePngTuberChar} from '../components/AnimePngTuberChar';
import {TitlePill, TurnCaption} from '../components/Captions';
import type {
  CameraShot,
  Emotion,
  MouthShape,
  TimelineData,
  TimelineTurn,
} from '../types';

interface CameraPreset {
  scale: number;
  cx: number;
  cy: number;
}

const CAMERA_PRESETS: Record<CameraShot, CameraPreset> = {
  wide: {scale: 1.0, cx: 540, cy: 960},
  left: {scale: 1.48, cx: 315, cy: 1090},
  right: {scale: 1.48, cx: 765, cy: 1090},
};

function getTurnAtFrame(turns: TimelineTurn[], frame: number) {
  let activeTurn: TimelineTurn | null = null;
  let stateTurn: TimelineTurn | null = turns[0] ?? null;
  let stateTurnIndex = 0;

  for (let i = 0; i < turns.length; i++) {
    const t = turns[i];
    if (frame >= t.startFrame && frame < t.endFrame) {
      activeTurn = t;
      stateTurn = t;
      stateTurnIndex = i;
      break;
    }
    if (frame >= t.startFrame) {
      stateTurn = t;
      stateTurnIndex = i;
    }
  }

  const prevStateTurn = stateTurnIndex > 0 ? turns[stateTurnIndex - 1] : null;
  return {activeTurn, stateTurn, prevStateTurn};
}

function getMouthShapeForTurn(
  turn: TimelineTurn | null,
  frame: number,
  fps: number
): MouthShape {
  if (!turn) return 'X';
  const localSec = (frame - turn.startFrame) / fps;
  if (localSec < 0 || localSec > turn.audioDuration + 0.04) return 'X';
  for (const cue of turn.mouthCues) {
    if (localSec >= cue.start && localSec < cue.end) return cue.value;
  }
  return 'X';
}

export const AnimePngTuberDemo: React.FC<{timeline: TimelineData}> = ({
  timeline,
}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();

  const {activeTurn, stateTurn, prevStateTurn} = getTurnAtFrame(
    timeline.turns,
    frame
  );

  const targetShot: CameraShot = stateTurn?.camera ?? 'wide';
  const prevShot: CameraShot = prevStateTurn?.camera ?? 'wide';
  const shotStartFrame = stateTurn?.startFrame ?? 0;

  const camProgress =
    targetShot === prevShot
      ? 1
      : spring({
          frame: Math.max(0, frame - shotStartFrame),
          fps,
          config: {damping: 18, stiffness: 135, mass: 0.9},
        });

  const fromCam = CAMERA_PRESETS[prevShot];
  const toCam = CAMERA_PRESETS[targetShot];
  const camScale = interpolate(camProgress, [0, 1], [fromCam.scale, toCam.scale]);
  const camCx = interpolate(camProgress, [0, 1], [fromCam.cx, toCam.cx]);
  const camCy = interpolate(camProgress, [0, 1], [fromCam.cy, toCam.cy]);

  const holdFrames = Math.max(0, frame - shotStartFrame);
  const microZoom = 1 + Math.sin(holdFrames * 0.018) * 0.008;
  const finalScale = camScale * microZoom;

  const rawTx = width / 2 - camCx * finalScale;
  const rawTy = height / 2 - camCy * finalScale;
  const minTx = width - width * finalScale;
  const minTy = height - height * finalScale;
  const tx = Math.min(0, Math.max(minTx, rawTx));
  const ty = Math.min(0, Math.max(minTy, rawTy));

  let leftEmotion: Emotion = 'neutral';
  let rightEmotion: Emotion = 'smug';
  if (stateTurn) {
    if (stateTurn.speaker === 'left') {
      leftEmotion = stateTurn.speakerEmotion;
      rightEmotion = stateTurn.listenerEmotion;
    } else {
      rightEmotion = stateTurn.speakerEmotion;
      leftEmotion = stateTurn.listenerEmotion;
    }
  }

  const leftSpeaking = activeTurn?.speaker === 'left';
  const rightSpeaking = activeTurn?.speaker === 'right';
  const leftMouth: MouthShape = leftSpeaking
    ? getMouthShapeForTurn(activeTurn, frame, fps)
    : 'X';
  const rightMouth: MouthShape = rightSpeaking
    ? getMouthShapeForTurn(activeTurn, frame, fps)
    : 'X';

  // Countertop baseline in 1080x1920 where both anime bust portraits tuck cleanly behind
  const counterTopY = 1425;

  return (
    <AbsoluteFill style={{backgroundColor: '#120D0A', overflow: 'hidden'}}>
      {/* Virtual Camera Stage */}
      <div
        style={{
          width,
          height,
          position: 'relative',
          transformOrigin: '0 0',
          transform: `translate(${tx}px, ${ty}px) scale(${finalScale})`,
        }}
      >
        {/* Anime Bar Background (soft shallow-DOF feel so detailed anime busts pop) */}
        <Img
          src={staticFile('assets/anime/anime-bar-bg.jpg')}
          style={{
            width,
            height,
            position: 'absolute',
            top: 0,
            left: 0,
            objectFit: 'cover',
            filter: 'blur(2.2px) brightness(0.92) saturate(1.06)',
            transform: 'scale(1.03)',
          }}
        />

        {/* Warm ambient evening key glow behind characters */}
        <div
          style={{
            position: 'absolute',
            inset: 0,
            background:
              'radial-gradient(circle at 50% 44%, rgba(255, 206, 130, 0.14) 0%, rgba(16, 10, 8, 0.25) 75%)',
          }}
        />

        {/* Sam (Left Anime PNG-tuber) */}
        <AnimePngTuberChar
          x={290}
          bottomY={counterTopY + 76}
          side="left"
          size={620}
          emotion={leftEmotion}
          mouthShape={leftMouth}
          isSpeaking={leftSpeaking}
          turnStartFrame={shotStartFrame}
          seed={1}
        />

        {/* Leo (Right Anime PNG-tuber) */}
        <AnimePngTuberChar
          x={790}
          bottomY={counterTopY + 76}
          side="right"
          size={620}
          emotion={rightEmotion}
          mouthShape={rightMouth}
          isSpeaking={rightSpeaking}
          turnStartFrame={shotStartFrame}
          seed={2.5}
        />

        {/* Stylized Foreground Bar Counter Ledge (hides bust cutoff naturally!) */}
        <div
          style={{
            position: 'absolute',
            left: -40,
            right: -40,
            top: counterTopY,
            height: 560,
            background:
              'linear-gradient(180deg, #9B643A 0%, #7C4B28 11%, #4A2C1A 14%, #2B1810 42%, #180E0A 100%)',
            borderTop: '5px solid #2A160D',
            boxShadow: '0 -12px 28px rgba(0, 0, 0, 0.45)',
          }}
        >
          {/* Warm polished wood top sheen highlight */}
          <div
            style={{
              position: 'absolute',
              top: 6,
              left: 0,
              right: 0,
              height: 16,
              background:
                'linear-gradient(90deg, rgba(255,220,170,0.08) 0%, rgba(255,225,180,0.34) 50%, rgba(255,220,170,0.08) 100%)',
            }}
          />
          {/* Subtle wood bevel seam */}
          <div
            style={{
              position: 'absolute',
              top: 68,
              left: 0,
              right: 0,
              height: 4,
              backgroundColor: 'rgba(15, 7, 3, 0.55)',
            }}
          />
        </div>
      </div>

      {/* Subtle cinema vignette */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background:
            'radial-gradient(ellipse at center, rgba(0,0,0,0) 60%, rgba(0,0,0,0.32) 100%)',
          pointerEvents: 'none',
          zIndex: 20,
        }}
      />

      <TitlePill text={timeline.title} />
      <TurnCaption turn={activeTurn} />

      <Audio
        src={staticFile(timeline.bgmFile)}
        volume={(f) => {
          const fadeIn = interpolate(f, [0, 15], [0, 1], {
            extrapolateRight: 'clamp',
          });
          const fadeOut = interpolate(
            f,
            [timeline.durationInFrames - 25, timeline.durationInFrames],
            [1, 0],
            {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}
          );
          return timeline.bgmVolume * fadeIn * fadeOut;
        }}
      />

      {timeline.turns.map((turn) => (
        <Sequence
          key={turn.id}
          from={turn.startFrame}
          durationInFrames={Math.max(
            1,
            Math.ceil(turn.audioDuration * fps) + 2
          )}
          layout="none"
        >
          <Audio src={staticFile(turn.audioFile)} volume={1.0} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
