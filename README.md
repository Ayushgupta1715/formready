# 📋 FormReady — Autonomous Exam, Job & Visa Document Readiness Agent

> **Never lose an exam seat, job application, or visa slot over a 10 KB photo mistake or a silent corrigendum.**

**FormReady** is a **100% local, privacy-first OpenClaw agent** (and ClawHub-ready skill) that reads official exam/job/visa notices, validates your photos, signatures, and ID PDFs, auto-fixes technical mismatches *without uploading your documents anywhere*, and keeps watching the notice for last-minute changes.

Built for **OpenClaw Challenge: Round 2** — Track: **All I Want for Clawmas** (`#openclawchallenge`).

**🌐 Live Interactive Demo:** https://formready-theta.vercel.app  
**▶️ Watch the Demo Video:** https://youtu.be/bZBjJkPGL9k

![FormReady Corrigendum #2 detection, Before/After wipe slider, and live line diff](https://raw.githubusercontent.com/Ayushgupta1715/formready/main/demo/screenshots/03_corrigendum_alert_diff.png)

---

## Why FormReady? (Not Another Online Photo Compressor)

- **100% Local & Private:** Your passport photo, signature, and government ID PDF never leave your machine. No shady ad-filled web compressors.
- **Autonomous Corrigendum Watcher (`HEARTBEAT.md` + `Cron`):** When an official notice quietly updates (e.g., *Photo max size drops from 100 KB → 50 KB* or *white background becomes mandatory*), FormReady detects the rule diff, re-audits your saved vault, stages compliant fixes, and alerts you — before deadline day.
- **Silent When Nothing Changed:** Follows OpenClaw's `NO_REPLY` heartbeat contract so you never get spammed.
- **Honest Guardrails (Never Fakes Compliance):** Automatically fixes format, EXIF rotation, aspect ratio, pixel dimensions, DPI, and KB size ranges. Explicitly **refuses** to fake blurry photos or cut out busy/dark backgrounds — flagging them as `RETAKE_REQUIRED` instead.
- **Non-Destructive Staging + Approval Gate:** Originals are never overwritten. Fixed copies go to `vault/staged/<form_id>/` until you run `formready approve`.
- **Works Globally:** Built-in presets for **SSC Exam**, **UPSC Exam**, **US Passport / Visa (2×2 in)**, and **Schengen Visa (35×45 mm)**, plus custom `.txt`, `.md`, `.html`, `.pdf`, or live `http(s)` notice URLs.

---

## Architecture

```mermaid
flowchart TD
    A["Official Notice (.txt/.md/.html/.pdf/URL)"] --> B["Notice Parser (notice_parser.py)"]
    B --> C["Local Vault (vault/state.json + SHA-256 snapshot)"]
    D["User Docs (Photo, Signature, ID PDF)"] --> E["Local Validator (Pillow + pypdf)"]
    C --> E
    E -->|"Technical mismatch"| F["Non-Destructive Auto-Fixer (vault/staged/)"]
    E -->|"Blurry / Dark BG / Corrupt"| G["RETAKE_REQUIRED (honest refusal)"]
    H["OpenClaw HEARTBEAT.md / Cron"] --> I["watch-check (watcher.py)"]
    I -->|"No change"| J["NO_REPLY (silent)"]
    I -->|"Corrigendum detected"| K["Semantic Rule Diff + Re-Audit"]
    K -->|"READY -> NOT_READY"| F
    F --> L["Telegram / Discord Alert + Approval Gate"]
```

---

## Quickstart (Runs in 5 Seconds)

```bash
# 1. Install minimal dependency (pypdf optional for PDF notices/ID inspection)
pip install -e ".[pdf,dev]"

# 2. Run the interactive local web workbench (Before/After wipe slider, Notice diff & Tool trace)
python demo/web_app.py
# -> open http://127.0.0.1:8080 and click "Play Guided Walkthrough"

# 3. Or run the full CLI end-to-end demo (no real personal files needed!)
python demo/run_demo.py

# 4. Run automated tests
pytest -v
```

### Simulate a Live HTTP Notice Changing Mid-Application
```bash
# Terminal 1: Start mock notice server serving v1
python demo/run_mock_server.py --version v1

# Terminal 2: Enroll live URL & fix
formready watch-add --id my-exam --notice http://127.0.0.1:8787/notice.txt \
  --photo demo/assets/photo_oversized_wrong_format.png \
  --signature demo/assets/signature_raw.png \
  --id-doc demo/assets/mock_id_proof.pdf
formready fix --id my-exam
formready approve --id my-exam

# Terminal 1: Stop server, restart with Corrigendum #2
python demo/run_mock_server.py --version v2

# Terminal 2: Heartbeat check catches the live change!
formready watch-check --all --auto-stage --quiet-if-clean
```

---

## OpenClaw Integration

This repository ships ready-to-use OpenClaw workspace files and a ClawHub-ready skill:

- [`SOUL.md`](SOUL.md) — Privacy-first, calm, strict persona
- [`AGENTS.md`](AGENTS.md) — Safe workflow, approval gates, and error boundaries
- [`HEARTBEAT.md`](HEARTBEAT.md) — Autonomous notice polling with `NO_REPLY` quiet mode
- [`MEMORY.md`](MEMORY.md) — Human-readable ledger of tracked forms and transitions
- [`skills/formready/SKILL.md`](skills/formready/SKILL.md) — ClawHub skill package definition
- [`scripts/create_cron_example.md`](scripts/create_cron_example.md) — Exact `openclaw cron` & `clawhub skill publish` commands

---

## CLI Reference

| Command | Description |
|---|---|
| `formready list-presets` | Show built-in SSC, UPSC, US Passport, and Schengen Visa presets |
| `formready watch-add --id <id> --notice <path\|url> ...` | Enroll a form, parse notice rules, snapshot hash, and run initial audit |
| `formready audit --id <id>` | Re-validate all documents (`--format telegram\|json`) |
| `formready fix --id <id>` | Auto-fix technical issues into `vault/staged/<id>/` (originals untouched) |
| `formready approve --id <id>` | Promote staged files into `vault/approved/<id>/` after manual review |
| `formready watch-check --all --auto-stage --quiet-if-clean` | Poll watched notices, diff rules, stage fixes, or print `NO_REPLY` |
| `formready status` | Print vault summary |

---

## What FormReady Fixes vs. What It Refuses

| Check | Auto-Fixed Locally? | Why |
|---|---|---|
| Format (`PNG`/`RGBA` → `RGB JPEG`) | ✅ Yes | Safe lossless format conversion |
| EXIF Orientation | ✅ Yes | Pure metadata rotation correction |
| Dimensions & Aspect Ratio | ✅ Yes | Smart upper-weighted crop (photos) / white pad (signatures) |
| DPI Metadata Tag | ✅ Yes | Embeds exact target DPI |
| File Size (`min–max KB`) | ✅ Yes | Binary-search JPEG quality tuning (+ valid COM padding if below floor) |
| Blurry / Out-of-focus Photo | ⛔ Refused | Discrete Laplacian variance check flags `RETAKE_REQUIRED` |
| Dark / Cluttered Background | ⛔ Refused | Border-strip RGB luma/chroma check avoids mangling your face |
| Encrypted / Multi-page ID PDF | ⛔ Refused | Reports exact page count & lock status for safe manual re-export |

---

## Honest Limitations & Trade-Offs

- **Rule Parsing:** Notice parsing uses deterministic sectioning & regex rules for speed, transparency, and zero hallucination. Scanned image-only PDFs or unusually worded tables report `confidence: low/medium` and ask the user to confirm rules or select a preset.
- **No Auto-Submission:** By design, FormReady never logs into government portals, submits forms, or handles payment fees.
- **Privacy Guarantee:** Local `vault/`, `demo/assets/`, and `demo/live_notice/` are excluded via `.gitignore`.

## License
MIT
