# Finding new architect videos for shorts

Read this when the shorts in `schedule.md` are running out. It covers where to look, how to clear a video, how to tell whether it will cut into good shorts, and the steps from a found video to finished shorts. The tool itself is described in `editing/README.md`.

## 0. Start with what we already found

`sources-shortlist.md` → "Also cleared CC BY (not transcribed; reserves)" lists videos that are already cleared but not used yet. Use those first. Don't re-check anything in its "Rejected" or "Do not use" sections.

## 1. The rule (owner, 2026-12-10)

- **Only CC BY videos from an uploader who owns the footage.** On YouTube that is "Creative Commons Attribution licence (reuse allowed)".
- **Standard YouTube Licence = never use it**, in any form: no clips, no stills, no quote cards. It's a copyright-strike risk. Don't ask for permission or look for workarounds either; just move on.
- **No TED or TEDx** (their terms are CC BY-NC-ND: no edits, no commercial use).
- If the YouTube licence and the description disagree (for example the description says BY-NC-ND), the stricter one wins: rejected.

## 2. Where to look

Channels that have given us cleared videos before:

| Channel | Notes |
|---|---|
| Dezeen | Only its 2012-2014 videos are CC BY; later ones are Standard. Check every video. Short interviews (2-7 min), good close-ups. |
| Columbia GSAPP | Some lectures are CC BY. Long (1 h). Remote 2020-2021 lectures are mostly slides with a tiny webcam; the Q&A at the end is the usable part. |
| LSE Cities / Urban Age, MIT Media Lab | CC BY conference talks. Wide stage shots dominated by slides (the owner accepted those for Ingels and Foster). |
| Arbuckle Industries, Amor Vacui | Small producers who film their own interviews. |

Ways to search:

- **YouTube search with the Creative Commons filter**: `https://www.youtube.com/results?search_query=<architect+name>&sp=EgIwAQ%3D%3D`. Try "<name> interview", "<name> lecture", "<name> talk".
- **Inside a channel**: channel page → search icon, then check each result's licence (the channel filter doesn't show licences).
- **Command line**, to list candidates (licences still need checking one by one):

```bash
~/bin/yt-dlp --no-update --flat-playlist --print "%(id)s %(duration_string)s %(channel)s | %(title)s" "ytsearch40:<architect name> interview"
```

Names we haven't covered yet: Kazuyo Sejima, Tadao Ando, David Chipperfield, Glenn Murcutt (his VideoLectures talk is rejected), Jeanne Gang, Elizabeth Diller, Steven Holl, Daniel Libeskind, Kengo Kuma, Balkrishna Doshi, Lacaton & Vassal, Anne Lacaton, Wang Shu, Eduardo Souto de Moura, Sou Fujimoto, Snøhetta, MVRDV (Winy Maas), David Adjaye, Moshe Safdie.

## 3. Clear a video (never trust search snippets)

1. Check the licence with yt-dlp. Save to a file (piping it straight into Python has failed in zsh):

```bash
~/bin/yt-dlp --no-update -j --skip-download "https://www.youtube.com/watch?v=<ID>" > /tmp/<ID>.json
python3 -c "import json;d=json.load(open('/tmp/<ID>.json'));print(d['license'],'|',d['channel'],d['duration']);print(d['description'])"
```

   `license` must say "Creative Commons Attribution license (reuse allowed)". Anything else (or empty) = Standard = out.
2. **Does the uploader own the footage?** Read the description. Good signs: "filmed by Dezeen", the channel's own lecture series, crew credits. Reject re-upload channels (DezignArk, Wicked Skills, Chronos, "A As Architecture" and similar). A CC BY tag on someone else's footage is licence laundering and doesn't cover us.
3. Write `architects/<slug>/SOURCES.md` (copy an existing one): URL, title, channel, upload date, licence, who owns the footage, date checked, and the attribution line. Add the video to `sources-shortlist.md`. Rejected? Add it to the "Rejected" table so nobody checks it again.

## 4. Will it make good shorts? (lessons so far)

Good:
- The architect speaks **English** on camera, close-up or medium shot, for most of the video (Dezeen interviews, Heatherwick, Koolhaas, Aravena, Zumthor).
- Self-contained opinions and stories: "Architects are control freaks", "Design it to look good dirty", "the greatest compliment".

Skip or use only part of it:
- **Not English, with burned-in subtitles** (Toyo Ito's Dezeen interview): our word captions come from the audio, so they come out as nonsense.
- **Slides full of other people's photos** with the speaker small or off screen (Kéré's lecture part). CC BY covers the uploader's footage, not the photos inside slides. Use only the parts where the speaker fills the frame.
- **Mostly B-roll** (exhibition walk-throughs, building photos): the short ends up not showing the person talking (we dropped Koolhaas "every architect is schizophrenic" for this).
- **Burned-in subtitles or title cards** over the speaker: start the clip after them (Zumthor's first 9.5 s) or cover them (Shigeru Ban's source has a `_clean` copy with the subtitle band blacked out).
- Very wide stage shots work but look weaker (Ingels, Foster). Fine as filler.

Quick check before transcribing: make one contact sheet of the whole video and look at it.

```bash
ffmpeg -v error -skip_frame nokey -i source/<ID>.mp4 -vf "fps=1/60,scale=240:-1,tile=8x8" -frames:v 1 sheet.jpg
```

## 5. From video to shorts

1. Download into `architects/<slug>/source/` (command in `editing/README.md` §1). On zsh, don't loop with `set -- $pair`: zsh doesn't split words, so folders get created with spaces in their names. Write each command out.
2. Transcribe: `editing/.venv/bin/python make_short.py transcribe ../architects/<slug>/source/<ID>.mp4`. An hour-long lecture takes ~5 min and heats the laptop; run it alone.
3. Pick 3-5 moments of 20-60 s that stand alone (`editing/README.md` §3). Write `architects/<slug>/clips.json`: one source per file, so use `clips-<name>.json` for a second video of the same architect. Every `caption` ends with "Architecture and design jobs: archgee.com", then the CC BY source line, then hashtags. Plain human voice, no em dashes.
4. Render: `make_short.py render ../architects/<slug>/clips.json`.
5. Check frames of every short (contact sheet of the output). Fix the start/end or drop the clip.
6. Music versions: `editing/.venv/bin/python editing/add_music.py` (run from `SocialMedia/`) mixes a random song from `songs/` under every short that has no `-music` version yet and writes `<id>-music.mp4` (video copied, song ~12 dB under the voice). It prints which song went where; put that in the Song column.
7. Add one row per short to `schedule.md` (same columns as the existing rows, status `draft`).
