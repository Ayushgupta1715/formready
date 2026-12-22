# Wiring FormReady into OpenClaw Heartbeat & Cron

Copy this repository (or `skills/formready/`) into your OpenClaw workspace:

```bash
cp -r skills/formready ~/.openclaw/workspace/skills/
cp SOUL.md AGENTS.md HEARTBEAT.md MEMORY.md ~/.openclaw/workspace/
pip install -e .
```

## Option A — Ambient Heartbeat (Recommended)
OpenClaw automatically reads `HEARTBEAT.md` on every heartbeat tick.
Because `formready watch-check --all --auto-stage --quiet-if-clean` prints `NO_REPLY` when nothing changed, you get proactive monitoring with near-zero noise and minimal token usage.

## Option B — Exact Daily Cron Check (e.g., 9:00 AM IST)
```bash
openclaw cron add \
  --name "formready-morning-check" \
  --cron "0 9 * * *" \
  --message "Run formready watch-check --all --auto-stage --format telegram --quiet-if-clean. If output is NO_REPLY stay silent; otherwise send the full corrigendum alert and ask before approving staged files."
```

## Option C — Publish as a Reusable ClawHub Skill
```bash
clawhub skill publish ./skills/formready
```
