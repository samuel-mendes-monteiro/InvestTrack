#!/usr/bin/env bash
# Final exports from the ProRes masters (npm run render:master).
# Usage: scripts/export.sh [track.mp3]
#   Social MP4s get sound: the licensed track if one is given (fade in 0.8 s,
#   fade out 2 s), else the synthesized mix from scripts/audio.ts
#   (out/audio/promo-<format>.wav, already faded). Both normalized to -14 LUFS,
#   true peak -1.5 dBTP, in two loudnorm passes. Site files stay silent.
set -euo pipefail
cd "$(dirname "$0")/.."

TRACK="${1:-}"
OUT=out/final
mkdir -p "$OUT"

# H.264 for web and social: yuv420p (Safari, iOS, Instagram), keyframe every
# 2 s, bt709 tags so the dark UI isn't washed out, moov atom first.
H264=(-c:v libx264 -preset slow -pix_fmt yuv420p -profile:v high -level:v 4.2
      -r 30 -g 60 -bf 2 -color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709
      -movflags +faststart)
SCALE="scale=out_range=tv:out_color_matrix=bt709:flags=lanczos"

for pair in "PromoLandscape:16x9" "PromoVertical:9x16"; do
  comp=${pair%%:*}; tag=${pair##*:}
  comp_fmt=$([[ $comp == PromoLandscape ]] && echo landscape || echo vertical)
  in=out/master-$comp.mov
  [[ -f $in ]] || { echo "missing $in: run npm run render:master" >&2; exit 1; }

  # Social (YouTube, LinkedIn, Reels, TikTok): CRF 18.
  ffmpeg -loglevel error -y -i "$in" -vf "$SCALE" "${H264[@]}" -crf 18 -an "$OUT/silent.mp4"

  # Poster: a frame from the hook with the product already on screen.
  ffmpeg -loglevel error -y -ss 2.2 -i "$in" -frames:v 1 -q:v 2 "$OUT/poster-$tag.jpg"

  D=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$OUT/silent.mp4")
  if [[ -n $TRACK ]]; then
    AUDIO=$TRACK
    PRE="atrim=0:$D,asetpts=PTS-STARTPTS,afade=t=in:st=0:d=0.8,afade=t=out:st=$(echo "$D - 2" | bc):d=2,"
  else
    AUDIO=out/audio/promo-$comp_fmt.wav
    [[ -f $AUDIO ]] || { echo "missing $AUDIO: run npm run audio" >&2; exit 1; }
    PRE="atrim=0:$D,asetpts=PTS-STARTPTS,"
  fi
  # Pass 1 measures, pass 2 applies a linear gain (no pumping).
  M=$(ffmpeg -hide_banner -i "$AUDIO" -af "${PRE}loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json" -f null - 2>&1 | sed -n '/^{/,/^}/p')
  get() { python3 -c "import json,sys;print(json.loads(sys.argv[1])['$1'])" "$M"; }
  LN="loudnorm=I=-14:TP=-1.5:LRA=11:linear=true:measured_I=$(get input_i):measured_TP=$(get input_tp):measured_LRA=$(get input_lra):measured_thresh=$(get input_thresh):offset=$(get target_offset)"
  ffmpeg -loglevel error -y -i "$OUT/silent.mp4" -i "$AUDIO" -filter_complex "[1:a]${PRE}${LN},aresample=48000[a]" \
    -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 192k -ar 48000 -ac 2 -shortest -movflags +faststart "$OUT/promo-$tag.mp4"
  rm "$OUT/silent.mp4"
done

# Site hero (autoplay, muted, landscape only): lighter MP4 + VP9 WebM.
ffmpeg -loglevel error -y -i out/master-PromoLandscape.mov -vf "$SCALE" "${H264[@]}" -crf 22 -an "$OUT/promo-site.mp4"
ffmpeg -loglevel error -y -i out/master-PromoLandscape.mov -vf "$SCALE" -c:v libvpx-vp9 -crf 32 -b:v 0 -row-mt 1 \
  -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -an "$OUT/promo-site.webm"

for f in "$OUT"/*.mp4 "$OUT"/*.webm; do
  printf '%-32s %s  %s\n' "$(basename "$f")" \
    "$(ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height,pix_fmt,r_frame_rate -of csv=p=0 "$f")" \
    "$(du -h "$f" | cut -f1)"
done
