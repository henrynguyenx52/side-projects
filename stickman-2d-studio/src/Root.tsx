import React from 'react';
import {Composition} from 'remotion';
import timelineJson from './data/timeline.json';
import {StickmanBarDemo} from './compositions/StickmanBarDemo';
import {AnimeSvgDemo} from './compositions/AnimeSvgDemo';
import {AnimePngTuberDemo} from './compositions/AnimePngTuberDemo';
import type {TimelineData} from './types';

const timeline = timelineJson as TimelineData;

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="StickmanBarDemo"
        component={StickmanBarDemo}
        durationInFrames={timeline.durationInFrames}
        fps={timeline.fps}
        width={timeline.width}
        height={timeline.height}
        defaultProps={{timeline}}
      />
      <Composition
        id="AnimeSvgDemo"
        component={AnimeSvgDemo}
        durationInFrames={timeline.durationInFrames}
        fps={timeline.fps}
        width={timeline.width}
        height={timeline.height}
        defaultProps={{
          timeline,
          bgOverride: 'assets/anime/anime-bar-bg.jpg',
        }}
      />
      <Composition
        id="AnimePngTuberDemo"
        component={AnimePngTuberDemo}
        durationInFrames={timeline.durationInFrames}
        fps={timeline.fps}
        width={timeline.width}
        height={timeline.height}
        defaultProps={{timeline}}
      />
    </>
  );
};
