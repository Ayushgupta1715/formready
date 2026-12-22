# HEARTBEAT.md — FormReady Ambient Monitor

Every heartbeat cycle, execute the local notice watcher across all enrolled forms:

```bash
formready watch-check --all --auto-stage --format telegram --quiet-if-clean
```

## Decision Rules
- If the command exits with code `0` and prints `NO_REPLY` (no notice hash change, no rule change, no new `NOT READY` status):
  - Reply strictly with **`NO_REPLY`**. Do not message the user.
- If the command prints a corrigendum alert or deadline warning (e.g., deadline within 72 hours):
  - Send the formatted alert immediately to the user's primary chat channel (Telegram / Discord / WhatsApp).
  - Highlight whether status dropped from `READY` to `NOT READY`.
  - Include exact staged file paths for any auto-fixed documents and ask for approval before promoting them to the vault.
  - Append a brief dated entry under **Recent Transitions** in `MEMORY.md`.
- If a URL fetch fails transiently:
  - Record the attempt and stay quiet unless the same notice fails 3 consecutive cycles.
