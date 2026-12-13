#!/usr/bin/env python3
"""ArchGee shorts tool: long talk video -> vertical 9:16 shorts.

Three steps, no paid APIs, no web app, no Docker:

  1. transcribe  local Whisper (mlx-whisper on Apple Silicon) with word timestamps
                 -> <source>.transcript.json and a readable <source>.transcript.txt
  2. (Claude)    reads the .transcript.txt, scores candidate moments and writes
                 clips.json (start, end, hook, caption, scores)
  3. render      face-tracked 9:16 crop (blurred-background layout when there is no
                 face, e.g. slides or wide shots), silence trimming, jump-cut zooms
                 and punch-ins, word-highlighted captions (ASS via libass), hook title
                 placed clear of the face, optional frame template and progress bar.
                 1080x1920, 30 fps, H.264/AAC.

Run with the venv in this folder:  .venv/bin/python make_short.py <step> ...
See README.md for the full flow.

Ideas (per-shot layout choice, smoothed face trajectory, blurred fallback, punch-in
envelope: fast in, hold, slow out) follow OpenShorts (MIT,
https://github.com/mutonby/openshorts, Copyright (c) its authors); the code here is new.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONTS_DIR = HERE / "fonts"
YUNET = HERE / "models" / "face_detection_yunet_2023mar.onnx"
SONGS_DIR = HERE.parent / "songs"
MUSIC_LUFS = -26         # song loudness under the voice (voice is -14); one fixed gain, no ducking
WHISPER_MODEL = "mlx-community/whisper-large-v3-turbo"

OUT_W, OUT_H, OUT_FPS = 1080, 1920, 30
ORANGE = "&H002892FF"  # #FF9228 in ASS (AABBGGRR)
WHITE = "&H00FFFFFF"
DARK = "&H002B221E"    # #1E222B
HIGHLIGHT = "&H0016F9FA"  # #FAF916, the spoken-word yellow sampled from the vidyo.ai reference

CAP_FONT = "Montserrat Black"
CAP_SIZE = 134
CAP_Y = 1300           # caption anchor (centre), lower-middle like OpusClip/vidyo
HOOK_SECONDS = 2.8
BAR_H = 310           # height of the "bar" template strip (incl. 10 px orange rule)

# silence trimming: gaps between words longer than this are cut down
GAP_MAX = 0.55
GAP_PAD_BEFORE = 0.12  # keep this much air after the last word
GAP_PAD_AFTER = 0.10   # and before the next word

# zooms (face shots only)
JUMP_ZOOM = 1.08       # alternate 1.0 / 1.08 on hard cuts, like a two-camera edit
JUMP_MIN_GAP = 3.5     # seconds between zoom changes
JUMP_MAX_GAP = 7.0     # force a change at the next sentence/word after this long
PUNCH_ZOOM = 1.12      # punch-in peak
PUNCH_MAX = 1.15       # total zoom cap (keeps the head in frame on 1080p sources)
PUNCH_RISE, PUNCH_HOLD, PUNCH_FALL = 0.22, 1.2, 0.55
PUNCH_MIN_GAP = 8.0

# Default look = the reference: captions only, no extra text on screen.
# show_hook / show_credit / progress / template are opt-in.
DEFAULT_STYLE = {"template": "clean", "captions": "highlight", "progress": False,
                 "show_hook": False, "show_credit": False, "trim_silence": False, "zoom": True}


# --------------------------------------------------------------------------- utils

def probe(video):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", str(video)],
        check=True, capture_output=True, text=True).stdout
    s = json.loads(out)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(num) / float(den)


def to_seconds(ts):
    if isinstance(ts, (int, float)):
        return float(ts)
    parts = [float(p) for p in str(ts).replace(",", ".").split(":")]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    h, m, s = parts
    return h * 3600 + m * 60 + s


def clock(sec):
    m, s = divmod(sec, 60)
    return f"{int(m):02d}:{s:04.1f}"


def ass_time(sec):
    cs = int(round(max(sec, 0) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def ass_text(t):
    return re.sub(r"[{}\\]", "", t)


def transcript_paths(video):
    video = Path(video)
    return video.with_suffix(".transcript.json"), video.with_suffix(".transcript.txt")


def ends_sentence(w):
    return bool(re.search(r"[.!?]$", w))


# ---------------------------------------------------------------------- transcribe

def cmd_transcribe(args):
    import mlx_whisper

    video = Path(args.video).resolve()
    jpath, _ = transcript_paths(video)
    print(f"transcribing {video.name} with {args.model} (first run downloads the model)...")
    res = mlx_whisper.transcribe(str(video), path_or_hf_repo=args.model,
                                 word_timestamps=True, language=args.language,
                                 condition_on_previous_text=False, verbose=False)
    segments, words = [], []
    for seg in res["segments"]:
        segments.append({"start": round(seg["start"], 3), "end": round(seg["end"], 3),
                         "text": seg["text"].strip()})
        for w in seg.get("words", []):
            text = w["word"].strip()
            if text:
                words.append({"w": text, "start": round(w["start"], 3), "end": round(w["end"], 3)})
    data = {"source": video.name, "model": args.model, "language": res.get("language"),
            "segments": segments, "words": words}
    jpath.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {jpath} ({len(words)} words)")
    write_readable(jpath)


def write_readable(jpath):
    """Sentence-per-line transcript with timestamps, for Claude to pick clips from."""
    data = json.loads(Path(jpath).read_text(encoding="utf-8"))
    lines, cur = [], []

    def flush():
        lines.append(f"[{clock(cur[0]['start'])} {cur[0]['start']:.2f}-{cur[-1]['end']:.2f}] "
                     + " ".join(x["w"] for x in cur))

    for w in data["words"]:
        cur.append(w)
        if ends_sentence(w["w"]) or len(cur) >= 40:
            flush()
            cur = []
    if cur:
        flush()
    tpath = Path(jpath).with_suffix(".txt")
    tpath.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {tpath} ({len(lines)} sentences)")


def cmd_read(args):
    jpath, tpath = transcript_paths(args.video)
    write_readable(jpath)
    print(tpath.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ frame streams

def frame_reader(video, start, end, w, h, scale_w=None, fps=None):
    """Yield BGR frames decoded by ffmpeg (accurate seek)."""
    import numpy as np

    vf = []
    if fps:
        vf.append(f"fps={fps}")
    if scale_w:
        sh = int(round(h * scale_w / w / 2) * 2)
        vf.append(f"scale={scale_w}:{sh}")
        w, h = scale_w, sh
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(video)]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size = w * h * 3
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.wait()


# ------------------------------------------------------------------- face analysis

ANALYSIS_FPS = 8
ANALYSIS_W = 640


def analyse(video, start, end, src_w, src_h):
    """Shots as [t0, t1, mode, hits], hits = [(t, cx, top, height)] as frame fractions."""
    import cv2

    if not YUNET.exists():
        sys.exit(f"face model missing: {YUNET} (see README, setup)")
    det = cv2.FaceDetectorYN.create(str(YUNET), "", (ANALYSIS_W, 0), 0.7, 0.3, 50)

    samples, prev_hist, cuts = [], None, [0.0]
    for i, fr in enumerate(frame_reader(video, start, end, src_w, src_h, ANALYSIS_W, ANALYSIS_FPS)):
        t = i / ANALYSIS_FPS
        hsv = cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [32, 32], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        if prev_hist is not None and cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL) < 0.55:
            cuts.append(t)
        prev_hist = hist

        fh, fw = fr.shape[:2]
        det.setInputSize((fw, fh))
        _, found = det.detect(fr)
        faces = [] if found is None else [f for f in found if f[2] >= fw * 0.045]
        hit = None
        if len(faces):
            x, y, a, b = max(faces, key=lambda f: f[2] * f[3])[:4]
            hit = (t, (x + a / 2) / fw, y / fh, b / fh)
        samples.append((t, hit))
    cuts.append(end - start)
    # drop cuts that would leave a sliver shot (< 0.6 s) at either side
    merged = [cuts[0]]
    for c in cuts[1:-1]:
        if c - merged[-1] >= 0.6 and cuts[-1] - c >= 0.6:
            merged.append(c)
    merged.append(cuts[-1])
    cuts = merged

    shots = []
    for t0, t1 in zip(cuts, cuts[1:]):
        pts = [h for t, h in samples if t0 <= t < t1]
        hits = [h for h in pts if h is not None]
        mode = "face" if pts and len(hits) / len(pts) >= 0.35 else "blur"
        shots.append([t0, t1, mode, hits])
    return shots


def crop_track(shots, n_frames, fps, src_w, src_h, area_h=OUT_H):
    """Per source frame (mode, crop_x). Camera holds still and eases when the face moves."""
    import numpy as np

    crop_w = min(src_w, int(round(src_h * OUT_W / area_h / 2) * 2))
    max_x = src_w - crop_w
    track = []
    for si, (t0, t1, mode, hits) in enumerate(shots):
        f0 = int(round(t0 * fps))
        f1 = n_frames if si == len(shots) - 1 else int(round(t1 * fps))
        if mode == "blur" or not hits:
            track += [("blur", 0)] * (f1 - f0)
            continue
        ht = np.array([h[0] for h in hits])
        hx = np.array([h[1] for h in hits])
        med = np.array([np.median(hx[(ht >= t - 0.6) & (ht <= t + 0.6)]) for t in ht])
        cur = float(np.median(med[: max(1, len(med) // 4)]))
        target = cur
        for f in range(f0, f1):
            j = min(int(np.searchsorted(ht, f / fps)), len(ht) - 1)
            want = float(med[j])
            if abs(want - target) > 0.07:          # dead zone: ignore small moves
                target = want
            cur += (target - cur) * 0.08           # ease toward target (~0.5 s)
            x = int(round(cur * src_w - crop_w / 2))
            track.append(("face", min(max(x, 0), max_x)))
    track += [track[-1] if track else ("blur", 0)] * (n_frames - len(track))
    return track[:n_frames], crop_w


# ------------------------------------------------------------- silence + timeline

def keep_segments(words, dur, trim):
    """Clip-relative [a, b) ranges to keep. Long pauses between words are cut down."""
    if not trim or not words:
        return [(0.0, dur)]
    segs, a = [], 0.0
    for w0, w1 in zip(words, words[1:]):
        if w1["start"] - w0["end"] > GAP_MAX:
            segs.append((a, w0["end"] + GAP_PAD_BEFORE))
            a = w1["start"] - GAP_PAD_AFTER
    segs.append((a, dur))
    return [(max(0.0, x), min(dur, y)) for x, y in segs if y - x > 0.05]


def remap(t, segs):
    """Clip time -> output time after trimming."""
    out = 0.0
    for a, b in segs:
        if t < a:
            return out
        if t <= b:
            return out + t - a
        out += b - a
    return out


# -------------------------------------------------------------------------- music

def song_profile(path):
    """(integrated LUFS, momentary LUFS every 0.1 s) of a whole song, measured once."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
                          "ebur128=metadata=1,ametadata=print:key=lavfi.r128.M:file=-", "-f", "null", "-"],
                         capture_output=True, text=True)
    moments = [float(m) for m in re.findall(r"lavfi\.r128\.M=(-?[\d.]+)", out.stdout)]
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", out.stderr)
    return (float(found[-1]) if found else -14.0), moments


