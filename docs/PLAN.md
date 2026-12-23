# Odoo AI Desktop: rewrite plan

Odoo AI Desktop is the new name for Odoo Dev Specs. This plan covers
rewriting it from Rust to Python. The Rust app in `odoo-dev-specs` stays
untouched and serves as the reference: whenever we are unsure how something
should behave, the answer is "like the Rust app does".

Status: **draft for review**. No code is written until this plan is approved.

---

## 1. Goal

A business user (not a developer) can:

1. install one `.deb` file on Ubuntu 22.04, 24.04 or 26.04,
2. click the **Odoo AI Desktop** icon,
3. sign in once to GitHub and once to their AI assistant,
4. start writing specs right away.

They never have to understand Git, SSH, Python, PostgreSQL or Docker.

Maintainers who know Odoo and Python, but not Rust, can maintain the app.

## 2. What we agreed

| Topic | Decision |
| --- | --- |
| Scope | Everything the current app does, in the first release. |
| Data | We start with empty data and import nothing from the old app. |
| App window | A desktop window. Opening an Odoo database still opens the normal browser, as today. |
| Engine | Odoo and PostgreSQL run in Docker. The user never sees Docker. |
| User interface | The React code is copied over. Only the layer that talks to the backend is rewritten. |
| Odoo source | Enterprise is included. The user signs in to GitHub once, using a code shown inside the app ("Copy code & open GitHub"). Downloads use HTTPS, not SSH. |
| First launch | The app opens immediately. Odoo 20.0 downloads in the background, and other versions download when someone first picks them. |
| Existing folders | **Advanced** setting: use any Odoo source folder already on the laptop. |
| AI assistants | Claude Code and Antigravity. The design leaves room for ChatGPT, which comes after the rewrite. |
| Updates | The app checks for new versions and offers **Update now**. |
| Publishing | Private repository. The project owner handles it. |

## 3. How the new app is built (plain language)

```
┌──────────────────────── the user's laptop ─────────────────────────┐
│                                                                    │
│  Odoo AI Desktop (one program, written in Python)                  │
│  ┌──────────────────────┐    ┌──────────────────────────────────┐  │
│  │ Window (React UI,     │◄──►│ Backend (Python)                 │  │
│  │ copied from today)    │    │ projects, chats, specs, setup    │  │
│  └──────────────────────┘    │ talks to the AI assistant        │  │
│                              │ takes Odoo screenshots           │  │
│                              └───────┬──────────────────────────┘  │
│                                      │ starts / stops              │
│                     ┌────────────────▼─────────────────┐           │
│                     │ Docker (hidden)                   │           │
│                     │  • PostgreSQL (all databases)     │           │
│                     │  • Odoo 20.0, 19.0 … one per      │           │
│                     │    version, started on demand     │           │
│                     └───────────────────────────────────┘           │
│                                                                    │
│  Odoo source code (Community + Enterprise) is kept in the app's    │
│  own folder, so the AI can read it and Odoo can run from it.       │
└────────────────────────────────────────────────────────────────────┘
```

Why this shape:

- **Docker runs Odoo, not the app.** Every Odoo version gets the exact
  Python and libraries it needs, whatever the Ubuntu version. This removes
  the hardest part of today's setup: installing PostgreSQL and Python
  packages, which also breaks on newer Ubuntu releases.
- **The app itself runs normally on the laptop.** Its window, the AI
  assistant's login, and opening Odoo in the browser all keep working the
  way they do today. Putting a desktop window inside Docker is fragile.
- **The Odoo source stays on the laptop, not inside Docker.** The AI
  assistant needs to read it, and Odoo needs to run it, so it is shared
  with the Odoo containers instead of copied into them.
- **The Odoo images we publish contain no Enterprise code.** They only
  contain Python and Odoo's libraries. Enterprise code arrives through the
  user's own GitHub sign-in, so the images can be shared freely.

### What an "Odoo image" is

An image is a ready-made box holding the tools one Odoo version needs: the
right Python, Odoo's libraries, and wkhtmltopdf for PDFs. There is one box
per version, so the laptop's Ubuntu version doesn't matter. The box holds
**no Odoo code**. The source (Community and Enterprise) is downloaded
separately with the user's GitHub sign-in, kept on the laptop, and shown to
the box when Odoo starts. We write a small recipe per version, CI builds the
box, and it is stored online (for example in the private repository's
container storage) so the app can download it. Odoo's official images were
considered, but they bundle Community code and give us less control.

## 4. Technical choices

These choices are aimed at maintainers.

