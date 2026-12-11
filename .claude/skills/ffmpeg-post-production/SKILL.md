---
name: ffmpeg-post-production
description: Use na pós-produção do vídeo promocional com FFmpeg — export H.264 de alta qualidade para web e redes sociais (libx264, yuv420p, crf 18, faststart), mixagem de trilha com fade-in/fade-out e loudness, ducking, sincronização de efeitos sonoros (whoosh, cliques), conversão das capturas do Playwright, versões 16:9/9:16/1:1, GIF e thumbnail.
---

# FFmpeg — pós-produção do promo

Entrada típica: master do Remotion (`video/out/promo-16x9.mov` ProRes ou `.mp4` sem áudio), trilha
(`video/public/audio/track.mp3`), SFX (`whoosh.wav`, `click.wav`) e `clicks.json` do `playwright-ui-capture`.
Saídas em `video/out/final/`.

## 0. Pré-requisito

```bash
which ffmpeg || brew install ffmpeg
ffprobe -v error -show_entries stream=codec_name,width,height,r_frame_rate,pix_fmt -show_entries format=duration -of compact video/out/promo-16x9.mov
```

Sempre rode `ffprobe` na entrada e na saída. Nunca assuma duração, fps ou resolução.

## 1. Preset master — web e redes (H.264)

```bash
ffmpeg -y -i in.mov \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p \
  -profile:v high -level:v 4.2 \
  -r 30 -g 60 -bf 2 \
  -color_primaries bt709 -color_trc bt709 -colorspace bt709 \
  -movflags +faststart \
  -c:a aac -b:a 192k -ar 48000 -ac 2 \
  out.mp4
```

Por quê:
- `crf 18`: visualmente sem perda; UI com texto fino sofre com CRF alto. `preset slow` = melhor compressão no mesmo CRF.
- `yuv420p`: obrigatório para Safari, iOS, Instagram, WhatsApp, LinkedIn. Sem isso o vídeo não toca em vários players.
- `-g 60` (keyframe a cada 2 s @30fps): seek rápido e boa reencodagem pelas redes.
- `+faststart`: moov atom no início, vídeo começa a tocar antes de baixar tudo.
- bt709 explícito evita a UI "lavada"/cores deslocadas.
- Para 4K ou 60 fps use `-level:v 5.1`.

### Variantes

| Destino | Resolução | Ajuste |
|---|---|---|
| Site (hero, autoplay) | 1920x1080 | `-crf 22 -an` (mudo, mais leve); também gerar WebM abaixo |
| YouTube / LinkedIn | 1920x1080 | master |
| Reels / TikTok / Shorts | 1080x1920 | master, render da composição vertical |
| Feed Instagram | 1080x1350 (4:5) ou 1080x1080 | render próprio ou crop (abaixo) |
| X/Twitter | 1920x1080 | master, ≤ 140 s, ≤ 512 MB |

WebM para a landing (`<video>` com fallback MP4):

```bash
ffmpeg -y -i in.mov -c:v libvpx-vp9 -crf 30 -b:v 0 -row-mt 1 -pix_fmt yuv420p -an out.webm
```

Crop 16:9 → 1:1 (centro) — só se não houver render próprio; preferir composição dedicada no Remotion:

```bash
ffmpeg -y -i out.mp4 -vf "crop=ih:ih,scale=1080:1080:flags=lanczos" -c:v libx264 -crf 18 -preset slow -pix_fmt yuv420p -c:a copy -movflags +faststart square.mp4
```

## 2. Trilha: fade-in/fade-out + loudness

Duração do vídeo `D` (do ffprobe). Fade-in 0.8 s, fade-out 2 s terminando no fim:

```bash
D=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 video.mp4)
FO=$(echo "$D - 2" | bc)
ffmpeg -y -i video.mp4 -i track.mp3 -filter_complex "
  [1:a]atrim=0:$D,asetpts=PTS-STARTPTS,
       afade=t=in:st=0:d=0.8,afade=t=out:st=$FO:d=2,
       loudnorm=I=-14:TP=-1.5:LRA=11[music]" \
  -map 0:v -map "[music]" -c:v copy -c:a aac -b:a 192k -ar 48000 -shortest -movflags +faststart out.mp4
```

- Alvo **-14 LUFS integrado, true peak -1.5 dBTP** (YouTube/Spotify/Instagram normalizam perto disso).
- Para precisão máxima, `loudnorm` em 2 passes: 1º com `print_format=json`, 2º com `measured_I/TP/LRA/thresh`.
- Começar a trilha num ponto forte: `-ss 12.5` antes do `-i track.mp3`.
- Música sem licença clara não entra. Peça a fonte/licença ao usuário.

## 3. SFX sincronizados (whoosh, cliques)

Converta frame → ms: `ms = frame / 30 * 1000`. Clique da captura: use o `ms` do `clicks.json` +
o offset da cena no vídeo final (do `timing.ts` do Remotion).

