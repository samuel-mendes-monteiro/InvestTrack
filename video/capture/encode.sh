#!/usr/bin/env bash
# Turns the screencast frames (variable frame rate, one JPEG per screen change)
# into constant 30 fps H.264 videos for Remotion:
#   capture/.frames/<format>-<scene>/  ->  public/captures/<format>/<scene>.mp4
# See .claude/skills/ffmpeg-post-production/SKILL.md, section 4.
set -euo pipefail
cd "$(dirname "$0")/.."

for dir in capture/.frames/*/; do
  name=$(basename "$dir")          # e.g. landscape-rentabilidade
  format=${name%%-*}
  scene=${name#*-}
  out="public/captures/$format/$scene.mp4"
  # Even dimensions are required by yuv420p; the screencast may be off by one.
  ffmpeg -y -loglevel error -f concat -safe 0 -i "$dir/list.txt" \
    -vf "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2:flags=lanczos,format=yuv420p" \
    -c:v libx264 -preset slow -crf 16 -movflags +faststart -an "$out"
  echo "$out $(ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate -show_entries format=duration -of csv=p=0 "$out" | tr '\n' ' ')"
done