def song_body_start(integrated, moments):
    """Skip a quiet intro: first moment the song holds within 4 dB of its average for 2 s."""
    hold = 20  # 0.1 s steps
    for i in range(len(moments) - hold):
        if min(moments[i:i + hold]) >= integrated - 4:
            return round(i / 10, 1)
    return 0.0


def music_path(name):
    """Resolve a song from songs/ (or a path). Warn when LICENCES.md does not clear it."""
    if not name:
        return None
    path = Path(name)
    if not path.is_absolute():
        path = SONGS_DIR / name
    if not path.exists():
        sys.exit(f"song not found: {path}")
    lic = SONGS_DIR / "LICENCES.md"
    cleared = False
    if lic.exists():
        for line in lic.read_text(encoding="utf-8").splitlines():
            cells = [c.strip().lower() for c in line.strip("|").split("|")]
            if cells and cells[0] == path.name.lower() and cells[-1] in ("yes", "y", "ok"):
                cleared = True
    if not cleared:
        print(f"   WARNING: {path.name} is not cleared for business use in songs/LICENCES.md. "
              "Fine for a local test, do not post it.")
    return path


# --------------------------------------------------------------------------- zoom

def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def zoom_plan(words_out, joins_out, shot_starts_out, out_dur, punch_words):
    """Return (zoom(t) function, punch times). All times in output seconds.

    Base level flips 1.0 <-> JUMP_ZOOM as a hard cut on trimmed-silence joins and
    sentence starts (min/max spacing), back to 1.0 on camera cuts. Punch-ins are an
    eased push on chosen words (or the longest word of a sentence when not given)."""
    sentence_starts = [w["start"] for i, w in enumerate(words_out)
                       if i == 0 or ends_sentence(words_out[i - 1]["w"])]
    candidates = sorted(set([round(t, 3) for t in joins_out + sentence_starts]))
    word_starts = [w["start"] for w in words_out]
    flips, last = [], 0.0
    for t in candidates:
        if t - last >= JUMP_MIN_GAP:
            flips.append(t)
            last = t
    # force a change if the frame would sit still too long
    filled, last = [], 0.0
    for t in sorted(flips + [out_dur]):
        while t - last > JUMP_MAX_GAP:
            nxt = [s for s in word_starts if last + JUMP_MIN_GAP <= s <= last + JUMP_MAX_GAP]
            if not nxt:
                break
            filled.append(nxt[0])
            last = nxt[0]
        if t < out_dur:
            filled.append(t)
            last = t
    flips = sorted(set(filled))
    resets = sorted(shot_starts_out)

    # punch-ins
    wanted = [p.lower().strip(".,!?") for p in (punch_words or [])]
    punches = []
    if wanted:
        for w in words_out:
            k = re.sub(r"[^\w']", "", w["w"].lower())
            if k in wanted:
                punches.append(w["start"])
                wanted.remove(k)
    else:
        sent = []
        for i, w in enumerate(words_out):
            sent.append(w)
            if ends_sentence(w["w"]) or i == len(words_out) - 1:
                best = max(sent, key=lambda x: len(re.sub(r"\W", "", x["w"])))
                if len(re.sub(r"\W", "", best["w"])) >= 6:
                    punches.append(best["start"])
                sent = []
    kept, last = [], -99
    for t in sorted(punches):
        if t - last >= PUNCH_MIN_GAP and t > 1.0:
            kept.append(t)
            last = t

    def zoom(t):
        lvl_on = False
        events = sorted([(x, "flip") for x in flips] + [(x, "reset") for x in resets])
        for x, kind in events:
            if x > t:
                break
            lvl_on = False if kind == "reset" else not lvl_on
        level = JUMP_ZOOM if lvl_on else 1.0
        push = 0.0
        for p in kept:
            dt = t - p
            if dt < 0 or dt > PUNCH_RISE + PUNCH_HOLD + PUNCH_FALL:
                continue
            if dt < PUNCH_RISE:
                push = max(push, ease(dt / PUNCH_RISE))
            elif dt < PUNCH_RISE + PUNCH_HOLD:
                push = 1.0
            else:
                push = max(push, 1 - ease((dt - PUNCH_RISE - PUNCH_HOLD) / PUNCH_FALL))
        return min(level * (1 + (PUNCH_ZOOM - 1) * push), PUNCH_MAX)

    return zoom, kept


