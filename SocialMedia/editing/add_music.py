"""Mix a random song from songs/ under each rendered short that has no music version yet.
Video stream is copied (no re-render). Writes <id>-music.mp4 next to <id>.mp4.
Run from SocialMedia/: editing/.venv/bin/python editing/add_music.py"""
import sys, random, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_short as ms

ROOT = Path(__file__).resolve().parent.parent
songs = sorted(p for p in (ROOT / "songs").glob("*.mp3"))
prof = {s: ms.song_profile(s) for s in songs}
shorts = sorted(p for p in ROOT.glob("architects/*/shorts/*.mp4")
                if not p.stem.endswith("-music") and not p.with_name(p.stem + "-music.mp4").exists())
order = []
while len(order) < len(shorts):
    batch = songs[:]; random.shuffle(batch); order += batch
for mp4, song in zip(shorts, order):
    integ, moments = prof[song]
    start = ms.song_body_start(integ, moments)
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)]))
    loop = max(48000, int((len(moments) / 10 - start) * 48000))
    fo = min(2.0, dur / 4)
    af = (f"[1:a]aresample=48000,atrim=start={start},asetpts=PTS-STARTPTS,aloop=loop=-1:size={loop},"
          f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,volume={ms.MUSIC_LUFS - integ:.2f}dB,"
          f"afade=t=in:d=0.25,afade=t=out:st={dur - fo:.3f}:d={fo:.3f}[bed];"
          f"[0:a]aresample=48000[v];[v][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94[a]")
    out = mp4.with_name(mp4.stem + "-music.mp4")
    subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-i", str(song),
                    "-filter_complex", af, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)], check=True)
    print(f"{mp4.stem} <- {song.name} (from {start}s)", flush=True)
