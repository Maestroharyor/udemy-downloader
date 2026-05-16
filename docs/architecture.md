# Architecture

This document is a thin index pointing at the source-of-truth specs:

- **Full v4 spec:** `/home/maestro/Downloads/spec-v4.md` — architectural principles, state machines, DTO layer, event bus, database concurrency model.
- **MVP plan:** `/home/maestro/.claude/plans/okay-so-i-want-clever-alpaca.md` — Phase 1+2 implementation plan with locked decisions, milestones, and verification.

## Layer rules (spec §5)

Enforced by `import-linter` (`pyproject.toml [tool.importlinter]`). Higher layers may import lower layers; never the reverse.

```
web                 ← FastAPI routes, Jinja templates
engine              ← worker pool, pipeline stages
services            ← orchestration; the only layer routes/workers may call
providers | db      ← adapters and repositories; same level, never call each other
state | crypto | config
events              ← in-process pub/sub; pure transport
dtos | utils        ← bottom; stdlib only
```

Specific rules called out by the contracts:

- **Adapters never touch repositories, services, or web.** Adapters return DTOs; the service layer calls adapters and then writes via repositories.
- **Workers go through services, never repositories or adapter modules directly.** Spec §5 + plan correction #2.
- **Event bus depends only on DTOs.** Pure transport.
- **DTOs depend only on stdlib.** Provider response shapes never leak above the adapter layer.

## Path resolution

Everything the app owns lives under `${STORAGE_ROOT}` (default `./storage`):

```
${STORAGE_ROOT}/
├── courses/{provider}/{slug}/...
├── temp/{download_id}/...
├── logs/
└── .app/
    ├── app.db
    ├── keyfile         # mode 0600 on Unix; restrictive ACL on Windows
    ├── endpoint_registry.json
    └── config.json
```

Never `~/.config/`, never `~/Library/Application Support/`, never `%APPDATA%`. One root keeps backup, uninstall, and "move my library" flows trivial.
