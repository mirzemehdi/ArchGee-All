"""Upload ArchGee shorts to YouTube (@archgee_app), one per day, from schedule.md.

Credentials live outside the repo, in ~/.config/archgee/:
  youtube_client_secret.json   OAuth Desktop client (Cloud project archgee-youtube)
  youtube_token.json           written by `auth`, refreshed automatically

Commands (run from SocialMedia/editing with .venv/bin/python):
  youtube_upload.py auth                      one-time browser sign-in (pick @archgee_app)
  youtube_upload.py next [--music] [--dry-run] [--privacy public|unlisted|private] [--force]
        uploads the next short whose YouTube column is `draft`, then writes
        `posted YYYY-MM-DD <url>` into that column. Skips if one was already
        uploaded today (so a catch-up run after sleep never posts twice).
  youtube_upload.py status <video_id>         prints privacy / upload / processing status
  youtube_upload.py push-draft [--all] [--dry-run]
        sends the next cleared draft (or all of them) to the ArchGee admin as a
        YouTube draft post (POST /api/social/drafts). Approve and schedule it in
        admin -> Social Media -> Posts; the server uploads it. The row's YouTube
        column becomes `admin #<post id>`. Token: ~/.config/archgee/social_drafts_token
        (from `php artisan social:create-drafts-token`), base URL from ARCHGEE_URL
        (default https://archgee.com).
  youtube_upload.py push-meta [--all] [--dry-run]
        same, but sends the music version (<id>-music.mp4) as Instagram + Facebook
        Reel drafts. The server schedules each at the same time as its YouTube
        twin (social:mirror-schedule). Marks the Instagram column `admin #<id>`.

Order: random pick among cleared drafts, never the same architect twice in a row
(unless only one architect is left).
"""
import argparse
import datetime as dt
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # SocialMedia/
SCHEDULE = ROOT / "schedule.md"
CONF = Path.home() / ".config" / "archgee"
CLIENT = CONF / "youtube_client_secret.json"
TOKEN = CONF / "youtube_token.json"
LOG = CONF / "youtube_uploads.log"
DRAFTS_TOKEN = CONF / "social_drafts_token"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly"]
COLS = ["#", "Architect", "Source", "Clip file", "Length", "Hook", "Caption", "Song",
        "Rights", "Instagram", "YouTube", "TikTok"]
YT = COLS.index("YouTube")


def credentials(interactive=False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES) if TOKEN.exists() else None
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    elif interactive:
        from google_auth_oauthlib.flow import InstalledAppFlow
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT), SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent")
    else:
        sys.exit("No valid YouTube token. Run: youtube_upload.py auth")
    TOKEN.write_text(creds.to_json())
    TOKEN.chmod(0o600)
    return creds


def service():
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=credentials(), cache_discovery=False)


def rows():
    """(line index, cells) for each short row in schedule.md."""
    out = []
    for i, line in enumerate(SCHEDULE.read_text(encoding="utf-8").split("\n")):
        if re.match(r"^\| \d+ \|", line):
            cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
            if len(cells) == len(COLS):
                out.append((i, cells))
    return out


def next_row():
    """A random cleared draft, avoiding the architect of the last upload when possible."""
    pending = [(i, c) for i, c in rows() if c[YT] == "draft" and c[COLS.index("Rights")].startswith("cleared")]
    if not pending:
        return None, None
    last = LOG.read_text().split() if LOG.exists() else []
    last_arch = last[-1].split("/")[1] if last and last[-1].startswith("architects/") else None
    others = [p for p in pending if c_arch(p[1]) != last_arch]
    return random.choice(others or pending)


def c_arch(cells):
    """architect folder slug from the Clip file cell, e.g. 'shigeru-ban'."""
    return cells[COLS.index("Clip file")].strip("`").split("/")[1]


def uploaded_today():
    today = dt.date.today().isoformat()
    return LOG.exists() and any(l.startswith(today) for l in LOG.read_text().splitlines())


def metadata(cells):
    clip = ROOT / cells[COLS.index("Clip file")].strip("`")
    caption = clip.with_suffix(".txt").read_text(encoding="utf-8").strip()
    hook = cells[COLS.index("Hook")].strip()
    title = f"{hook} #Shorts"
    if len(title) > 100:
        title = hook[:100]
    tags = [t.lstrip("#") for t in re.findall(r"#\w+", caption)] + ["architecture", "shorts", "ArchGee"]
    return clip, {
        "snippet": {"title": title, "description": caption, "tags": list(dict.fromkeys(tags)),
                    "categoryId": "27"},  # Education
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": False},
    }


