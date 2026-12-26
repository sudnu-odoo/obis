<h1 align="center">
  <img src="docs/assets/obis-icon.svg" alt="" width="64" valign="middle" /> Obis
</h1>

<p align="center">
  <a href="https://github.com/sudnu-odoo/obis/releases"><img src="https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04%20%7C%2026.04-714B67?style=flat" alt="Ubuntu 22.04, 24.04 and 26.04" /></a>
  <img src="https://img.shields.io/badge/Bring%20your%20own-Claude%20Code%20%7C%20Codex%20%7C%20Antigravity-714B67?style=flat" alt="Works with Claude Code, Codex and Antigravity" />
</p>

<h2 align="center">Know what Odoo can do. And what to build.</h2>

<p align="center">
  Obis is the business assistant for Odoo teams. It answers how things work, sorts a client's needs into standard, configuration and development, estimates the days and draws the spec.
</p>

<h3 align="center"><a href="https://github.com/sudnu-odoo/obis/releases"><ins>Get Obis for Ubuntu</ins></a> &nbsp;·&nbsp; <a href="https://sudnu-odoo.github.io/obis/"><ins>Visit the website →</ins></a></h3>

<p align="center">
  <a href="docs/assets/obis-score.mp4"><picture><source srcset="docs/assets/obis-score.webp" type="image/webp"><img src="docs/assets/obis-score-poster.jpg" alt="Six needs of a wholesaler in Obis, each scored as standard, configuration or development with the days" width="960" /></picture></a>
</p>

<p align="center">
  <sub>Recorded in Obis with made-up companies. The answers are real saved output; the wait for the assistant is cut. <a href="docs/assets/obis-score.mp4">Watch as video</a></sub>
</p>

## Features

<table>
<tr>
<td width="50%" valign="middle">

### How do I do this in Odoo?

Get the menus and settings to use, checked against the source of your version. If standard Odoo cannot do it, ask for a way around it.

</td>
<td width="50%">
  <a href="docs/assets/obis-howto.mp4"><picture><source srcset="docs/assets/obis-howto.webp" type="image/webp"><img src="docs/assets/obis-howto-poster.jpg" alt="Obis explains how to ask for a 30% deposit on a quotation in Odoo 20" width="100%" /></picture></a>
</td>
</tr>
<tr>
<td width="50%" valign="middle">

### Standard, configuration or development?

Paste the client's list. Each need gets a score, the reason and a first estimate in days, so you know what to set up and what to build.

In the example above, six needs come to 5 to 8 days, and only one needs development. Let your technical team confirm the days before you quote them.

</td>
<td width="50%">
  <img src="docs/assets/obis-score-poster.jpg" alt="The scored needs with the days for each one" width="100%" />
</td>
</tr>
<tr>
<td width="50%" valign="middle">

### Compare Odoo versions

Ask what changed between two versions. Obis reads the source of both and tells you what users will notice, what is gone, and what to check before an upgrade.

</td>
<td width="50%">
  <a href="docs/assets/obis-versions.mp4"><picture><source srcset="docs/assets/obis-versions.webp" type="image/webp"><img src="docs/assets/obis-versions-poster.jpg" alt="The differences for quotations between Odoo 16 and Odoo 20" width="100%" /></picture></a>
</td>
</tr>
<tr>
<td width="50%" valign="middle">

### RFP & GAP sheet

Turn a client's request into a filled-in spreadsheet: one line per need, with its user story, solution and estimated days. Open it in Obis or in your spreadsheet app.

<sub>The day rates are left empty for your team to fill in.</sub>

</td>
<td width="50%">
  <a href="docs/assets/obis-sheet.mp4"><picture><source srcset="docs/assets/obis-sheet.webp" type="image/webp"><img src="docs/assets/obis-sheet-poster.jpg" alt="An RFP and GAP workbook in Obis with needs listed by reference, group, title and user story" width="100%" /></picture></a>
</td>
</tr>
<tr>
<td width="50%" valign="middle">

### Development specs

When something has to be built, each change is marked on screens from your Odoo version. The note gives the field type, when it is visible and how it is filled.

The drawing stays editable: move a note, change a rule, or ask for a revision.

</td>
<td width="50%">
  <a href="docs/assets/obis-spec.mp4"><picture><source srcset="docs/assets/obis-spec.webp" type="image/webp"><img src="docs/assets/obis-spec-poster.jpg" alt="A discount request becomes a spec in Obis: notes and arrows on Odoo quotations, the message when confirming is blocked, and the test cases" width="100%" /></picture></a>
</td>
</tr>
<tr>
<td width="50%" valign="middle">

### Rules, roles and test cases

A spec also covers what happens when someone may not continue, what the approver sees, who can do what, and what to test before it goes live.

</td>
<td width="50%">
  <img src="docs/assets/obis-spec-tests.jpg" alt="The spec's list of 11 test cases, each with a role, an action and the expected result" width="100%" />
</td>
</tr>
</table>

### Also in Obis

- **Draw a process.** A flow the client can read, on the same whiteboard.
- **Run a local Odoo.** Prepare a database per version for screens and demos.
- **Keep it together.** Conversations, drawings and files stay in one project per client.
- **Pick your colours.** Plain light or dark, or Plum, Plum dark and Sand. It can also follow your computer.
- **Bring your own assistant.** Use your Claude Code, Codex or Antigravity account.

<p align="center">
  <img src="docs/assets/obis-themes.jpg" alt="The same spec in Obis with the Light, Dark, Plum and Sand themes" width="100%" />
</p>

[All features →](docs/FEATURES.md)

## Install

1. Download the file ending in `.deb` from [Releases](https://github.com/sudnu-odoo/obis/releases).
2. Open it and choose **Install**.
3. Start **Obis** and follow the setup screen.

You need 64-bit Ubuntu, an account with one of the assistants, and several gigabytes of disk space for each Odoo version. Enterprise features need your own Odoo Enterprise access.

**Your files stay on your computer.** What you ask, and the content needed to answer it, goes to the AI provider you choose.

## Build from source

```bash
make install   # Python and UI dependencies
make run       # Build the UI and open the app
make dev       # Backend on :1421, UI with hot reload on :1420
make check     # Lint and tests
make deb       # Installer in dist/
```

The window is React (`ui/`), the backend Python (`src/obis`). Start with [AGENTS.md](AGENTS.md) for the conventions, [manual testing](docs/TESTING.md), and the [website and media guide](docs/WEBSITE.md).

---

<sub>Independent project. Odoo and the AI services named here belong to their respective owners.</sub>
