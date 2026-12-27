export type SpeakerSide = 'left' | 'right';
export type CameraShot = 'wide' | 'left' | 'right';

export type ArmPose =
  | 'rest_lap'
  | 'crossed'
  | 'point'
  | 'explain'
  | 'shrug'
  | 'chin_think';

export type Emotion =
  | 'neutral'
  | 'annoyed'
  | 'shocked'
  | 'angry'
  | 'smug'
  | 'squint';

export type MouthShape = 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G' | 'H' | 'X';

export interface MouthCue {
  start: number;
  end: number;
  value: MouthShape;
}

export interface WordTiming {
  word: string;
  start: number;
  end: number;
  startFrame: number;
  endFrame: number;
}

export interface SpeakerConfig {
  id: SpeakerSide;
  name: string;
  voice: string;
  glasses: boolean;
  tieColor?: string;
}

export interface TimelineTurn {
  id: string;
  speaker: SpeakerSide;
  voice: string;
  text: string;
  camera: CameraShot;
  speakerPose: ArmPose;
  speakerEmotion: Emotion;
  listenerPose: ArmPose;
  listenerEmotion: Emotion;
  audioFile: string;
  audioDuration: number;
  startSec: number;
  endSec: number;
  startFrame: number;
  endFrame: number;
  mouthCues: MouthCue[];
  words: WordTiming[];
}

export interface TimelineData {
  title: string;
  width: number;
  height: number;
  fps: number;
  durationSec: number;
  durationInFrames: number;
  speed: number;
  bgFile: string;
  bgmFile: string;
  bgmVolume: number;
  model: string;
  rhubarbVersion: string;
  speakers: Record<SpeakerSide, SpeakerConfig>;
  turns: TimelineTurn[];
}
