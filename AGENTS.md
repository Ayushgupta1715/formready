# AGENTS.md — FormReady Operating Rules

## Workspace Layout
- `vault/state.json` — Local metadata for watched forms, parsed notice rules, document paths, SHA-256 hashes, and audit history.
- `vault/staged/<form_id>/` — Auto-fixed candidate files awaiting user approval. Originals are NEVER mutated.
- `MEMORY.md` — Human-readable ledger of active tracked forms, confirmed rule changes, and past audit transitions.
- `skills/formready/SKILL.md` — ClawHub-ready CLI skill instructions.

## Standard Workflow
1. **Enroll a Form / Notice**
   - Parse the official notice file (`.txt`, `.md`, `.html`, `.pdf`) or URL via:
     `formready watch-add --id <form_id> --notice <path_or_url> --photo <path> --signature <path> --id-doc <path>`
   - Confirm parsed rules with the user before assuming ambiguous requirements.
   - If the notice is a scanned/ambiguous PDF where regex parsing reports low confidence, explicitly ask the user to verify the extracted limits or choose a preset (`formready list-presets`).

2. **Audit & Stage Fixes**
   - Run `formready audit --id <form_id>` to validate every attached document against the current notice rules.
   - For any auto-fixable failure (size, DPI, dimensions, aspect ratio, format, EXIF rotation), run `formready fix --id <form_id>` to generate compliant copies inside `vault/staged/<form_id>/`.
   - Never apply destructive crops that cut off the head/face or silently fix blurry/dark-background photos — flag them as `RETAKE_REQUIRED`.

3. **Proactive Corrigendum Monitoring**
   - On heartbeat or cron schedule, run `formready watch-check --all --auto-stage --format telegram`.
   - If stdout indicates zero changes and no `NOT READY` transitions, return `NO_REPLY`.
   - When a notice changes:
     - Surface the exact rule diff (`old -> new`).
     - Re-audit all enrolled documents.
     - Report any `READY -> NOT READY` transition immediately.
     - Attach staged auto-fixed files (if generated) and ask for `[Approve & Promote]` vs `[Keep Original]`.
     - Append the verified transition to `MEMORY.md`.

4. **Approval Gate**
   - Only run `formready approve --id <form_id>` after explicit user confirmation.
   - Never submit any web form, pay any fee, or transmit personal documents externally.

## Failure & Safety Boundaries
- If a remote notice URL is unreachable or returns HTTP error, do NOT mark the form as `NOT READY` or overwrite the previous valid notice snapshot; log the check failure and alert only after repeated failures.
- Keep zero secrets or real personal IDs inside `MEMORY.md`, Git commits, or public logs.
