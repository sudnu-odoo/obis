# Trying the app locally

Everything below has passed the automated checks (`make check`: 582 Python
tests, 301 UI tests, lint). What has **never run yet**: the real window, real
Docker, real GitHub sign-in and real Odoo. The session where it was built had
no screen and no running Docker. Expect some bugs on first contact. Please
note what you see.

## 1. From the source folder (quickest)

```bash
cd ~/Documents/Projects/odoo-ai-desktop
make install    # once
make run        # builds the UI and opens the window
```

Your data goes to `~/OdooAI` (projects) and `~/.local/share/odoo-ai-desktop`
(Odoo sources and sign-in). The Rust app's data is not touched.

UI-only check, without the window: `make dev`, then open
http://localhost:1420/?token=dev in a browser.

## 2. From the installer

```bash
sudo apt install ./dist/odoo-ai-desktop_0.1.0_amd64.deb
```

Then open **Odoo AI Desktop** from your apps. Remove it with
`sudo apt remove odoo-ai-desktop`.

## What to check, in order

1. **The window opens**, and projects and sessions can be created and renamed.
2. **The AI assistant:** Settings shows Claude Code as logged in, and a chat
   message gets an answer.
3. **The Odoo engine:** the setup shows Docker as running. If not, run
   `sudo systemctl start docker`.
4. **GitHub sign-in** needs the OAuth app first (see "Before the first
   release" in the README). Without it, the Connect button will fail.
5. **Odoo 20.0** needs the runtime image published. Until then, build it
   locally:
   ```bash
   docker build -t ghcr.io/TODO-owner/odoo-ai-runtime:20.0 \
     --build-arg VERSION=20.0 --build-arg UBUNTU=noble packaging/odoo-runtime
   ```
   Then use **Settings → Odoo versions → Advanced → use an existing folder**
   with one of your odev worktrees.
6. **A spec:** ask for a small change. Screenshots appear and the drawing
   builds.
7. **Speed and memory of the window:** run
   `bench/measure_app.sh /usr/bin/odoo-ai-desktop` and
   `bench/measure_app.sh /usr/bin/odoo-dev-specs`, then add both to
   `docs/BASELINE.md`.

## Live tests (real services)

```bash
.venv/bin/pytest -m live
```

These use real Claude Code quota, Docker and GitHub.
