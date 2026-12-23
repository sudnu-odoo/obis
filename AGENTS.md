# Development conventions

Odoo AI Desktop is the Python rewrite of the Rust proof of concept in
`../odoo-dev-specs`. When behaviour is unclear, the Rust app is the reference.
See `docs/PLAN.md`, `docs/FEATURES.md` and `docs/BASELINE.md`.

## Architecture

- `src/odoo_ai/app`: window, local server, commands (one module per UI area in
  `app/commands/`). Commands only translate between the UI and the feature
  packages; they hold no business rules.
- `src/odoo_ai/core`: workspace, projects, sessions, chat, AI assistants, skills.
- `src/odoo_ai/runtime`: Odoo sources, GitHub, Docker, databases.
- `src/odoo_ai/excalidraw`, `src/odoo_ai/mcp`: drawings and the AI's tools.
- Feature packages never import from `app`. Files and folders are located only in
  `odoo_ai/paths.py`.
- The UI's types in `ui/src/lib/bindings` are the contract: Python models must
  serialize to exactly those shapes (pydantic aliases where needed).
- Keep blocking work (files, processes, Docker, network) out of the event loop:
  plain functions run in worker threads; long work reports through `ctx.bus.emit`.

## Code

- Follow the clean-code and a-philosophy-of-software-design skills: deep modules
  with small interfaces, precise names, small functions, no flag arguments.
- Comments only for rationale, constraints and non-obvious decisions. No
  narration, no commented-out code.
- Type hints everywhere; pydantic models at boundaries, dataclasses inside.

## Tests and checks

- Port the Rust tests of a piece before or with the piece; recorded fixtures in
  `tests/fixtures` are shared with the Rust app.
- Test behaviour through public functions, not private helpers.
- `make check` runs everything; live tests (`-m live`) contact real services.

## Interface text

- Sentence case; plain words for non-technical users. Never mention Docker,
  Git, SSH or Python in user-facing messages unless there is no other way.