| Concern | Choice | Reason |
| --- | --- | --- |
| Language | Python 3.12, bundled inside the `.deb` (python-build-standalone) | Same Python on every Ubuntu version. The system Python is never touched. |
| Window | pywebview on Qt WebEngine (Chromium), installed with the app | The system GTK web engine cannot be loaded from the app's own Python, and differs between Ubuntu versions. Qt comes as a self-contained package (about 200 MB in the installer) and behaves the same everywhere. Decided 2026-12-23 during the build. |
| UI ↔ backend | Local FastAPI server on `127.0.0.1`, random port, secret token per launch. HTTP for calls, one WebSocket for live events. | This has the same shape as Tauri's `invoke` and `listen`. The functions in `ui/src/lib/api.ts` keep their names and types, so the rest of the UI stays unchanged. It can also be tested without a window. |
| Shared types | Pydantic models → JSON Schema → TypeScript types | Replaces Rust's `ts-rs`, so the UI and the backend cannot drift apart. |
| Diagram window | A second pywebview window | Same feature as today. |
| File pickers | pywebview's native dialogs | The app runs on the laptop, so native pickers still work. |
| Docker | Talked to through the Docker SDK for Python | One place in the code owns all container work. |
| PostgreSQL | One `postgres` container, data in a Docker volume | |
| Odoo runtime | One image per Odoo version (Python, libraries, wkhtmltopdf). The source and custom modules are mounted read-only. | |
| GitHub | The GitHub device-code sign-in, shown inside the app. The token is stored in the system keyring. Source is cloned shallow over HTTPS. | No terminal and no SSH key. Works on networks that block SSH. |
| Screenshots | Playwright with its own Chromium | Replaces `chromiumoxide`. |
| MCP tools for the AI | Official Python MCP SDK | Replaces the `specs-mcp` binary. It provides the same tools (`diagram_*`, `odoo_screenshots`, `odoo_views`, `odoo_model`, `odoo_where_used`, `spec_build`). |
| AI assistants | One module per provider, all following the same small contract (start turn, stream events, cancel, list models, login status) | Adding ChatGPT later means adding one module. |
| Tests | pytest for the backend. The existing Vitest UI tests are kept as they are. | |

### How the Rust parts map to Python

| Rust today (lines) | Python package | What it covers |
| --- | --- | --- |
| `odoo-runtime` (6.3k) | `odoo_ai/runtime` | Odoo sources, GitHub, databases, starting and stopping Odoo. It is rebuilt on Docker, so this part changes the most. |
| `specs-core` (12.1k) | `odoo_ai/core` | Workspace, projects, sessions, settings, attachments, skills, guides, AI providers, chat runner, usage. |
| `specs-mcp` (10.5k) | `odoo_ai/mcp` | MCP tools, spec plan and layout, screenshots, views, model graph. `graph_build.py` is already Python. |
| `excalidraw` (2.1k) | `odoo_ai/excalidraw` | Building Excalidraw drawings. |
| `src-tauri` (3.9k) | `odoo_ai/app` | Window, the 94 commands (now HTTP endpoints), events, setup, updates. |
| `ui` (18k) | `ui` | Copied. Only `lib/api.ts` and the small dialog helpers are rewritten. |

## 5. Installation and first launch

**Installing the `.deb`** (asks for the password once):

1. Installs Docker Engine if it is missing.
2. Adds the user to the `docker` group. The app's icon starts it in a way
   that works right away, without logging out and back in. This still has
   to be proven: see the risks in section 8.
3. Installs the app with its own Python, the UI and the Chromium used for
   screenshots.

**First launch:**

1. The window opens immediately, and the user can create projects.
2. A setup panel shows three steps, with friendly wording:
   - **AI assistant:** install it if missing, then **Log in**.
   - **GitHub:** **Copy code & open GitHub** → the user pastes the code →
     **Authorize** → done.
   - **Odoo 20.0:** downloads in the background with a progress bar
     (source, Odoo image, PostgreSQL).
3. While Odoo downloads, chatting works. Only screenshots and "open in
   Odoo" wait, with a clear "Odoo is still downloading" message.

**Settings → Odoo versions:** add, update or remove versions. **Advanced:**
use an existing folder on the laptop.

## 6. Order of work

Each phase ends with something we can run and check. The riskiest parts come
first, so surprises show up early.

### Phase 0: baseline and inventory
- Measure the Rust app (see section 7). These numbers become the bar the
  Python app must meet.
- Write the **feature checklist**: every command, MCP tool and screen in
  the Rust app. This becomes the definition of "everything the current app
  does".
