import path from 'node:path';
import { launchHeadlessBrowser } from '../explainer-video/core/render/browser.mjs';
import { startStaticServer } from '../explainer-video/core/render/server.mjs';

const video = path.resolve(process.argv[2]);
const server = await startStaticServer({ extraMount: path.dirname(video) });
try {
  const browser = await launchHeadlessBrowser();
  try {
    const page = await browser.newPage();
    await page.route('**/playback-check.html', route => route.fulfill({
      contentType: 'text/html', body: '<!doctype html><title>Local playback check</title>',
    }));
    await page.goto(server.baseUrl + '/playback-check.html');
    const result = await page.evaluate(async url => {
      const video = document.createElement('video');
      document.body.append(video);
      video.muted = true;
      video.src = url;
      const sample = document.createElement('canvas');
      sample.width = 64;
      sample.height = 36;
      const context = sample.getContext('2d', { willReadFrequently: true });
      const renderTimes = [];
      const changes = [];
      let previous;
      const stops = [];
      for (const event of ['waiting', 'stalled']) {
        video.addEventListener(event, () => stops.push([event, video.currentTime]));
      }
      const ended = new Promise((resolve, reject) => {
        video.addEventListener('ended', resolve, { once: true });
        video.addEventListener('error', () => reject(new Error(video.error?.message || 'Media error')), { once: true });
        setTimeout(() => reject(new Error('Playback failed to reach the end within 45 seconds')), 45000);
      });
      const onFrame = (_, { mediaTime }) => {
        context.drawImage(video, 0, 0, sample.width, sample.height);
        const rgba = context.getImageData(0, 0, sample.width, sample.height).data;
        let diff = 0;
        let sum = 0;
        for (let i = 0; i < rgba.length; i += 4) {
          sum += rgba[i] + rgba[i + 1] + rgba[i + 2];
          if (previous) diff += Math.abs(rgba[i] - previous[i]) + Math.abs(rgba[i + 1] - previous[i + 1]) + Math.abs(rgba[i + 2] - previous[i + 2]);
        }
        if (previous) changes.push({ t: mediaTime, delta: diff / (rgba.length * .75) });
        renderTimes.push({ t: mediaTime, luma: sum / (rgba.length * .75) });
        previous = rgba;
        if (!video.ended) video.requestVideoFrameCallback(onFrame);
      };
      video.requestVideoFrameCallback(onFrame);
      await video.play();
      await ended;
      const quality = video.getVideoPlaybackQuality();
      return {
        reachedEnd: video.ended,
        duration: video.duration,
        presentedSamples: renderTimes.length,
        decodedFrames: quality.totalVideoFrames,
        droppedFrames: quality.droppedVideoFrames,
        startsAt: renderTimes.at(0)?.t,
        finalPresentedTime: renderTimes.at(-1)?.t,
        minimumMeanRgb: Math.min(...renderTimes.map(frame => frame.luma)),
        largestChanges: changes.sort((a, b) => b.delta - a.delta).slice(0, 7),
        stallsAfterStart: stops.filter(([, t]) => t > .01),
      };
    }, `${server.baseUrl}/external/${encodeURIComponent(path.basename(video))}`);
    console.log(JSON.stringify(result, null, 2));
    if (!result.reachedEnd || result.presentedSamples < 750 || result.minimumMeanRgb < 15) {
      process.exitCode = 1;
    }
  } finally {
    await browser.close();
  }
} finally {
  await server.close();
}
