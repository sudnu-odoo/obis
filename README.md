<h1 align="center">
  <img src="docs/assets/obis-icon.svg" alt="Obis" width="64" valign="middle" /> Obis
</h1>

<p align="center">
  <img src="https://img.shields.io/badge/Ubuntu-22.04%20%C2%B7%2024.04%20%C2%B7%2026.04-E95420?logo=ubuntu&logoColor=white" alt="Ubuntu 22.04, 24.04 and 26.04" />
  <img src="https://img.shields.io/badge/Odoo-16.0%20to%2020.0%20%C2%B7%20SaaS-714B67?logo=odoo&logoColor=white" alt="Odoo 16.0 to 20.0 and SaaS" />
  <img src="https://img.shields.io/badge/AI-Claude%20%C2%B7%20Antigravity-5FE1E6" alt="Claude and Antigravity" />
</p>

<h2 align="center">The Odoo Business Assistant on your desktop.</h2>

<p align="center">
  Ask anything about Odoo, score an RFP, run a gap analysis and draw the solution, with a real Odoo running beside you. No setup, no terminal.
</p>

<h3 align="center">
  <a href="https://github.com/sudnu-odoo/obis/releases/latest"><ins>Download Obis</ins></a>
  &nbsp;·&nbsp;
  <a href="docs/FEATURES.md"><ins>Everything it does →</ins></a>
</h3>

<p align="center">
  <img src="docs/assets/obis-hero.png" alt="Obis with a client project open: an RFP scored into standard, configuration and development, with the client's other sessions in the sidebar" width="960" />
</p>

## Features

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Answers about Odoo</h3>
      Ask how Odoo handles a need and get an answer checked against the real product, for the client's own version and hosting.
    </td>
    <td width="50%" valign="top">
      <h3>RFPs and gap analysis</h3>
      Drop in the client's requirements. Obis sorts each one into standard, configuration or development, and explains the gaps.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>A real Odoo beside you</h3>
      Community or Enterprise, 16.0 to 20.0 and SaaS versions, downloaded and started for you. The assistant takes screenshots in it.
    </td>
    <td width="50%" valign="top">
      <h3>Whiteboard specifications</h3>
      Flows, screens and notes on an editable whiteboard, ready to hand to the development team.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>One project per client</h3>
      Every client's sessions in one place, with their hosting and version remembered. Search across everything that was said.
    </td>
    <td width="50%" valign="top">
      <h3>Several AI assistants</h3>
      Use Claude or Antigravity, switch in the middle of a session, and see how much of each plan is used.
    </td>
  </tr>
</table>

**Also in the box:**

- **Databases:** make, start, copy and reset local Odoo databases with the apps you choose.
- **Skills:** teach the assistant your team's way of writing specifications.
- **Attachments:** PDFs, spreadsheets and images go straight into the conversation.
- **Updates:** a new version installs with one click.

---

## Supported assistants

Obis drives the AI assistant you already use:

<p>
  <kbd>Claude Code</kbd> &nbsp; <kbd>Antigravity</kbd> &nbsp; <kbd>ChatGPT (coming)</kbd>
</p>

---

## Install

### Desktop: Ubuntu 22.04, 24.04 and 26.04 (64-bit)

1. Download the file ending in **`.deb`** from the [latest release](https://github.com/sudnu-odoo/obis/releases/latest).
2. Double-click it and choose **Install**. Ubuntu asks for your password once.
3. Open **Obis** from your apps.

On the first launch Obis downloads the newest Odoo by itself. Meanwhile, connect once:

- **GitHub**, for Odoo Enterprise: click **Connect GitHub**, then **Copy the key**, paste it on the GitHub page that opens and click **Add SSH key**.
- **Your AI assistant:** click **Log in**.

_Each Odoo version takes about 3 GB of disk space._

---

## How it is built

- **Window:** the React UI in `ui/`, shown in a Qt web view (pywebview).
- **Backend:** Python in `src/obis`, reached through a local server that only the app's own window can use.
- **Odoo and PostgreSQL** run in Docker, which the user never sees. Each Odoo version runs in its own engine image ([`src/obis/runtime/image`](src/obis/runtime/image)), which holds Odoo's libraries but no Odoo code.
- **Odoo source** is downloaded on the computer: Community from GitHub as is, Enterprise with a key the app makes and the person adds to their GitHub account.
- **The AI's tools** (whiteboard, Odoo screenshots, views and models) are an MCP server, `obis-mcp`, started by the assistant.

| Folder | What it holds |
| --- | --- |
| `src/obis/app` | Window, local server, commands the UI calls, app updates |
| `src/obis/core` | Projects, sessions, chat, AI assistants, skills, attachments |
| `src/obis/runtime` | Odoo sources, GitHub key, Docker, databases, setup, engine image |
| `src/obis/excalidraw`, `src/obis/mcp` | Whiteboard and the AI's tools |
| `ui/` | The React UI |
| `packaging/` | The `.deb` build |
| `scripts/` | Engine image check |
| `bench/` | Speed measurements |

---

## Developing

```bash
make install   # Python venv and UI packages
make dev       # backend on :1421, UI with hot reload: open http://localhost:1420/?token=dev
make run       # the desktop app with the built UI
make check     # formatting, lint and all tests (what CI runs)
make deb       # dist/obis_<version>_amd64.deb
```

- **Live tests** contact real services (AI assistants, Docker, GitHub): `.venv/bin/pytest -m live`.
- **Engine images:** after changing [`src/obis/runtime/image`](src/obis/runtime/image), bump its `REVISION` and run `scripts/check-images.sh`; every version must say PASS.

See [AGENTS.md](AGENTS.md) for the conventions, [docs/FEATURES.md](docs/FEATURES.md) for every feature, and [docs/TESTING.md](docs/TESTING.md) for testing by hand.

## Releasing

- **Engine images:** `.github/workflows/runtime-images.yml` publishes them to `RUNTIME_IMAGE_REPOSITORY` ([`images.py`](src/obis/runtime/images.py)) on every recipe change. The package must be public so every computer can download it.
- **The app:** push a `v*` tag; CI builds the `.deb` and attaches it to the release. Installed apps find it through `REPOSITORY` ([`updates.py`](src/obis/app/updates.py)).
