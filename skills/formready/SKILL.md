---
name: formready
description: Local, privacy-first exam, job, visa, and passport form readiness checker. Parses official notice rules, validates photos/signatures/ID PDFs, auto-fixes technical constraints without uploading files, and watches notices for corrigendum changes.
metadata:
  openclaw:
    emoji: "📋"
    requires:
      bins: ["python"]
---

# FormReady Skill

Use this skill whenever the user wants to:
- Check if their passport photo, signature, or ID PDF meets an exam, job, visa, or passport notice requirement.
- Automatically resize, crop, convert, adjust DPI, or compress images to an exact min/max KB range **100% locally**.
- Monitor an official notice (file or URL) for corrigendum updates and get alerted if their form drops from `READY` to `NOT READY`.

## Safety & Privacy Rules
- All processing runs **locally** on the user's machine. Never upload personal images or PDFs to external compressors.
- Never overwrite original user files. Always write auto-fixed outputs to `vault/staged/<form_id>/`.
- Never claim a blurry or busy-background photo is compliant — report `RETAKE_REQUIRED` honestly.
- Require explicit user confirmation before running `formready approve`.

## Commands

List built-in global presets (SSC, UPSC, US Passport/Visa, Schengen Visa):
```bash
formready list-presets
```

Enroll a form and save its initial notice snapshot:
```bash
formready watch-add --id <form_id> --notice <path_or_url> --photo <photo_path> --signature <sig_path> --id-doc <pdf_path>
```

Enroll using a built-in preset instead of a notice file:
```bash
formready watch-add --id <form_id> --preset us-passport --photo <photo_path>
```

Run a full readiness audit (outputs Telegram-friendly card or JSON):
```bash
formready audit --id <form_id> --format telegram
formready audit --id <form_id> --format json
```

Auto-fix all technically fixable issues into `vault/staged/<form_id>/`:
```bash
formready fix --id <form_id>
```

Check watched notices for rule updates / corrigenda (use in `HEARTBEAT.md` or `cron`):
```bash
formready watch-check --all --auto-stage --format telegram --quiet-if-clean
```

Promote approved staged fixes into the active vault (after user confirmation only):
```bash
formready approve --id <form_id>
```

Show vault summary:
```bash
formready status
```
