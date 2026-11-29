#!/usr/bin/env node
/**
 * Automatically read shots from a Toonflow canvas JSON (FL2VA + Ref2VA),
 * trigger MiniMax H3 jobs through GPU Cloud Runner's REST API, and save MP4s into renders/.
 */

import fsp from 'node:fs/promises';
import path from 'node:path';

function parseArgs(argv) {
  const args = {
    runnerUrl: 'http://127.0.0.1:4173',
    workspace: '/Users/nguyenhuuhung/Documents/side-projects/Toonflow-app/data/workspaces/dramaBatCaHaiTay',
    canvas: '画布-FL2VA-8Shots.json',
    shots: [],
    duration: null,
    model: null,
    precision: 'auto',
    refSize: 'max',
    guideFirst: false,
    skipExisting: false,
    sshCommand: '',
  };
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === '--runner-url') args.runnerUrl = argv[++i];
    else if (token === '--workspace') args.workspace = argv[++i];
    else if (token === '--canvas') args.canvas = argv[++i];
    else if (token === '--shot') args.shots.push(...argv[++i].split(',').map((n) => Number(n.trim())).filter(Boolean));
    else if (token === '--duration') args.duration = Number(argv[++i]);
    else if (token === '--model') args.model = argv[++i];
    else if (token === '--precision') args.precision = argv[++i];
    else if (token === '--ref-size') args.refSize = argv[++i];
    else if (token === '--guide-first') args.guideFirst = true;
    else if (token === '--skip-existing') args.skipExisting = true;
    else if (token === '--ssh') args.sshCommand = argv[++i];
  }
  return args;
}

async function pollJob(runnerUrl, jobId) {
  let lastStage = '';
  while (true) {
    const res = await fetch(`${runnerUrl}/api/jobs/${encodeURIComponent(jobId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status} polling ${jobId}`);
    const { job } = await res.json();
    const stage = `${job.progress?.percent ?? 0}% · ${job.progress?.stage || job.status}`;
    if (stage !== lastStage) {
      lastStage = stage;
      console.log(`  [${jobId}] ${stage}`);
    }
    if (job.status === 'completed') return job;
    if (job.status === 'failed') throw new Error(job.error || `Job ${jobId} failed`);
    await new Promise((r) => setTimeout(r, 4000));
  }
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const runnerUrl = args.runnerUrl.replace(/\/+$/, '');
  const canvasPath = path.join(args.workspace, args.canvas);
  const canvas = JSON.parse(await fsp.readFile(canvasPath, 'utf8'));
  const nodesById = new Map((canvas.nodes || []).map((n) => [n.id, n]));
  const videoNodes = (canvas.nodes || []).filter((n) => n.type === 'remote-videoGenerationNode');
  const outDir = path.join(args.workspace, 'renders');
  await fsp.mkdir(outDir, { recursive: true });

  for (let index = 0; index < videoNodes.length; index += 1) {
    const shotNum = index + 1;
    if (args.shots.length && !args.shots.includes(shotNum)) continue;
    const dest = path.join(outDir, `shot${String(shotNum).padStart(2, '0')}.mp4`);
    if (args.skipExisting) {
      try {
        const stat = await fsp.stat(dest);
        if (stat.size > 0) {
          console.log(`\n>>> Skipping Shot ${String(shotNum).padStart(2, '0')} (already exists: ${dest})`);
          continue;
        }
      } catch {
        // File absent; render normally.
      }
    }

    const vNode = videoNodes[index];
    let modelId = args.model;
    if (!modelId && vNode.data?.model) {
      try {
        const parsed = JSON.parse(vNode.data.model);
        if (Array.isArray(parsed) && parsed[1]) modelId = parsed[1];
      } catch {
        // fallback below
      }
    }
    modelId = modelId || 'minimax-h3-fl2va-turbo';
    const isRef2va = modelId.includes('ref2va');
    const maxImages = isRef2va ? 9 : 2;
    const orderKeys = vNode.data?.referenceOrder?.in || [];
    const orderMap = new Map(orderKeys.map((key, idx) => [key, idx]));
    const incoming = (canvas.edges || [])
      .filter((e) => e.target === vNode.id)
      .sort((a, b) => {
        const keyA = encodeURIComponent(JSON.stringify([a.source, a.sourceHandle || 'image']));
        const keyB = encodeURIComponent(JSON.stringify([b.source, b.sourceHandle || 'image']));
        return (orderMap.get(keyA) ?? orderKeys.length) - (orderMap.get(keyB) ?? orderKeys.length);
      });
    const images = [];
    const audios = [];
    for (const edge of incoming) {
      const src = nodesById.get(edge.source);
      const imageOut = src?.data?.outputs?.image?.value;
      const audioOut = src?.data?.outputs?.audio?.value;
      if (imageOut?.url && images.length < maxImages) {
        const absPath = path.join(args.workspace, imageOut.url);
        const bytes = await fsp.readFile(absPath);
        images.push({
          type: 'base64',
          data: bytes.toString('base64'),
          mimeType: imageOut.mimeType || 'image/png',
          name: path.basename(absPath),
        });
      } else if (audioOut?.url && isRef2va && audios.length < 3) {
        const absPath = path.join(args.workspace, audioOut.url);
        const bytes = await fsp.readFile(absPath);
        audios.push({
          type: 'base64',
          data: bytes.toString('base64'),
          mimeType: audioOut.mimeType || 'audio/wav',
          name: path.basename(absPath),
        });
      }
    }

    const guideFirst = args.guideFirst || Boolean(vNode.data?.other?.guideFirst);
    const payload = {
      model: modelId,
      prompt: vNode.data?.prompt || '',
      duration: args.duration ?? vNode.data?.duration ?? 7,
      resolution: vNode.data?.resolution || '768p',
      ratio: vNode.data?.ratio || '9:16',
      precision: args.precision,
      ...(isRef2va
        ? {
          images,
          refSize: vNode.data?.other?.refSize || args.refSize,
          ...(audios.length ? { audios } : {}),
          ...(guideFirst ? { guideFirst: true } : {}),
        }
        : {
          ...(images[0] ? { firstFrame: images[0] } : {}),
          ...(images[1] ? { lastFrame: images[1] } : {}),
        }),
      ...(args.sshCommand ? { sshCommand: args.sshCommand } : {}),
    };
    console.log(`\n>>> Triggering Shot ${String(shotNum).padStart(2, '0')} (${payload.model}, ${payload.duration}s, ${images.length} img, ${audios.length} audio)...`);
    const createRes = await fetch(`${runnerUrl}/api/v1/video/generations`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const created = await createRes.json();
    if (!createRes.ok) throw new Error(created.error || `HTTP ${createRes.status}`);
    const completed = await pollJob(runnerUrl, created.id);
    if (!completed.videoUrl) throw new Error(`Shot ${shotNum} completed without MP4 output`);
    const downloadRes = await fetch(`${runnerUrl}${completed.videoUrl}`);
    if (!downloadRes.ok) throw new Error(`Failed downloading output: HTTP ${downloadRes.status}`);
    await fsp.writeFile(dest, Buffer.from(await downloadRes.arrayBuffer()));
    console.log(`✓ Saved ${dest}`);
  }
}

main().catch((err) => {
  console.error('Error:', err.message);
  process.exit(1);
});
