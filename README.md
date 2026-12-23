<p align="center">
  <img src="packaging/deb/icon.png" width="96" alt="">
</p>

<h1 align="center">Odoo AI Desktop</h1>

**Turn an Odoo requirement into a visual development specification.**

Describe what your client needs in a chat. The assistant checks how Odoo
already works, opens the relevant screens in a local demo database, and
builds an editable specification with screenshots, annotations, business
rules and test cases. You review it and share it with the development team.

This is the Python rewrite of Odoo Dev Specs. See [docs/PLAN.md](docs/PLAN.md)
for the plan, [docs/FEATURES.md](docs/FEATURES.md) for everything the app does,
and [docs/BASELINE.md](docs/BASELINE.md) for the speed measurements.

## Install (business users)

1. Download the file ending in **`.deb`** from the latest release.
2. Double-click it and choose **Install**. Ubuntu asks for your password once.
3. Open **Odoo AI Desktop** from your apps.

On the first launch the app downloads the newest Odoo by itself. Meanwhile,
sign in once to:

- **GitHub:** click **Connect**, then **Copy code & open GitHub**, paste the
  code and click **Authorize**. This gives the app access to Odoo Enterprise.
- **Your AI assistant** (Claude Code or Antigravity): click **Log in**.

Works on Ubuntu 22.04, 24.04 and 26.04 (64-bit). Each Odoo version takes
about 3 GB of disk space.

## How it is built

- **Window:** the React UI in `ui/`, shown in a Qt web view (pywebview).
- **Backend:** Python in `src/odoo_ai`, reached by the UI through a local
  server that only this computer, and only the app's own window, can use.
- **Odoo and PostgreSQL** run in Docker, which the user never sees. Each Odoo
  version runs in its own image (`packaging/odoo-runtime/Dockerfile`), which
  contains only Odoo's libraries. The Odoo source is downloaded with the
  user's GitHub sign-in and kept on the computer.
- **The AI's tools** (drawing, Odoo screenshots, views and models) are an MCP
  server, `odoo-ai-mcp`, started by the assistant's CLI.

| Folder | What it holds |
| --- | --- |
| `src/odoo_ai/app` | Window, local server, commands the UI calls, app updates |
| `src/odoo_ai/core` | Projects, sessions, chat, AI assistants, skills, attachments |
| `src/odoo_ai/runtime` | Odoo sources, GitHub sign-in, Docker, databases, setup |
| `src/odoo_ai/excalidraw`, `src/odoo_ai/mcp` | Drawings and the AI's tools |
| `ui/` | The React UI |
| `packaging/` | The `.deb` build and the Odoo runtime images |
| `bench/` | Speed measurements, Rust baseline and Python |

## Development

```bash
make install   # Python venv and UI packages
make dev       # backend on :1421, UI with hot reload: open http://localhost:1420/?token=dev
make run       # the desktop app with the built UI
make check     # formatting, lint and all tests (what CI runs)
make deb       # dist/odoo-ai-desktop_<version>_amd64.deb
```

Tests that contact real services (AI assistants, Docker, GitHub) are marked
`live`: `.venv/bin/pytest -m live`.

## Release setup

- GitHub sign-in: the OAuth App's client id is `GITHUB_CLIENT_ID`
  (`src/odoo_ai/runtime/github.py`), with device flow enabled.
- Odoo engine images: `.github/workflows/runtime-images.yml` publishes them
  to `RUNTIME_IMAGE_REPOSITORY` (`src/odoo_ai/runtime/images.py`). Make the
  package public on GitHub (it holds no Odoo code) so every computer can
  download it; without it, each computer builds its own.
- Updates read the releases of `REPOSITORY` (`src/odoo_ai/app/updates.py`).
