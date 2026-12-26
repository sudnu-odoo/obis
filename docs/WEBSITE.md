# Website and demo media

The site shows clips recorded in the real app on made-up companies. The README uses the same clips.

## Local preview

```bash
scripts/build-site.sh
python3 -m http.server 4176 --directory dist/site --bind 127.0.0.1
```

Open `http://127.0.0.1:4176`. The build copies only `site/` and the explicitly listed media assets, not the application source or project files.

## GitHub Pages

GitHub Pages is available free for public repositories on GitHub Free. This project site uses `https://sudnu-odoo.github.io/obis/`. A purchased custom domain is optional.

To publish the site from a fork or a new repository:

1. In the repository's **Settings → Pages**, select **GitHub Actions** as the publishing source.
2. Run the **Website** workflow or push an update to its listed paths on `main`.
3. Check the deployment URL produced by `actions/deploy-pages`.

The workflow is `.github/workflows/pages.yml`. Building locally publishes nothing.

The page queries GitHub's public latest-release endpoint. A published `*_amd64.deb` asset becomes a direct Ubuntu download link, with its version and size. Before a release exists, on API failure, or when no installer is attached, the page keeps a working link to the release listing and describes the actual status. No account credentials or app data are sent.

Installer binaries belong in **GitHub Releases**, not the Pages site. A `v*` tag builds the installer and attaches it to a release. The RFP & GAP template ships without day rates: never commit a copy with rates filled in.

Official references: [GitHub Pages availability](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages), [Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits), [custom Actions deployment](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages).

## Demo media

`scripts/marketing/record.py` records the clips `howto`, `score`, `versions`, `sheet` and `spec`, the stills of the spec, and with `themes` the same spec in every theme. The clips use the Dark theme, like the site. Each clip becomes an `.mp4` for the site, a `.webp` for the README (GitHub does not play videos stored in a repository) and a poster.

1. Start the app on a workspace that holds only made-up companies, never on a real one:
   `OBIS_WORKSPACE=<demo workspace> .venv/bin/obis --server-only --port 1470`
2. Record all clips, or name the ones to redo: `.venv/bin/python scripts/marketing/record.py spec`
3. Watch every clip before publishing. The recorder hides the AI usage; check that no client name, account or day rate is visible.

The answers are real saved output. The wait for the assistant is cut, and the page says so.

## Look

Obis is a business assistant, not only a drawing tool: keep the order how-to, standard or development, versions, estimate, spec.

The page is dark and grey on purpose: only the product, the logo, the text selection and the three scores have colour, and the one bright button is the download. Keep it that way when adding to it. The five questions at the top play their clips one after the other; a clip that a visitor picks repeats.

Geist is self-hosted, with its license in `site/assets/LICENSE.geist`. The landing page uses no tracking, forms or external script libraries.

## Website checks

With the built site served locally, run `.venv/bin/python scripts/marketing/check_site.py --help` for the preview URL and output options. The checks cover mobile navigation and focus, layouts at 390/768/1440 pixels, reduced motion, video controls, legal pages, and installer link states. Release responses are simulated; these checks do not publish a release.