```bash
ffmpeg -y -i video.mp4 -i track.mp3 -i whoosh.wav -i click.wav -filter_complex "
  [1:a]afade=t=in:st=0:d=0.8,afade=t=out:st=$FO:d=2,volume=0.8[music];
  [2:a]adelay=2900|2900,volume=0.7[w1];
  [2:a]adelay=6400|6400,volume=0.7[w2];
  [3:a]adelay=4210|4210,volume=1.0[c1];
  [3:a]adelay=9830|9830,volume=1.0[c2];
  [music][w1][w2][c1][c2]amix=inputs=5:normalize=0:duration=first,
  loudnorm=I=-14:TP=-1.5:LRA=11[aout]" \
  -map 0:v -map "[aout]" -c:v copy -c:a aac -b:a 192k -ar 48000 -movflags +faststart out.mp4
```

Regras:
- `adelay=ms|ms` (um valor por canal; estéreo = dois). Ou `adelay=4210:all=1`.
- `amix ... normalize=0` — sem isso o amix divide o volume de todos pelo número de entradas.
- Reusar o mesmo input várias vezes: `[2:a]` pode ser referenciado várias vezes no filtergraph; se o FFmpeg reclamar, use `asplit=2[w1src][w2src]`.
- **Whoosh:** começa 3–5 frames (100–160 ms) **antes** do corte/transição; o pico deve cair no corte.
- **Clique:** exatamente no frame do `mouse.down` (o ouvido percebe ±1 frame de atraso).
- SFX 6–10 dB abaixo do pico da música, exceto o clique principal da cena.
- Muitos SFX: gere o filtergraph a partir de um JSON com um script Node em `video/scripts/mix.mjs`, nunca à mão.

### Ducking (música abaixa sob voz/SFX)

```bash
[sfxbus]asplit=2[sfx][sc];
[music][sc]sidechaincompress=threshold=0.05:ratio=6:attack=5:release=250[ducked];
[ducked][sfx]amix=inputs=2:normalize=0[aout]
```

## 4. Converter capturas do Playwright

`recordVideo` (.webm, taxa variável) → MP4 30 fps constante:

```bash
ffmpeg -y -i capture.webm -vf "fps=30,scale=1920:1080:flags=lanczos" -c:v libx264 -crf 16 -preset slow -pix_fmt yuv420p -an capture.mp4
```

Frames JPEG do CDP screencast → vídeo:

```bash
# taxa fixa (simples): assume frames uniformes
ffmpeg -y -framerate 30 -i frames/%05d.jpg -c:v libx264 -crf 16 -preset slow -pix_fmt yuv420p capture.mp4
# taxa variável real: gere frames/list.txt com "file 'NNNNN.jpg'\nduration <s>" a partir dos timestamps
ffmpeg -y -f concat -safe 0 -i frames/list.txt -vf "fps=30,format=yuv420p" -c:v libx264 -crf 16 -preset slow capture.mp4
```

Cortar trecho sem reencodar (corte no keyframe) vs. preciso (reencoda):

```bash
ffmpeg -y -ss 2.0 -i in.mp4 -t 3.5 -c copy cut-fast.mp4
ffmpeg -y -i in.mp4 -ss 2.0 -t 3.5 -c:v libx264 -crf 16 -pix_fmt yuv420p cut-exact.mp4
```

## 5. Extras

Thumbnail / poster do `<video>`:

```bash
ffmpeg -y -ss 00:00:01.5 -i out.mp4 -frames:v 1 -q:v 2 poster.jpg
```

GIF de alta qualidade (paleta em 2 passes):

```bash
ffmpeg -y -ss 3 -t 4 -i out.mp4 -vf "fps=15,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4" out.gif
```

Legendas queimadas (SRT) — preferir legendas no Remotion (`remotion-captions`); fallback:

```bash
ffmpeg -y -i out.mp4 -vf "subtitles=promo.srt:force_style='FontName=Inter,FontSize=22,PrimaryColour=&H00EDEDED,OutlineColour=&H00000000,Outline=2'" -c:a copy -c:v libx264 -crf 18 -pix_fmt yuv420p subbed.mp4
```

Checar loudness final:

```bash
ffmpeg -i out.mp4 -af loudnorm=print_format=summary -f null - 2>&1 | tail -12
```

## 6. Checklist de entrega

- [ ] `ffprobe`: `h264`, `yuv420p`, 30 fps, resolução certa, áudio `aac` 48 kHz estéreo.
- [ ] `moov` no início (`ffprobe -v trace out.mp4 2>&1 | grep -m1 -o 'type:.moov.\|type:.mdat.'` mostra moov primeiro).
- [ ] Loudness ≈ -14 LUFS, true peak ≤ -1 dBTP.
- [ ] Fade-in e fade-out audíveis; música termina junto com o CTA, sem corte seco.
- [ ] SFX alinhados (conferir 2–3 pontos em player frame a frame).
- [ ] Toca no Safari/QuickTime e no celular.
- [ ] Tamanho: 30–45 s 1080p ≈ 15–40 MB com CRF 18. Muito acima: conferir bitrate/grão.
