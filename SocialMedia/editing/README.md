# Editing tools

One local tool, `make_short.py`. It turns a long talk into vertical 9:16 shorts (1080x1920, 30 fps, H.264/AAC) in the OpusClip/vidyo.ai style: face-tracked crop, silence trimmed, jump-cut zooms and punch-ins, bold uppercase captions with the spoken word highlighted. By default nothing else is drawn on the video (no hook title, no credit line, no watermark). No web app, no Docker, no API keys. Claude picks and scores the clips in the session.

## Requirements

- `yt-dlp` (installed at `~/bin/yt-dlp`; update with `yt-dlp -U`)
- `ffmpeg` with libass and freetype (Homebrew build has both)
- `uv` (Homebrew)
- Apple Silicon Mac (transcription uses mlx-whisper)

One-time setup, from `editing/` (the venv, about 1.2 GB, is gitignored):

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python mlx-whisper opencv-python-headless numpy
```

`fonts/` holds Montserrat Black (captions, hook, credit) and Poppins ExtraBold, both SIL OFL. `models/` holds OpenCV's YuNet face detector (Apache 2.0, from opencv_zoo, 230 KB). Re-download it if missing:

```bash
curl -L -o models/face_detection_yunet_2023mar.onnx https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
```

## 1. Download a source

Check the rights first (see "Rights" below), then:

```bash
cd architects/<architect>/source
yt-dlp -f "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]" --merge-output-format mp4 \
  --write-info-json -o "<VIDEO_ID>.%(ext)s" "https://www.youtube.com/watch?v=<VIDEO_ID>"
