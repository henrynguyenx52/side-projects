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
import {Stickman} from '../components/Stickman';
import {TitlePill, TurnCaption} from '../components/Captions';
import type {
  ArmPose,
  CameraShot,
  Emotion,
  MouthShape,
  TimelineData,
  TimelineTurn,
} from '../types';

/**
 * Calibrated anchors for public/assets/bar-bg.png (1080x1920).
 * Will be verified against exact pixel measurements before final render.
 */
export const STAGE_ANCHORS = {
  leftStoolX: 268,
  rightStoolX: 810,
  stoolSeatY: 1276,
  characterScale: 0.96,
};

interface CameraPreset {
  scale: number;
  cx: number;
  cy: number;
}

const CAMERA_PRESETS: Record<CameraShot, CameraPreset> = {
  wide: {scale: 1.0, cx: 540, cy: 960},
  left: {scale: 1.54, cx: 300, cy: 990},
  right: {scale: 1.54, cx: 780, cy: 990},
};

function getTurnAtFrame(turns: TimelineTurn[], frame: number): {
  activeTurn: TimelineTurn | null;
  stateTurn: TimelineTurn | null;
  stateTurnIndex: number;
  prevStateTurn: TimelineTurn | null;
} {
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
  return {activeTurn, stateTurn, stateTurnIndex, prevStateTurn};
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
    if (localSec >= cue.start && localSec < cue.end) {
      return cue.value;
    }
  }
  return 'X';
}

export const StickmanBarDemo: React.FC<{timeline: TimelineData}> = ({
  timeline,
}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();

  const {activeTurn, stateTurn, prevStateTurn} = getTurnAtFrame(
    timeline.turns,
    frame
  );

  // Smooth spring virtual camera transitions between wide / left / right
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

  // Subtle ambient slow micro-push while holding a shot so it feels alive
  const holdFrames = Math.max(0, frame - shotStartFrame);
  const microZoom = 1 + Math.sin(holdFrames * 0.018) * 0.008;
  const finalScale = camScale * microZoom;

  // Compute CSS translate to center (camCx, camCy) in the 1080x1920 viewport
  const rawTx = width / 2 - camCx * finalScale;
  const rawTy = height / 2 - camCy * finalScale;

  // Clamp translation so background edges NEVER reveal blank space!
  const minTx = width - width * finalScale;
  const minTy = height - height * finalScale;
  const tx = Math.min(0, Math.max(minTx, rawTx));
  const ty = Math.min(0, Math.max(minTy, rawTy));

  // Derive per-character poses, emotions, and lip-sync visemes
  let leftPose: ArmPose = 'crossed';
  let rightPose: ArmPose = 'rest_lap';
  let leftEmotion: Emotion = 'neutral';
  let rightEmotion: Emotion = 'neutral';

  if (stateTurn) {
    if (stateTurn.speaker === 'left') {
      leftPose = stateTurn.speakerPose;
      leftEmotion = stateTurn.speakerEmotion;
      rightPose = stateTurn.listenerPose;
      rightEmotion = stateTurn.listenerEmotion;
    } else {
      rightPose = stateTurn.speakerPose;
      rightEmotion = stateTurn.speakerEmotion;
      leftPose = stateTurn.listenerPose;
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

  // Gentle vignette overlay for cinema polish
  return (
    <AbsoluteFill style={{backgroundColor: '#111111', overflow: 'hidden'}}>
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
        {/* 2D Cartoon Bar Background */}
        <Img
          src={staticFile(timeline.bgFile)}
          style={{
            width,
            height,
            position: 'absolute',
            top: 0,
            left: 0,
            objectFit: 'cover',
          }}
        />

        {/* Shared SVG Stickman Layer */}
        <svg
          width={width}
          height={height}
          viewBox={`0 0 ${width} ${height}`}
          style={{
            position: 'absolute',
            top: 0,
            left: 0,
            overflow: 'visible',
          }}
        >
          {/* Left Character (no glasses, skeptical friend) */}
          <Stickman
            x={STAGE_ANCHORS.leftStoolX}
            seatY={STAGE_ANCHORS.stoolSeatY}
            side="left"
            scale={STAGE_ANCHORS.characterScale}
            pose={leftPose}
            poseStartFrame={shotStartFrame}
            emotion={leftEmotion}
            mouthShape={leftMouth}
            isSpeaking={leftSpeaking}
            glasses={timeline.speakers.left.glasses}
            tieColor={timeline.speakers.left.tieColor}
            seed={1}
          />

          {/* Right Character (glasses, animated speaker) */}
          <Stickman
            x={STAGE_ANCHORS.rightStoolX}
            seatY={STAGE_ANCHORS.stoolSeatY}
            side="right"
            scale={STAGE_ANCHORS.characterScale}
            pose={rightPose}
            poseStartFrame={shotStartFrame}
            emotion={rightEmotion}
            mouthShape={rightMouth}
            isSpeaking={rightSpeaking}
            glasses={timeline.speakers.right.glasses}
            tieColor={timeline.speakers.right.tieColor}
            seed={2.4}
          />
        </svg>
      </div>

      {/* Subtle warm edge vignette */}
      <div
        style={{
          position: 'absolute',
          inset: 0,
          background:
            'radial-gradient(ellipse at center, rgba(0,0,0,0) 64%, rgba(0,0,0,0.22) 100%)',
          pointerEvents: 'none',
          zIndex: 20,
        }}
      />

      {/* Top White Rounded Title Pill */}
      <TitlePill text={timeline.title} />

      {/* Synced Bottom Word-by-Word Captions */}
      <TurnCaption turn={activeTurn} />

      {/* Soft Ambient Bar Pad Bed */}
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

      {/* Per-turn Synthesized Dialogue Tracks */}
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
