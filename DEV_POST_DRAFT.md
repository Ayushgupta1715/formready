---
title: "FormReady: An OpenClaw Agent That Keeps Your Exam, Job & Visa Forms 'Ready' — Even After Notice Corrigenda"
published: false
description: "A 100% local, privacy-first OpenClaw agent that reads official notices, validates & auto-fixes photos/signatures locally, and alerts you when a corrigendum breaks your readiness."
tags: openclawchallenge, ai, python, privacy
---

*This is a submission for the [OpenClaw Challenge: Round 2](https://dev.to/challenges/openclaw-2026-12-16) — **All I Want for Clawmas** track.*

## What I Built

Every year, thousands of exam, job, scholarship, and visa applications get delayed or rejected for one tiny mistake: a photo that is 6 KB too big, missing a 200 DPI tag, wrong aspect ratio, or a background rule that changed in a late corrigendum PDF.

Worse, most people panic and upload their passport photos and signatures to random ad-filled online compressor websites.

**FormReady** is a **100% local, privacy-first OpenClaw agent** (plus a reusable ClawHub-ready skill) built around four principles:
1. **Read the official notice** (`.txt`, `.md`, `.html`, `.pdf`, or live `http(s)` URL — plus global presets for US Passport 2×2 in, Schengen Visa 35×45 mm, SSC, and UPSC).
2. **Validate & auto-fix locally** with Pillow — converting format, applying EXIF rotation, smart-cropping/padding dimensions, embedding DPI, and binary-searching JPEG quality to hit an exact `min–max KB` window without ever overwriting your original file.
3. **Be honest when a fix isn't safe.** Blurry photos (Laplacian variance check after border-padding trim) and dark/cluttered backgrounds are flagged as `RETAKE_REQUIRED` instead of quietly mangling your face.
4. **Watch the notice autonomously.** Via OpenClaw's `HEARTBEAT.md` / `Cron`, FormReady polls watched notices, prints `NO_REPLY` when nothing changed, and fires an immediate `READY → NOT_READY` alert with the exact rule diff and freshly staged auto-fixes the moment a corrigendum lands.

## Demo

{% embed https://youtu.be/bZBjJkPGL9k %}

*(Watch on YouTube: https://youtu.be/bZBjJkPGL9k)*

### Screenshots

#### 1. Initial Audit — Raw PNG Flagged `NOT READY` (Originals Untouched)
![FormReady initial notice audit flagging wrong format, size, dimensions, and missing DPI](https://raw.githubusercontent.com/Ayushgupta1715/formready/main/demo/screenshots/01_enroll_not_ready.png)

#### 2. Local Auto-Fix + Pixel-Aligned Before/After Wipe Slider
![FormReady local auto-fix with interactive Before/After wipe slider and exact metrics](https://raw.githubusercontent.com/Ayushgupta1715/formready/main/demo/screenshots/02_autofix_wipe_slider.png)

#### 3. Quiet `NO_REPLY` Heartbeat → Live **Corrigendum #2** Alert & Line-by-Line Diff
![FormReady detecting Corrigendum #2, showing NO_REPLY silence, READY to NOT READY transition, and red/green notice diff](https://raw.githubusercontent.com/Ayushgupta1715/formready/main/demo/screenshots/03_corrigendum_alert_diff.png)

#### 4. Honest Guardrail — Refuses to Fake Blurry Photos (US Passport 2×2 in Preset)
![FormReady honestly refusing a blurry US Passport photo and flagging RETAKE REQUIRED](https://raw.githubusercontent.com/Ayushgupta1715/formready/main/demo/screenshots/04_honest_guardrail_blurry.png)

Key moments shown in the video:
- Enrolling `ssc-2026` Notice v1 with a wrong-format PNG photo, raw PNG signature, and mock ID PDF → `NOT READY`.
- Running local auto-fix + approval gate → `READY` (originals stay untouched).
- Heartbeat check while unchanged → `NO_REPLY` (zero spam).
- Dropping **Corrigendum #2** (tightening photo limit from `50–100 KB` → `20–50 KB` and making white background mandatory + extending deadline) → proactive `READY → NOT_READY` alert with freshly staged photo ready for approval.
- Honest guardrails catching a blurry photo (`sharpness: 2.2` vs `>= 42`) and a dark-background photo on the **US Passport 2×2 in** preset.

## Code & ClawHub Skill

- **Live Web Demo (Vercel):** `https://formready-theta.vercel.app` *(try the Before/After wipe slider, `NO_REPLY` heartbeat, and Corrigendum #2 simulation directly in your browser — zero install needed!)*
- **GitHub Repository:** `https://github.com/Ayushgupta1715/formready`
- **ClawHub Skill:** `skills/formready/SKILL.md` *(ready for ClawHub publishing)*
- **Interactive Local Workbench:** `python demo/web_app.py` *(opens `http://127.0.0.1:8080` with a Before/After wipe slider, line-by-line notice diff, tool trace, and a 1-click guided walkthrough mirroring OpenClaw's workflow — zero API keys required)*
- **CLI Demo Command:** `python demo/run_demo.py` (uses synthetic demo assets — zero real personal data)

## How OpenClaw Powers This (Not Just a Python Wrapper)

| OpenClaw File | Role in FormReady |
|---|---|
| `SOUL.md` | Enforces calm, strict, privacy-first behavior and honest `RETAKE_REQUIRED` refusals |
| `AGENTS.md` | Enforces non-destructive staging + explicit human approval gate before promoting files |
| `HEARTBEAT.md` | Runs `formready watch-check --all --auto-stage --quiet-if-clean` and returns `NO_REPLY` when clean |
| `MEMORY.md` | Tracks active forms, confirmed corrigendum transitions, and notification preferences |
| `skills/formready/SKILL.md` | Exposes reusable CLI commands installable via ClawHub |

## Engineering Highlights & What Caught Us During Testing

- **Fixing a real blur-detection bug:** My first discrete Laplacian check returned a score of `226.0` even for a heavily blurred image (`GaussianBlur(radius=10)`) because `ImageFilter.Kernel` edge-padding contrasted against `offset=128`! Cropping the 2-pixel border immediately fixed the signal: crisp portrait `696.7` vs. slightly blurry `23.1` vs. heavily blurry `1.9`.
- **Non-destructive staging:** Originals are never edited; fixed files live in `vault/staged/<form_id>/` until explicitly approved into `vault/approved/<form_id>/`.
- **Deterministic notice diffing:** SHA-256 detects any change; semantic field diffing tells you *exactly* what changed (`photo max KB: 100.0 → 50.0`, `deadline: 2027-01-15 → 2027-01-22`).
- **Verified with pytest:** All 6 unit/integration tests pass cleanly in ~2.6s with zero warnings.

## Honest Limitations

- Regex-based parsing favors predictability and zero hallucination over handling arbitrary scanned image-only PDFs; low-confidence notices prompt the user to confirm rules or pick a preset.
- Does not auto-submit forms or touch portal credentials/payments by design.
- The local web workbench (`demo/web_app.py`) mirrors OpenClaw's messaging & `HEARTBEAT.md` workflow locally so judges can explore every state without external API keys; copy `SOUL.md`, `AGENTS.md`, `HEARTBEAT.md`, `MEMORY.md`, and `skills/formready/` into `~/.openclaw/workspace/` to run inside a live OpenClaw Gateway.
- Synthetic demo assets are generated locally in `demo/generate_demo_assets.py` so nobody needs to commit real IDs or photos.

---

*Built with Python, Pillow, optional pypdf, and OpenClaw.*