```

## 2. Transcribe (local Whisper, word timestamps)

```bash
cd editing
.venv/bin/python make_short.py transcribe ../architects/<architect>/source/<VIDEO_ID>.mp4
```

Writes `<VIDEO_ID>.transcript.json` (every word with start/end) and `<VIDEO_ID>.transcript.txt` (one sentence per line with timestamps) next to the source. A 15 minute talk takes a few minutes; the first run downloads the Whisper model (large-v3-turbo, ~1.6 GB, cached in `~/.cache/huggingface`).

## 3. Pick and score the clips (Claude does this)

Ask Claude in a session: "read `architects/<architect>/source/<VIDEO_ID>.transcript.txt`, score the best moments and write `architects/<architect>/clips.json`". `.venv/bin/python make_short.py read <video>` prints the same text.

How Claude picks:

- Find 5 to 8 candidate moments of 20 to 60 seconds. Each makes one point, needs no earlier context, ends on a full stop.
- The first sentence is the hook and must land in the first 2 seconds: start on the strong line itself, not on "and", "so", "you know" lead-ins.
- Score each 0 to 10 on **hook** (do the first 2 s stop the scroll), **engagement** (does it hold to the end), **value** (does an architect or student learn or feel something) and **shareability** (would someone send it to a friend). Store them in `scores`. Render the top 3 to 5 (`--top 5` renders by average score).
- Use the times in the `.txt` (seconds). Start 0.1 to 0.3 s before the first word, end a little after the last.

`clips.json` (paths are relative to the file):

```json
{
  "source": "source/GRfudKFLAmI.mp4",
  "credit": "Renzo Piano at TED",
  "out_dir": "shorts",
  "prefix": "",
  "style": {"captions": "highlight", "zoom": true},
  "clips": [
    {
      "id": "poet-humanist-builder",
      "start": 44.45,
      "end": 79.85,
      "hook": "An architect's day: poet, humanist, builder",
      "caption": "Post text for Reels/Shorts/TikTok, with hashtags.",
      "punch_words": ["poet", "humanist", "builder"],
      "scores": {"hook": 9, "engagement": 8, "value": 8, "shareability": 9}
    }
  ]
}
```

- `hook`: the post title (use it as the first line of the post). Only drawn on the video when `show_hook` is on.
- `caption`: the post text, saved as `<id>.txt` next to the mp4. Put the speaker credit here for CC BY sources.
- `punch_words` (optional): words to punch in on. Without it the tool picks the longest word of a sentence, at most one push every 8 s.
- `layout` (optional): `auto` (default), `face` or `blur` to force one.
- `style` can be set for the whole file or per clip:

| Key | Default | Options |
|---|---|---|
| `captions` | `highlight` | `highlight` (spoken word coloured), `pop` (spoken word coloured and pops in at 116%) |
| `trim_silence` | `false` | cut pauses longer than 0.55 s down to ~0.2 s (off by default: the cuts sounded like jumps) |
| `zoom` | `true` | hard 1.0x/1.08x zoom cuts every 3.5 to 7 s plus eased punch-ins to 1.12x (face shots only) |
| `show_hook` | `false` | hook title in an orange box for the first 2.8 s, placed above or below the face |
| `show_credit` | `false` | small credit line at the bottom |
| `progress` | `false` | thin orange progress bar at the top |
| `music` | none | a file name in `songs/` (or a path). Looped if shorter than the clip, faded in over 0.25 s and out over the last 2 s, constant level in between (no ducking) |
| `music_start` | auto | seconds into the song to start from. Auto skips a quiet intro: the song starts where it first holds its normal loudness for 2 s |
| `music_lufs` | `-26` | song loudness, set with one fixed gain per track; the voice is -14, so the song sits 12 dB under it the whole time |
| `template` | `clean` | `clean`, `bar` (dark top bar with the hook, video below it), `edge` (thin orange border) |

## 4. Render

```bash
.venv/bin/python make_short.py render ../architects/<architect>/clips.json            # all clips
.venv/bin/python make_short.py render ../architects/<architect>/clips.json --top 5    # best 5 by score
.venv/bin/python make_short.py render ../architects/<architect>/clips.json --only poet-humanist-builder
```

Writes `architects/<architect>/shorts/<prefix><id>.mp4` (+ `.txt`). `--keep-ass` keeps the caption file for hand edits. A 35 s clip renders in about 15 s on an M-series Mac. How it works:

- Shots are found by colour-histogram cuts. Per shot, the largest face (YuNet, sampled at 8 fps) decides the layout: face in at least 35% of samples gives a 9:16 crop centred on the speaker, otherwise the whole frame sits on a blurred, darkened copy of itself (slides, wide stage shots).
- The crop holds still and only eases to a new position when the face moves more than 7% of the frame width, like a camera operator, so it never jitters.
- Silence trimming cuts the video and audio together (10 ms audio fades at each cut). Zoom changes land on those cuts and on sentence starts, so the frame never sits still for long.
- Captions: ASS subtitles burned in by libass. Montserrat Black, uppercase, 2 to 3 words per chunk (new chunk at pauses and punctuation), 2 lines when long, thick black outline and shadow, white text with the spoken word in yellow #FAF916 (both sampled from the vidyo.ai reference; change `HIGHLIGHT` for ArchGee orange). Audio is loudness-normalised to -14 LUFS.

Tune the look in the constants at the top of `make_short.py` (`CAP_SIZE`, `CAP_Y`, `HIGHLIGHT`, zoom and silence values) and the `Style:` lines in `build_ass`.

Music: set `"style": {"music": "track.mp3"}` per clip (or for the whole file). Only use tracks that are listed in `songs/LICENCES.md` with "Business use OK" = yes. The render prints a warning for any other track: fine for a local test, not for posting.

## Credits

`make_short.py` borrows ideas (per-shot layout, smoothed face track, blurred fallback, punch-in envelope) from OpenShorts (MIT, https://github.com/mutonby/openshorts). No code from SupoClip is used. Neither repo is kept here any more.

## Rights (read before downloading anything)

- Record every source in `architects/<architect>/SOURCES.md`: URL, title, channel, licence and the date you checked.
- On YouTube, open the description and expand "License". "Creative Commons Attribution licence (reuse allowed)" (CC BY) is the only YouTube licence that allows re-editing for a brand. Credit the creator. "Standard YouTube Licence" means you need the owner's permission.
- In YouTube search, use Filters > Features > Creative Commons to find CC BY talks.
- TED, TEDx, Louisiana Channel, Dezeen, the AA School and university lecture channels are not cleared by default. TED forbids clips and brand use outright (CC BY-NC-ND).
- Cleaner routes: ask the architect's office or the host institution for permission (a short email often works), or use CC BY sources.
- YouTube's terms do not allow downloading except where YouTube offers it. Keep downloads local and only for sources we are cleared to use.
- Mark a short `cleared` in `schedule.md` only once there is a written basis for it, and record that basis in SOURCES.md.