- Take reference screenshots of every screen.

### Phase 1: prove the risky parts (small prototypes, then thrown away)
- Install the `.deb` on clean Ubuntu 22.04, 24.04 and 26.04 virtual
  machines, with Docker usable without logging out.
- Open a pywebview window on each one and check that Excalidraw renders
  and stays smooth.
- Use GitHub device sign-in plus an HTTPS clone of Enterprise.
- Start Odoo 20.0 in Docker from a mounted source folder and open it in the
  browser.

**Exit:** all four work on all three Ubuntu versions. If one fails, we stop
and decide together before going further.

### Phase 2: skeleton
- Python project, bundled Python, `.deb` build, CI.
- FastAPI and WebSocket backend, the copied React UI, and `api.ts` switched
  to HTTP.
- Window and diagram window open, and the UI loads with empty data.

### Phase 3: Odoo runtime on Docker
- Sources: download, update, remove, use an existing folder.
- Databases: create, start, stop, rename, duplicate, reset, delete, install
  modules, and run custom modules from project folders.
- Setup panel and progress events.

### Phase 4: core
- Workspace, projects, sessions, ordering and pinning, search, settings.
- Project context: instructions, files, Studio exports, module folders,
  memory.
- Attachments (PDF, XLSX, …), skills, guides.
- AI providers (Claude Code, Antigravity), chat runner, cancel, usage.

### Phase 5: MCP tools and specs
- Excalidraw building, spec plan, layout and validation.
- Odoo screenshots (Playwright), views, model graph, where-used.

### Phase 6: finishing
- Updates (**Update now**), rebranding (name, icon, texts).
- Go through the full feature checklist and compare every screen side by
  side with the Rust app.
- Install on the three clean Ubuntu machines once more, set up as a
  business user, and write a real spec.

## 7. Speed and memory baseline

Measured on the Rust app in Phase 0. Each item gets a Python budget, and a
phase is not done while it is over budget.

| Measurement | Why it matters | Starting budget for Python* |
| --- | --- | --- |
| Time until the window is usable | First impression | ≤ 2 s |
| Backend memory when idle, and during a long chat | Laptop comfort | ≤ 150 MB |
| `spec_build` on the largest real spec | The AI waits on it | ≤ 200 ms |
| Reading a long chat history (JSONL) | Opening a session | ≤ 300 ms |
| Session search across all projects | Typing feels instant | ≤ 100 ms |
| Diagram save and load | Autosave | ≤ 100 ms |

\*The budgets get adjusted once the Rust numbers are known. Most of the
waiting in this app is on the AI, Odoo and the network, none of which
depends on the backend's language. The expected gap is small.

## 8. How we make sure nothing breaks

- **The existing tests become the referee.** Before rewriting a piece, its
  Rust tests are rewritten as Python tests. The recorded AI conversations
  in `tests/fixtures` are reused file for file. The Python code is then
  written until those tests pass. This proves the new piece behaves like
  the old one.
- **The UI tests are kept as they are.** The React code is unchanged, so
  its tests still apply.
- **Side-by-side check.** At the end, every item on the feature checklist
  is ticked by using both apps.
- **Clean-machine test.** Each Ubuntu version is installed fresh, without
  developer tools.

## 9. Risks

| Risk | What we do |
| --- | --- |
| Docker needs a logout before the user can use it | Start the app under the `docker` group from its icon (`sg docker`). This is proven in Phase 1, with a fallback if it fails. |
| Excalidraw is slower in pywebview than in Tauri | Same WebKitGTK engine, so it is unlikely. It is still checked in Phase 1. |
| Ubuntu 26.04 changes something (WebKitGTK, Docker package) | Tested in Phase 1 and Phase 6 on a clean machine. |
| Disk space: each Odoo version takes about 2 GB of source plus about 1 GB of image | Only 20.0 downloads by default. Settings shows the size of each version and lets the user remove it. |
| The GitHub account lacks Enterprise access | A clear message ("Your GitHub account can't see Odoo Enterprise, ask …"), the same check as today. |
| The AI assistant changes its output format | The recorded fixtures catch it, plus the existing live tests. |

## 10. Needed from outside the code

- A place to publish the Odoo runtime images. They contain no Enterprise
  code, so any registry the project owner chooses works.
- The private repository and release publishing (owned by the project
  owner).
- Clean Ubuntu 22.04, 24.04 and 26.04 virtual machines for testing.

## 11. Later, not in the first release

- ChatGPT as a third assistant, with account login and no API keys.
