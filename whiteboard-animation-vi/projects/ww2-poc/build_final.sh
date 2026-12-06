#!/bin/zsh
set -euo pipefail

WW2_ROOT="${0:A:h}"
ffmpeg -hide_banner -loglevel error -y \
  -i "$WW2_ROOT/renders/scene-01.mp4" \
  -i "$WW2_ROOT/renders/scene-02.mp4" \
  -i "$WW2_ROOT/renders/scene-03.mp4" \
  -i "$WW2_ROOT/renders/scene-04.mp4" \
  -i "$WW2_ROOT/narration-chatterbox.wav" \
  -loop 1 -framerate 24 -i "$WW2_ROOT/overlay-title.png" \
  -loop 1 -framerate 24 -i "$WW2_ROOT/overlay-scene-01.png" \
  -loop 1 -framerate 24 -i "$WW2_ROOT/overlay-scene-02.png" \
  -loop 1 -framerate 24 -i "$WW2_ROOT/overlay-scene-03.png" \
  -loop 1 -framerate 24 -i "$WW2_ROOT/overlay-scene-04.png" \
  -loop 1 -framerate 24 -i "$WW2_ROOT/overlay-outro.png" \
  -filter_complex "
    [0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0[base];
    [base][5:v]overlay=enable='between(t,0,3.8)'[v1];
    [v1][6:v]overlay=enable='between(t,4,14.7)'[v2];
    [v2][7:v]overlay=enable='between(t,15,29.7)'[v3];
    [v3][8:v]overlay=enable='between(t,30,44.7)'[v4];
    [v4][9:v]overlay=enable='between(t,45,54.7)'[v5];
    [v5][10:v]overlay=enable='between(t,55,60)'[video];
    [4:a]loudnorm=I=-16:LRA=7:TP=-1.5,afade=t=in:st=0:d=0.3,afade=t=out:st=51.4:d=1.2,adelay=2000,apad=pad_dur=60,atrim=0:60[audio]
  " \
  -map "[video]" -map "[audio]" \
  -c:v libx264 -preset fast -crf 22 -pix_fmt yuv420p -r 24 \
  -c:a aac -b:a 192k -movflags +faststart -t 60 \
  "$WW2_ROOT/ww2-why-it-began-poc.mp4"
