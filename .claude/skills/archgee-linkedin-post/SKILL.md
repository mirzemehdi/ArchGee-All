---
name: archgee-linkedin-post
description: Make the next ArchGee LinkedIn post (text, first comment, Mirza's repost line and a visual) from an existing ArchGee blog post or tool, in Mirza's voice, and keep the LinkedIn tracker up to date. Use when working on ArchGee and Mirza says "give me the next LinkedIn post", "LinkedIn post", "linkedin carousel", "post for the page", or says a post was shared or posted (then log it). Also for ArchGee LinkedIn articles and comment replies.
---

# Next ArchGee LinkedIn post

Repo: `/Users/mirzemehdi/Documents/SAAS/ArchGee-All/ArchGee-Website` (below: `WEB`). Everything LinkedIn lives in `WEB/docs/linkedin/`. Read `plan.md` (how we post) and `tracker.md` (what's posted, what's queued) first. They win over this file if they disagree.

## What Mirza wants (learned the hard way, 2026-12-05/06)

- **Built from what ArchGee already has**: a blog post (`WEB/blog-content/posts/*.mdx`), a free tool (`/tools/*`), an AI tool, the tools directory. Not fresh salary/data dumps; he found those outdated.
- **Engaging and human.** He rejected drafts as "robotic", "AI written" and "adsy" three times. What finally worked: *"Every architect has been asked to 'just quickly draw' a friend's kitchen extension."* An everyday moment, short lines, one point, an easy question at the end.
- **Not salesy.** ArchGee appears only in the first comment, as a link. No "follow us", no product pitch in the body.
- **Variety of formats** (table in `plan.md` section 3): text + image, carousel, AI tip, tool demo, poll, data image, video, article.

## Steps

1. **Pick the source.** Take the top line of the queue in `tracker.md` unless Mirza named something. Check the "Posted" table: no source again within 3 weeks unless the format differs, and don't repeat the last post's format. If the queue is thin, look at the best Google pages: `git -C WEB fetch -q origin claude/automation`, then read `data/snapshots/<LATEST>/gsc_pages_28d.csv` from that branch with `git show`, and pick `/blog/` or `/tools/` pages with the most clicks that aren't used yet.
2. **Read the source** (the `.mdx`, or the tool's blade view in `WEB/resources/views/tools/`). Pull out one idea and the source's own figures. Quote figures as the guide's ("our guide puts it at..."), never as fact you checked.
3. **Find the angle**: a moment architects and designers recognise (late-night requests, unpaid overtime, CVs listing every program, Revit crashing, being asked to "just" do something), a plain opinion, or a small surprise. Never invent a story, friend, client or number.
4. **Write the post**, 80 to 180 words:
   - First line is the hook (the moment or opinion). Don't open with a question.
   - One point. Short paragraphs. Contractions. Uneven sentence lengths.
   - Last line: a question people can answer from their own experience.
   - 1 or 2 hashtags at the end (#architecture, #interiordesign, #BIM, #architecturestudent, #AIarchitecture).
   - Banned: em dash, en dash, " -- "; unlock, seamless, leverage, elevate, empower, journey, navigate (as a metaphor), game-changer, delve, curated, effortless, transform; "It's not X, it's Y"; "Whether you're"; "Here's why/how"; colon reveals ("The catch:"); neat three-beat rhythms; "everything you need"; "on this page we'll post"; "follow for more"; "comment X and we'll send you...".
5. **First comment** (posted by the page): one line on what the link gives, then the URL with `?utm_source=linkedin&utm_medium=social&utm_campaign=li-<short-name>`. Check the URL returns 200 (`curl -s -o /dev/null -w "%{http_code}" <url>`).
6. **Mirza's repost line**: one short sentence. If it claims something about him ("I've been asked..."), add "only use if true".
7. **Check the copy**: write the post to a scratch file and run `python3 /Users/mirzemehdi/.claude/app-army/factory/skills/copy-check/scripts/copy-check.py <file>`. It must be clean. Then read it aloud and fix anything with a tidy rhythm.
8. **Make the visual** (1080 x 1350):
   - Branded list, stat or carousel: add a block at the end of `WEB/docs/linkedin/assets/src/build.py` using `cover()`, `items()`, `note()`, `stat()` or `bars()`, then `python3 build.py <name>` renders only that one into `assets/posts/`. Several slides make a PDF carousel; one makes a PNG.
   - Relatable scene (chat message, sketch, sticky note): a standalone HTML in `assets/src/html/`, like `b1-quick-draw.html` (trace-paper background, Poppins + Caveat), rendered with `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu --hide-scrollbars --virtual-time-budget=5000 --window-size=1080,1350 --screenshot=<out.png> file://<html>`.
   - Brand: orange #FF9228, dark #1E222B, Poppins. Small ArchGee logo and archgee.com in the footer, nothing more.
   - Open the PNG or PDF and look at it: no overlaps, text at least 28 px, nothing cut off. Fix and re-render.
   - Name files `b<n>-<slug>.png` or `.pdf`.
9. **Hand over** in this order: the image (send it with SendUserFile), the post text, the first comment, Mirza's line, and 2 reply templates that ask a follow-up question. Keep the message short.
10. **When Mirza says it's posted or shared**: move it from the queue to the top of the "Posted" table in `tracker.md` with date, format, source and visual. Commit only if he asks.

## Data posts (occasional)

Only figures from ArchGee's own data or the live site. Salary: `SalaryBenchmarkService` cells with n >= 20, read with `php artisan tinker` on prod over SSH (details in the memory file `dokploy_env_and_disk.md`), read-only. Job counts: read "X jobs found" off the live page on the day. Hand-pick roles for lists (drop aircraft or car interiors and other off-topic ads). Never write to prod.

## Other LinkedIn work

- **Carousel from a blog post**: 6 to 10 slides. A cover with the hook, one item per slide (what it is, what the guide says it pays or does, its honest downside), the blog link only on the last slide.
- **Article** (page newsletter): a 400 to 700 word rewrite from a new angle, never a paste of the blog post (LinkedIn has no canonical tag). Cover 1920 x 1080.
- **Never**: engagement-bait posts, auto-DM or comment tools, fake or CV-collecting job listings. A page can't DM people first.