def cmd_next(a):
    if uploaded_today() and not a.force:
        print("already uploaded one today, skipping")
        return
    line_no, cells = next_row()
    if cells is None:
        print("no draft shorts left in schedule.md")
        return
    clip, body = metadata(cells)
    if a.music:
        clip = clip.with_name(clip.stem + "-music.mp4")
    body["status"]["privacyStatus"] = a.privacy
    if not clip.exists():
        sys.exit(f"missing file: {clip}")
    print(f"row {cells[0]}: {clip.relative_to(ROOT)}\ntitle: {body['snippet']['title']}")
    if a.dry_run:
        print(json.dumps(body, indent=1, ensure_ascii=False)[:1500])
        return
    from googleapiclient.http import MediaFileUpload
    yt = service()
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(clip), mimetype="video/mp4", resumable=True, chunksize=8 << 20))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid, privacy = resp["id"], resp["status"]["privacyStatus"]
    url = f"https://youtube.com/shorts/{vid}"
    print(f"uploaded {url} privacy={privacy}")
    if privacy != a.privacy:
        print(f"WARNING: asked for {a.privacy}, YouTube set {privacy} (unaudited API project?)")
    lines = SCHEDULE.read_text(encoding="utf-8").split("\n")
    cells[YT] = f"posted {dt.date.today().isoformat()} {url}" + ("" if privacy == "public" else f" ({privacy})")
    lines[line_no] = "| " + " | ".join(cells) + " |"
    SCHEDULE.write_text("\n".join(lines), encoding="utf-8")
    with LOG.open("a") as f:
        f.write(f"{dt.date.today().isoformat()} {vid} {privacy} {clip.relative_to(ROOT)}\n")


def meta_caption(caption):
    """Instagram/Facebook caption: the text only, then a one-line CC BY credit
    (no hashtags, no site link, no long source line). The credit is required by the licence."""
    keep, credit = [], None
    for p in re.split(r"\n\s*\n", caption.strip()):
        p = p.strip()
        if p.startswith("Source:"):
            m = re.search(r'" by (.+?), .*?(CC BY[\w\-]* \d\.\d)', p)
            credit = m and f"Video: {m.group(1)} ({m.group(2)})"
        elif p and not p.startswith("#") and not p.startswith("Architecture and design jobs"):
            keep.append(p)
    if not credit:
        sys.exit("caption has no parseable Source: line; a CC BY credit is required")
    return "\n\n".join(keep + [credit])


def cmd_push_draft(a, meta=False):
    import os
    import requests
    base = os.environ.get("ARCHGEE_URL", "https://archgee.com").rstrip("/")
    col = COLS.index("Instagram") if meta else YT
    if not DRAFTS_TOKEN.exists() and not a.dry_run:
        sys.exit(f"missing {DRAFTS_TOKEN} (run php artisan social:create-drafts-token on the server)")
    pushed_arch = None
    while True:
        pending = [(i, c) for i, c in rows() if c[col] == "draft" and c[COLS.index("Rights")].startswith("cleared")]
        if not pending:
            print("no draft shorts left in schedule.md")
            return
        others = [p for p in pending if c_arch(p[1]) != pushed_arch]
        line_no, cells = random.choice(others or pending)
        clip, body = metadata(cells)
        if meta:
            clip = clip.with_name(clip.stem + "-music.mp4")
        if not clip.exists():
            sys.exit(f"missing file: {clip}")
        ref = str(clip.relative_to(ROOT))
        print(f"row {cells[0]}: {ref}\ntitle: {body['snippet']['title']}")
        if a.dry_run:
            return
        with clip.open("rb") as f:
            r = requests.post(f"{base}/api/social/drafts",
                              headers={"Authorization": f"Bearer {DRAFTS_TOKEN.read_text().strip()}",
                                       "Accept": "application/json"},
                              data={"title": body["snippet"]["title"],
                                    "body": meta_caption(body["snippet"]["description"]) if meta else body["snippet"]["description"],
                                    "external_ref": ref,
                                    "platforms[]": ["instagram", "facebook"] if meta else ["youtube"]},
                              files={"video": (clip.name, f, "video/mp4")}, timeout=600)
        if r.status_code not in (200, 201):
            sys.exit(f"admin returned {r.status_code}: {r.text[:300]}")
        res = r.json()
        posts = res.get("posts", [res])
        for post in posts:
            print(f"admin draft #{post['id']} {post.get('platform', '')} {post['status']} {post.get('admin_url', '')}")
        lines = SCHEDULE.read_text(encoding="utf-8").split("\n")
        cells[col] = "admin " + ",".join(f"#{p['id']}" for p in posts)
        lines[line_no] = "| " + " | ".join(cells) + " |"
        SCHEDULE.write_text("\n".join(lines), encoding="utf-8")
        pushed_arch = c_arch(cells)
        if not a.all:
            return


def cmd_status(a):
    r = service().videos().list(part="status,processingDetails", id=a.video_id).execute()
    print(json.dumps(r.get("items", []), indent=1))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth")
    n = sub.add_parser("next")
    n.add_argument("--music", action="store_true", help="upload the <id>-music.mp4 version")
    n.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    n.add_argument("--dry-run", action="store_true")
    n.add_argument("--force", action="store_true", help="ignore the one-per-day guard")
    d = sub.add_parser("push-draft")
    d.add_argument("--all", action="store_true", help="push every cleared draft, not just one")
    d.add_argument("--dry-run", action="store_true")
    m = sub.add_parser("push-meta")
    m.add_argument("--all", action="store_true", help="push every cleared short, not just one")
    m.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("video_id")
    a = p.parse_args()
    if a.cmd == "auth":
        credentials(interactive=True)
        ch = service().channels().list(part="snippet", mine=True).execute()
        for c in ch.get("items", []):
            print(f"signed in to channel: {c['snippet']['title']} ({c['snippet'].get('customUrl', '')})")
    elif a.cmd == "next":
        cmd_next(a)
    elif a.cmd == "push-draft":
        cmd_push_draft(a)
    elif a.cmd == "push-meta":
        cmd_push_draft(a, meta=True)
    else:
        cmd_status(a)


if __name__ == "__main__":
    main()