# ------------------------------------------------------------------------ captions

def chunk_words(words, max_words=3, max_chars=18):
    chunks, cur = [], []
    for w in words:
        text = " ".join(x["w"] for x in cur + [w])
        gap = w["start"] - cur[-1]["end"] if cur else 0
        if cur and (len(cur) >= max_words or len(text) > max_chars or gap > 0.45):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if re.search(r"[.!?,;:]$", w["w"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def clean_word(w):
    return re.sub(r"[.,;:]+$", "", ass_text(w).upper())  # keep ? and !


def rect(x0, y0, x1, y1):
    return f"m {x0} {y0} l {x1} {y0} l {x1} {y1} l {x0} {y1}"


def build_ass(words, dur, hook, credit, style, hook_y):
    out = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {OUT_W}
PlayResY: {OUT_H}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{CAP_FONT},{CAP_SIZE},{WHITE},{WHITE},&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,9,5,5,60,60,0,1
Style: Hook,{CAP_FONT},68,{DARK},{DARK},{ORANGE},&H60000000,0,0,0,0,100,100,0,0,3,22,0,5,110,110,0,1
Style: BarHook,{CAP_FONT},60,{WHITE},{WHITE},&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,80,80,0,1
Style: Credit,{CAP_FONT},32,&H30FFFFFF,&H30FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,2.5,1.5,2,80,80,96,1
Style: Shape,Arial,20,{WHITE},{WHITE},&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"""]

    def dlg(layer, a, b, sty, text):
        out.append(f"Dialogue: {layer},{ass_time(a)},{ass_time(b)},{sty},,0,0,0,,{text}")

    template = style.get("template", "clean")
    hook_txt = ass_text(hook or "").upper() if style.get("show_hook") else ""
    if template == "bar":
        # dark ArchGee bar on top with the hook for the whole clip, orange rule under it
        dlg(3, 0, dur, "Shape", r"{\pos(0,0)\p1\c" + DARK + "}" + rect(0, 0, OUT_W, BAR_H - 10) + r"{\p0}")
        dlg(3, 0, dur, "Shape", r"{\pos(0,0)\p1\c" + ORANGE + "}" + rect(0, BAR_H - 10, OUT_W, BAR_H) + r"{\p0}")
        if hook_txt:
            dlg(4, 0, dur, "BarHook", rf"{{\pos(540,{(BAR_H - 10) // 2 + 20})\fad(150,0)}}" + hook_txt)
    elif hook_txt:
        dlg(4, 0, HOOK_SECONDS, "Hook",
            rf"{{\pos(540,{hook_y})\fad(120,250)\fscx80\fscy80\t(0,160,\fscx104\fscy104)\t(160,260,\fscx100\fscy100)}}"
            + hook_txt)
    if template == "edge":
        e = 10
        for r in (rect(0, 0, OUT_W, e), rect(0, OUT_H - e, OUT_W, OUT_H),
                  rect(0, 0, e, OUT_H), rect(OUT_W - e, 0, OUT_W, OUT_H)):
            dlg(3, 0, dur, "Shape", r"{\pos(0,0)\p1\c" + ORANGE + "}" + r + r"{\p0}")
    if style.get("progress"):
        y = BAR_H if template == "bar" else 0
        dlg(5, 0, dur, "Shape", rf"{{\pos(0,{y})\p1\c{ORANGE}\fscx0\t(0,{int(dur * 1000)},\fscx100)}}"
            + rect(0, 0, OUT_W, 9) + r"{\p0}")
    if credit and style.get("show_credit"):
        dlg(1, 0, dur, "Credit", ass_text(credit))

    pop_words = style.get("captions", "highlight") == "pop"
    chunks = chunk_words(words)
    for ci, ch in enumerate(chunks):
        texts = [clean_word(w["w"]) for w in ch]
        nxt = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else dur
        chunk_end = min(nxt, ch[-1]["end"] + 0.6)
        breaks = set()
        if len(" ".join(texts)) > 12 and len(texts) >= 2:
            breaks.add(min(range(1, len(texts)),
                           key=lambda k: abs(len(" ".join(texts[:k])) - len(" ".join(texts[k:])))))
        for wi, w in enumerate(ch):
            a = w["start"]
            b = ch[wi + 1]["start"] if wi + 1 < len(ch) else chunk_end
            if b <= a:
                continue
            parts = []
            for k, t in enumerate(texts):
                sep = r"\N" if k in breaks else (" " if k else "")
                if k == wi and pop_words:
                    parts.append(f"{sep}{{\\c{HIGHLIGHT}\\fscx116\\fscy116\\t(0,120,\\fscx100\\fscy100)}}{t}"
                                 f"{{\\fscx100\\fscy100}}")
                else:
                    parts.append(f"{sep}{{\\c{HIGHLIGHT if k == wi else WHITE}}}{t}")
            pop = r"\fscx88\fscy88\t(0,90,\fscx100\fscy100)" if wi == 0 and not pop_words else ""
            dlg(0, a, b, "Cap", f"{{\\pos(540,{CAP_Y}){pop}}}" + "".join(parts))
    return "\n".join(out) + "\n"


def pick_hook_y(shots, src_h, fg_y):
    """Hook box centre: above the speaker's head if there is room, else below the face."""
    first = shots[0] if shots else None
    if not first or first[2] != "face" or not first[3]:
        return max(250, fg_y - 130)
    tops = sorted(h[2] for h in first[3] if h[0] < HOOK_SECONDS + 0.5) or [first[3][0][2]]
    bots = sorted(h[2] + h[3] for h in first[3] if h[0] < HOOK_SECONDS + 0.5) or [first[3][0][2] + first[3][0][3]]
    top = tops[len(tops) // 2] * OUT_H
    bot = bots[len(bots) // 2] * OUT_H
    if top - 150 >= 250:
        return int(top - 150)
    if bot + 170 <= CAP_Y - 230:
        return int(bot + 170)
    return 250


# -------------------------------------------------------------------------- render

LEAD_IN = 0.25  # air before the first word
VOICE_LUFS = -14


def clean_start(start, words_all):
    """Move a clip start into the pause before its first word.

    Hand-picked starts often sit right on the tail of the previous word or inside a word,
    so the short opened with a clipped sound. A word the cut lands in is skipped if it ends
    a sentence, otherwise it is kept whole."""
    i = next((k for k, w in enumerate(words_all) if w["end"] > start + 0.05), None)
    if i is None:
        return start
    w = words_all[i]
    if w["start"] < start - 0.02 and ends_sentence(w["w"]) and i + 1 < len(words_all):
        i += 1
    first = words_all[i]
    f_start = max(first["start"], first["end"] - 0.6)   # Whisper can stretch a word over a pause
    prev_end = words_all[i - 1]["end"] if i > 0 else 0.0
    if f_start - prev_end >= 2 * LEAD_IN:
        return f_start - LEAD_IN
    return (prev_end + f_start) / 2


def voice_level(video, start, end):
    """One fixed gain to -14 LUFS, then a gentle peak limiter.

    Replaces single-pass loudnorm, which pushed already-hot sources into clipping
    (audible crackle on the loud first words of a clip)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(video),
                        "-vn", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    gain = max(-20.0, min(20.0, VOICE_LUFS - float(m[-1]))) if m else 0.0
    return f"volume={gain:.2f}dB,alimiter=limit=0.84:attack=2:release=80:level=0"


def render_clip(video, clip, words_all, credit, style, out_path, keep_ass=False):
    import cv2
    import numpy as np

    src_w, src_h, src_fps = probe(video)
    start, end = to_seconds(clip["start"]), to_seconds(clip["end"])
    start = clean_start(start, words_all)
    dur = end - start
    print(f"[{clip.get('id', out_path.stem)}] {clock(start)}-{clock(end)} ({dur:.1f}s): analysing faces...")

    shots = analyse(video, start, end, src_w, src_h)
    forced = clip.get("layout")
    if forced in ("face", "blur"):
        for s in shots:
            s[2] = forced if (forced == "blur" or s[3]) else "blur"
    n_frames = int(round(dur * src_fps))
    # the bar template keeps its top strip for the hook, so face crops fill the area below it
    top = BAR_H if style.get("template") == "bar" else 0
    track, crop_w = crop_track(shots, n_frames, src_fps, src_w, src_h, OUT_H - top)
    print("   shots: " + ", ".join(f"{s[0]:.1f}-{s[1]:.1f}s {s[2]}" for s in shots))

    words = [dict(w, start=w["start"] - start, end=w["end"] - start)
             for w in words_all if w["end"] > start + 0.05 and w["start"] < end - 0.05]
    segs = keep_segments(words, dur, style.get("trim_silence", True))
    out_dur = sum(b - a for a, b in segs)
    words_out = [dict(w, start=remap(w["start"], segs), end=remap(w["end"], segs)) for w in words]
    joins = []
    acc = 0.0
    for a, b in segs[:-1]:
        acc += b - a
        joins.append(acc)
    shot_starts = [remap(s[0], segs) for s in shots[1:]]
    if len(segs) > 1:
        print(f"   trimmed {dur - out_dur:.1f}s of silence ({len(segs) - 1} cuts)")

    if style.get("zoom", True):
        zoom, punches = zoom_plan(words_out, joins, shot_starts, out_dur, clip.get("punch_words"))
        print(f"   punch-ins at {', '.join(f'{p:.1f}s' for p in punches) or 'none'}")
    else:
        def zoom(_t):
            return 1.0

    fg_h = int(round(OUT_W * src_h / src_w / 2) * 2)
    fg_y = int((OUT_H - fg_h) / 2 - 140)  # a little above centre, captions sit below it
    if style.get("template") == "bar":
        fg_y = max(fg_y, 380)
    hook_y = pick_hook_y(shots, src_h, fg_y)

    ass = out_path.with_suffix(".ass")
    ass.write_text(build_ass(words_out, out_dur, clip.get("hook", ""), credit, style, hook_y),
                   encoding="utf-8")

    voice_chain = voice_level(video, start, end)
    alabels = []
    afilters = []
    for i, (a, b) in enumerate(segs):
        afilters.append(f"[1:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,"
                        f"afade=t=in:d={0.06 if i == 0 else 0.012},afade=t=out:st={max(0, b - a - 0.015):.3f}:d=0.015[a{i}]")
        alabels.append(f"[a{i}]")
    music_in = []
    song = music_path(style.get("music"))
    if song:
        # background track at one constant level: looped if short, faded in at the start and out at the end
        lufs = float(style.get("music_lufs", MUSIC_LUFS))
        song_i, moments = song_profile(song)
        m_start = style.get("music_start")
        m_start = song_body_start(song_i, moments) if m_start is None else float(m_start)
        # loops repeat from m_start, never back into the skipped intro
        loop_samples = max(48000, int((len(moments) / 10 - m_start) * 48000))
        fade_out = min(2.0, out_dur / 3)
        afilters.append("".join(alabels) + f"concat=n={len(segs)}:v=0:a=1,"
                        f"aresample=48000,{voice_chain}[voice]")
        afilters.append(f"[2:a]aresample=48000,atrim=start={m_start:.3f},asetpts=PTS-STARTPTS,"
                        f"aloop=loop=-1:size={loop_samples},atrim=0:{out_dur:.3f},asetpts=PTS-STARTPTS,volume={lufs - song_i:.2f}dB,"
                        f"afade=t=in:d=0.25,afade=t=out:st={out_dur - fade_out:.3f}:d={fade_out:.3f}[bed]")
        afilters.append("[voice][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94[a]")
        music_in = ["-i", str(song)]
        print(f"   music: {song.name} from {m_start:.1f}s at {lufs} LUFS")
    else:
        afilters.append("".join(alabels) + f"concat=n={len(segs)}:v=0:a=1,"
                        f"aresample=48000,{voice_chain}[a]")

    enc = subprocess.Popen([
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", f"{src_fps}", "-i", "-",
        "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(video),
        *music_in,
        "-filter_complex",
        f"[0:v]fps={OUT_FPS},ass='{ass}':fontsdir='{FONTS_DIR}',format=yuv420p[v];" + ";".join(afilters),
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_path),
    ], stdin=subprocess.PIPE)

    seg_i, k = 0, 0
    for i, fr in enumerate(frame_reader(video, start, end, src_w, src_h)):
        t = i / src_fps
        while seg_i < len(segs) and t >= segs[seg_i][1]:
            seg_i += 1
        if seg_i >= len(segs):
            break
        if t < segs[seg_i][0]:
            continue                      # inside a trimmed pause
        mode, x = track[min(i, len(track) - 1)]
        if mode == "face":
            z = zoom(k / src_fps)
            cw, ch = int(crop_w / z), int(src_h / z)
            cx = x + crop_w // 2
            x0 = min(max(cx - cw // 2, 0), src_w - cw)
            y0 = int((src_h - ch) * 0.3)  # zoom biased up: keeps the head in frame
            img = cv2.resize(fr[y0:y0 + ch, x0:x0 + cw], (OUT_W, OUT_H - top), interpolation=cv2.INTER_LANCZOS4)
            if top:
                img = np.vstack([np.zeros((top, OUT_W, 3), np.uint8), img])
        else:
            bg_crop = fr[:, (src_w - crop_w) // 2:(src_w + crop_w) // 2]
            small = cv2.resize(bg_crop, (OUT_W // 10, OUT_H // 10), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (0, 0), 6)
            img = cv2.resize(small, (OUT_W, OUT_H), interpolation=cv2.INTER_LINEAR)
            img = (img * 0.55).astype(np.uint8)
            img[fg_y:fg_y + fg_h] = cv2.resize(fr, (OUT_W, fg_h), interpolation=cv2.INTER_AREA)
        enc.stdin.write(np.ascontiguousarray(img).tobytes())
        k += 1
    enc.stdin.close()
    enc.wait()
    if enc.returncode:
        sys.exit(f"ffmpeg failed for {out_path}")
    if not keep_ass:
        ass.unlink(missing_ok=True)
    print(f"   wrote {out_path} ({out_dur:.1f}s)")


def virality(clip):
    s = clip.get("scores") or {}
    keys = ("hook", "engagement", "value", "shareability")
    vals = [s.get(k) for k in keys if isinstance(s.get(k), (int, float))]
    return round(sum(vals) / len(vals), 1) if vals else None


def cmd_render(args):
    clips_path = Path(args.clips).resolve()
    spec = json.loads(clips_path.read_text(encoding="utf-8"))
    base = clips_path.parent
    video = (base / spec["source"]).resolve()
    jpath, _ = transcript_paths(video)
    if not jpath.exists():
        sys.exit(f"no transcript at {jpath}; run the transcribe step first")
    words = json.loads(jpath.read_text(encoding="utf-8"))["words"]
    out_dir = (base / spec.get("out_dir", "shorts")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    clips = sorted(spec["clips"], key=lambda c: -(virality(c) or 0))
    for clip in clips:
        if args.only and clip["id"] not in args.only:
            continue
        if args.top and not args.only and clips.index(clip) >= args.top:
            continue
        style = {**DEFAULT_STYLE, **spec.get("style", {}), **clip.get("style", {})}
        out = out_dir / f"{spec.get('prefix', '')}{clip['id']}.mp4"
        v = virality(clip)
        if v is not None:
            print(f"== {clip['id']}  virality {v}/10  {clip.get('scores')}")
        render_clip(video, clip, words, clip.get("credit", spec.get("credit", "")), style, out, args.keep_ass)
        if clip.get("caption"):
            out.with_suffix(".txt").write_text(clip["caption"].strip() + "\n", encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("transcribe", help="local Whisper with word timestamps")
    t.add_argument("video")
    t.add_argument("--model", default=WHISPER_MODEL)
    t.add_argument("--language", default="en")
    t.set_defaults(fn=cmd_transcribe)

    r = sub.add_parser("read", help="print the readable transcript (for picking clips)")
    r.add_argument("video")
    r.set_defaults(fn=cmd_read)

    c = sub.add_parser("render", help="render the clips listed in a clips.json")
    c.add_argument("clips")
    c.add_argument("--only", nargs="*", help="clip ids to render (default: all)")
    c.add_argument("--top", type=int, help="render only the N clips with the best virality score")
    c.add_argument("--keep-ass", action="store_true", help="keep the .ass caption file next to the mp4")
    c.set_defaults(fn=cmd_render)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
