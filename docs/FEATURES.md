# Obis: feature checklist

This list says what the current app (Odoo Dev Specs, Rust/Tauri, in
`odoo-dev-specs`) does. The rewrite is finished when every box is ticked
after we compare the two apps side by side.

How to read it:

- Each line describes one thing a person can see or do.
- The grey text at the end of a line (`<sub>`) names the backend command(s)
  or event(s) behind it. Maintainers use it; everyone else can skip it.
- "The AI" means the assistant (Claude Code or Antigravity) chatting in a
  session.
- Lines that say "(changes in the rewrite)" are kept, but work differently.
  The last section lists what is dropped.

Backend events the UI listens to: `chat-event` (kinds `text_delta`,
`tool_started`, `tool_finished`, `conversation`, `usage`, `plan_usage`,
`warning`, `finished`), `setup-progress`, `diagram-session`,
`diagram-docked`.

---

## 1. First-run setup

- [ ] On a fresh computer the setup screen opens by itself. On a computer that is ready, the app opens straight away. <sub>`setup_status`</sub>
- [ ] The setup shows three steps: Tools, Odoo source and AI assistant. Each step can be opened to show what is installed and where. <sub>`setup_status`, `check_environment`</sub>
- [ ] Each failing check says what is wrong, why it matters, and either what the app will do about it or what the person must do. A healthy setup is hidden, so only problems show. <sub>`check_environment`</sub>
- [ ] **Set up everything** installs the missing tools after one password prompt, then uses the Odoo source it found. (Changes in the rewrite: Docker replaces this, see section 15.) <sub>`install_tools`, `use_found_sources`, event `setup-progress` (key `tools`)</sub>
- [ ] If installing does not fix PostgreSQL, the setup offers **Repair PostgreSQL**, which reinstalls it and keeps the databases. (Changes in the rewrite: PostgreSQL runs in Docker.) <sub>`repair_postgres`, event `setup-progress`</sub>
- [ ] A failed install shows its reason. Starting an install while one is already running is refused with "The tools are already being installed." <sub>`install_tools`</sub>
- [ ] The setup shows which Odoo versions are in use. Other folders it found are listed as extras. <sub>`setup_status`</sub>
- [ ] When no Odoo source is found, the setup asks the person to choose a folder. The version is read from the code in that folder. <sub>`use_source_folder`</sub>
- [ ] An Odoo folder that was moved or deleted is shown, with the choice to pick it again or forget it. Forgetting it leaves the files where they are. <sub>`setup_status` (`broken`), `forget_source`</sub>
- [ ] **Download Odoo source** in the setup lets the person pick a version and its editions and download them without leaving the setup. Progress and retries show in the setup. <sub>`download_odoo`, `odoo_published_versions`, event `setup-progress`</sub>
- [ ] A download needs GitHub access and the installed tools. Without them, the download button explains why it cannot start. <sub>`github_status_cmd`</sub>
- [ ] GitHub is optional. Not being connected never blocks the setup, and nothing is downloaded until the person asks. <sub>`github_status_cmd`</sub>
- [ ] The setup tells "GitHub does not answer" apart from "not connected". <sub>`github_status_cmd` (`unreachable`)</sub>
- [ ] The setup offers **Log in** for each installed AI service. <sub>`provider_status`, `login_provider`</sub>
- [ ] **Prepare** installs a version's Python packages in the background, with progress. (Changes in the rewrite: the Odoo Docker image replaces it.) <sub>`prepare_odoo`, event `setup-progress` (key `python:<version>`)</sub>
- [ ] **Check again** runs every check again. **Copy report** copies a plain-text report for support, with personal paths and the user name hidden. <sub>`check_environment`, `setup_report`</sub>
- [ ] The setup ends with one button that goes into the app. <sub>—</sub>
- [ ] If the person skips an unfinished setup, a banner in the app offers to open it again. **Settings → General → Open setup** opens it again too. <sub>`setup_status`</sub>
- [ ] If the setup is closed after Community was downloaded, the Enterprise download still continues. <sub>event `setup-progress`</sub>

## 2. Sidebar, projects and navigation

- [ ] The sidebar lists the projects with their sessions, then under **Sessions** those that belong to no project, and marks the open one. <sub>`list_projects`</sub>
- [ ] **+** next to Projects creates a project. The new project opens straight away at the top of the list. A name that is already used is refused, and errors are shown. Escape cancels. <sub>`create_project`</sub>
- [ ] Projects start folded, with their number of sessions beside them. Which projects are unfolded and which sections are folded is remembered. <sub>localStorage `sidebar.openClients`, `sidebar.closedSections`</sub>
- [ ] Each project shows five sessions, with **Show more** for the rest. The open session is always shown. <sub>—</sub>
- [ ] Projects and sessions can be pinned. Pinned items appear in a **Pinned** section at the top, where they can also be unpinned. <sub>`pin_project`, `pin_session`</sub>
- [ ] Projects and sessions can be reordered by drag and drop. The order survives updates and restarts, and opening an item keeps its place. <sub>`list_projects`</sub>
- [ ] A session can be dragged into a project or out of its project. The session's files stay where they are. This is refused while the AI is answering in that session. <sub>`move_session`</sub>
- [ ] A project can be renamed, keeping its sessions, files and databases. This is refused while one of its sessions is running, or when the name is invalid or already taken. <sub>`rename_project`</sub>
- [ ] Deleting a project (after a confirmation) also deletes its sessions and its databases. Sessions moved in from elsewhere are kept. This is refused while a session is running. <sub>`delete_project`</sub>
- [ ] If the open session or its project is deleted, the start screen shows. <sub>`delete_session`, `delete_project`</sub>
- [ ] **Ctrl+K** opens a search over projects, session titles and what was said in sessions. Each kind has its own section, with up to two matching passages per session. With no text typed, it shows recent sessions. Arrow keys move through the results, Enter opens one, and Escape closes the search. It says when nothing matches. Picking a session in a folded project unfolds the project. <sub>`search_sessions`</sub>
- [ ] **Ctrl+N** goes to the start screen. <sub>—</sub>
- [ ] **Ctrl +**, **Ctrl −** and **Ctrl 0** make the whole app's text bigger, smaller, or back to 100%. The size is remembered. <sub>localStorage `textSize`</sub>
- [ ] When a project has no sessions yet, the app guides the person to make one. <sub>—</sub>
- [ ] A **Databases** link in the sidebar opens the Databases page. Picking a session goes back to the chat. <sub>—</sub>

## 3. Project page and project context

- [ ] The project page shows the project's description and its sessions, newest first. Typing a first message and pressing Enter starts a new session. <sub>`project_overview`, `create_session`, `send_message`</sub>
- [ ] The project's name and description can be edited and saved. <sub>`rename_project`, `set_project_description`</sub>
- [ ] **Artifacts** lists each session's drawing and every file: those added to the project, those attached in sessions, and those the AI made. A drawing can be opened in its own window. <sub>`project_overview`, `open_diagram_window`</sub>
- [ ] A project has no version or hosting of its own: its databases can run different Odoo versions, and a session follows the version of the database it uses. <sub>`set_session_database`</sub>
- [ ] If the project page fails to load, it shows why and offers to retry. <sub>`project_overview`</sub>
- [ ] Instructions for the project are written in a window. They are sent to the AI with every message in the project. <sub>`project_context`, `set_project_instructions`</sub>
- [ ] Files can be added to the project, kept exactly as uploaded, and removed later. <sub>`add_project_file`, `remove_project_file`</sub>
- [ ] Project files show a thumbnail when they are pictures or PDFs (first page). Very large pictures get no thumbnail. <sub>`project_file_preview`</sub>
- [ ] A file opens in the app's viewer (text shown in place, pictures shown, spreadsheets as tables) or in the computer's default app. This works for project files, session attachments and files the AI made. <sub>`open_project_file`, `launch_project_file`</sub>
- [ ] **Memory** shows, read-only, what the AI learned about the project across sessions. Each line can be forgotten on its own. <sub>`project_context`, `forget_project_memory`</sub>
- [ ] The AI may write to the project memory file and to nothing else. (With Antigravity it cannot write memory.) <sub>`send_message`</sub>
- [ ] A **Studio export** (a .zip or a folder) can be imported. Importing a new one replaces the previous one. <sub>`import_project_studio`</sub>
- [ ] Custom modules can be imported from a folder (one module or a repository of them). They are copied as they are, and each remembers where it came from. They can be removed one by one. <sub>`import_project_modules`, `remove_project_module`</sub>
- [ ] A folder of modules (for example an Odoo.sh repository) can be linked instead of copied. It is read where it is, so the project follows the repository. Its path is shown above its modules, each module can be left out, and the folder can be unlinked. <sub>`add_project_module_folder`, `leave_out_project_module`, `remove_project_module_folder`</sub>
- [ ] After modules or a Studio export are added, the app offers to install them on the project's databases. It asks even when the project has no database yet; in that case nothing is installed until the first database is made. <sub>`install_project_modules`</sub>
- [ ] Every message in a project sends the AI the project context: description, instructions, file names, and the project's customizations. A change reaches the AI with the next message. <sub>`send_message`</sub>

## 4. Project databases (each belongs to one project)

- [ ] A project lists its databases. Each one shows what its custom modules need: Up to date, Update ready, Not installed, Can't install (with the reason: a missing dependency, a different Odoo version, or what Odoo said), or Removed from folder. <sub>`project_databases`</sub>
- [ ] Each project database shows its sessions, its version, the size of its customizations (lines of code) and its Studio state. <sub>`project_databases`</sub>
- [ ] A database can be made inside the project, with chosen apps, custom modules and Studio customizations. The version suggested is the one the custom modules' manifests are written for. If the manifests disagree, the person chooses. <sub>`create_project_database`, `client_modules_version`</sub>
- [ ] One database is tagged as the default for new sessions, and another can be made the default. <sub>`set_default_project_database`</sub>
- [ ] Custom modules or Studio customizations can be installed on selected databases in one go, or on all of them from the header. They are never uninstalled. A module that cannot work is skipped so the others still install, and each database that failed is named. <sub>`install_project_customization`</sub>
- [ ] A changed module is updated only when the person clicks **Update now**, never as a side effect. <sub>`install_project_customization`</sub>
- [ ] A project database can be started or stopped from its row menu, and deleted (several at once) after a confirmation. <sub>`start_database`, `stop_database`, `delete_project_database`</sub>
- [ ] A database belongs to only one project. Chats pick only from their own project's databases. A database used by a project shows that project's name. <sub>`database_projects`</sub>
- [ ] A database outside any project can get its own custom modules, a Studio export or a linked module folder, and they are installed on it. <sub>`own_database_customizations` + the project commands</sub>
- [ ] At start, a database that older app versions linked to several projects is kept in the first project only. <sub>startup</sub>

## 5. Sessions and chat

- [ ] The start screen offers ways to begin (ask, compare versions, score requirements, draw a process, write a spec), a message box and the choice of a project. The session is made by its first message, or by the first file attached, and is named after that message. <sub>`create_session`</sub>
- [ ] A session can be renamed (from its rename button, by double-clicking, or from the breadcrumb). Blank or unchanged titles are ignored and Escape cancels. Renaming is refused while the AI is answering. <sub>`rename_session`</sub>
- [ ] A session is deleted at once, with **Undo** for ten seconds. Its files are removed for good when another session is deleted or the app starts again. This is refused while the AI is answering. <sub>`delete_session`, `restore_session`</sub>
- [ ] Opening a session shows its whole history. A history line that cannot be read is skipped, so the rest still shows. <sub>`load_session`</sub>
- [ ] Enter sends the message and Shift+Enter adds a new line. Blank messages are not sent. Each session keeps its own unsent text and files, and a message that could not be sent goes back to its box. <sub>`send_message`</sub>
- [ ] The reply streams in as it is written. While the AI works, a line under the chat says what it is doing (for example which source file it reads) and for how long. A finished answer shows how long it took. <sub>event `chat-event` (`text_delta`)</sub>
- [ ] Each tool the AI uses shows as a step. While it works, the three latest finished steps stay in view with the file, model or words they are about. Afterwards they become one line with the number of steps, failed steps in red, and the full list on click. <sub>event `chat-event` (`tool_started`, `tool_finished`)</sub>
- [ ] Replies are shown as Markdown. Raw HTML is never rendered, and links open outside the app. A finished reply can be copied with its formatting or saved as a page, and the last question can be asked again. <sub>`write_file`</sub>
- [ ] **Stop** replaces **Send** while the AI answers and cancels the answer. A new message cannot start until the old one has really stopped. <sub>`cancel_turn`</sub>
- [ ] Sending while the AI is still answering in that session is refused with "The assistant is still answering in this session." <sub>`send_message`</sub>
- [ ] Several sessions can run at once. A running session stays live while the person works in another one. After a reload, the app still offers Stop for sessions that are running. <sub>`running_sessions`, event `chat-event`</sub>
- [ ] Every answer ends with a "finished" event, also when the AI crashes, is missing, or is cancelled, so a session never stays stuck. <sub>event `chat-event` (`finished`)</sub>
- [ ] Failures are explained in plain words, with what to do next and a **Try again** button: quota used up (with when it comes back, for example "4 days and 19 hours"), servers busy, plan limit reached, logged out. System errors and codes go to the log only. If the app itself stops answering, it says that it is reconnecting. <sub>event `chat-event` (`finished.message`)</sub>
- [ ] Warnings (for example when the project context had to be left out) show in the chat while the AI still answers. <sub>event `chat-event` (`warning`)</sub>
- [ ] Under the message box, token usage shows for the session until the plan limits are known. Nothing shows before any tokens are used. <sub>event `chat-event` (`usage`)</sub>
- [ ] The **context circle** can compact the conversation, which shortens it and keeps a summary (`/compact`), also after the session is opened again. It shows how full the conversation really is, and the chat says where it was shortened. Only for Claude sessions. <sub>`send_message`</sub>
- [ ] Typing `/` offers commands and skills and completes them. `/version-sh-19.0` or `/version-saas-19.3` asks the AI to compare that version's source code without needing a database. It completes from the versions on this computer. Skills, commands and versions stay marked in the sent message. <sub>`send_message`, `list_skills`, `odoo_versions`</sub>
- [ ] When a drawing is finished, it opens beside the chat (in a wide window) and the chat shows a card with a link to it. No card shows while it is being drawn or when drawing failed. <sub>—</sub>
- [ ] While the AI's Odoo tool works, the chat shows what it is waiting for, for example "Creating database 19.0 named db-19-1…" or "Installing custom modules… 3 of 5". It clears afterwards. <sub>`odoo_progress`</sub>
- [ ] When the AI needs Odoo and the session has no database, the chat asks which version to use, makes the database, then continues. <sub>`session_waits_for_database`, `create_session_database`</sub>
- [ ] Every message tells the AI the hosting and Odoo version the session is about, when known. <sub>`send_message`</sub>
- [ ] The AI reads the source of the session's Odoo version when it is on this computer, and of the versions named in the message; otherwise every downloaded version. It never sees the person's own Claude settings or hooks. <sub>`send_message`</sub>

### Attachments

- [ ] Any file can be attached to a message, by picking it or straight away when dropped. It is shown in the message and can be removed before sending. <sub>`attach_file`</sub>
- [ ] A PDF becomes text that keeps its columns (`pdftotext -layout`), plus a small, unreadable picture of page 1 that shows the layout. A scanned PDF is flagged as such. <sub>`attach_file`</sub>
- [ ] Spreadsheets (xlsx, xlsm, xlsb, xls, ods) become text, one sheet at a time. Word, PowerPoint and LibreOffice documents (docx, docm, pptx, odt, odp) become text. <sub>`attach_file`</sub>
- [ ] Personal data is removed from text before the AI sees it: emails, tax/VAT IDs, IBANs and long numbers. The chat shows how many items were removed. The original document is never kept in the session folder. <sub>`attach_file`</sub>
- [ ] Pictures (png, jpg, gif, webp) and code files (py, js, ts, css, sh, toml and similar) are kept as they are. Other text files are kept with personal data removed. Any other file is named to the AI, but its content is not kept. <sub>`attach_file`</sub>
- [ ] Attaching never replaces an earlier attachment with the same name. Very long texts are cut. If a file cannot be attached, the chat says why. <sub>`attach_file`</sub>

## 6. Hosting, version and database of a session

- [ ] A `/version-sh-19.0` or `/version-saas-19.3` token in a message says where Odoo runs for that session. It counts for that message, so one session can ask about several versions. New sessions do not take it over. <sub>`send_message`</sub>
- [ ] The **Database** chip shows "No database", or the chosen database's name, version and state. It lists every database in one list, five recent ones first with **Show all** and search, plus **New database…**. "Automatic" goes back to no choice. <sub>`set_session_database`, `list_databases`</sub>
- [ ] Automatic picks the most recently used database of the version and installs the apps it lacks, or makes a new numbered one (db-19-1). In a project it uses the session's database, else the project default. <sub>MCP `odoo_screenshots`</sub>
- [ ] A new database can be made for the session from the chip, which then becomes its database. <sub>`create_session_database`, `database_form`, `create_database`</sub>
- [ ] The chip says when the chosen database was deleted. Changing the database is refused while the AI answers. <sub>`set_session_database`</sub>
- [ ] **Open** starts the database's Odoo and opens it in the normal browser (user `admin`, password `admin`). <sub>`start_database`</sub>
- [ ] **Don't change this database** in the chip's menu keeps the chosen database exactly as it is: no apps installed or updated, no reset, no sample records. Without it, the AI may add sample records and asks before it changes or deletes existing ones. A copy of a protected database is not protected. <sub>`protect_database`</sub>
- [ ] The **Auto / Balanced / Deeper** chip beside the message box sets how far answers on how Odoo works are checked. Auto (the default) chooses per message: Deeper when it changes dates, costs, stock, accounting or access rights of what exists, asks for a change, touches the client's own setup, or when unsure. It can be chosen before the first message. <sub>`set_session_mode`</sub>
- [ ] Under an answer, one line says how far it was checked and why, also after the session is reopened. An answer checked as Balanced offers **Check deeper**. <sub>event `chat-event` (`tool_started`), `load_session`</sub>

## 7. AI assistants, models and usage

- [ ] The **Model** chip first picks the AI service (Claude Code or Antigravity), then lists only that service's models. <sub>`list_models`</sub>
- [ ] Claude's models come from the installed Claude Code (asked once per CLI build), else from a built-in list: Sonnet, Opus, Fable and Haiku. Models that need a newer Claude Code are shown but cannot be picked. <sub>`list_models`</sub>
- [ ] Antigravity models (Gemini Flash Low/Medium/High, Claude Sonnet/Opus Thinking, GPT-OSS) have their effort in their name, so they get no effort picker. <sub>`list_models`</sub>
- [ ] For Claude, the effort (Low, Medium, High, Xhigh, Max) is picked in the same menu, shown on the chip, and remembered. <sub>localStorage `effort`, `send_message`</sub>
- [ ] A service that is not installed or not logged in is locked in the menu, with **Log in**. The app never picks a locked model by default. <sub>`list_models`, `login_provider`</sub>
- [ ] **Log in** opens the service's login in a terminal window. The status is checked again when the person comes back to the app. <sub>`login_provider`, `provider_status`</sub>
- [ ] A session keeps the service of its first message. Opening an Antigravity session switches the chip to its models. If the service changes later, the new AI gets a summary of what was said, and the old conversation can be resumed. <sub>`send_message`</sub>
- [ ] The model chip is disabled while the AI answers. <sub>—</sub>
- [ ] With Claude, a small meter shows the 5-hour and weekly plan limits. Clicking it shows when each one resets. Usage is shared across all sessions. <sub>`ai_usage`, event `chat-event` (`plan_usage`)</sub>
- [ ] The usage details refresh from a reload button, which spins while it checks. Results are reused for one minute unless forced. A failed refresh says the data shown is cached. "Not signed in" is shown for an API key or no login. <sub>`ai_usage`</sub>
- [ ] Antigravity shows no usage, because it does not publish it. <sub>`ai_usage`</sub>

## 8. Specification drawing (Excalidraw)

- [ ] **Artifacts** (or **Ctrl+B**) shows or hides the session's artifacts beside the chat: its drawing, its files and the project's files. In a narrow window they take the place of the chat. It is hidden at first, and each session keeps its own. When an answer makes or changes a drawing, a spreadsheet or another file, it opens beside the chat as soon as it is there. <sub>`session_results`, `load_scene`</sub>
- [ ] Edits made by hand are saved by themselves, once, after a short pause. Content already on disk is not saved again. <sub>`save_scene`</sub>
- [ ] While the AI draws, the person's saves wait. The AI's changes and the person's edits made since are then merged, and nothing is lost. <sub>`save_scene`, `load_scene`, event `chat-event`</sub>
- [ ] The drawing reloads when the AI changes it. A failed save or load is reported. <sub>`load_scene`</sub>
- [ ] Text in a box wraps, and the box grows to fit its label. <sub>—</sub>
- [ ] The drawing can be exported as PNG or `.excalidraw`, through a native save dialog. <sub>`write_file`</sub>
- [ ] The canvas theme (System, Light, Dark, Plum, Plum dark or Sand; System by default) is remembered and applies at once. On the dark canvas, screenshots keep about their real colours. <sub>localStorage `canvasTheme`</sub>

## 9. Separate diagram window

- [ ] The drawing can move to its own window (1100×800, titled "<session> — Diagram") and back. <sub>`open_diagram_window`, `dock_diagram_window`</sub>
- [ ] There is only one diagram window, and it follows the session selected in the main window. <sub>event `diagram-session`</sub>
- [ ] Closing the diagram window directly shows the drawing in the main window again. Closing the main window closes the diagram window too. <sub>event `diagram-docked`</sub>

## 10. The AI's tools (MCP server)

The AI gets these tools in every session. Their answers are written for the
AI, and mistakes come back as readable tool errors.

### Drawing tools

- [ ] `diagram_summary` lists the drawing's elements: ids, kinds, texts, positions and sizes.
- [ ] `diagram_add_box` adds a box with a label and returns its id and real size.
- [ ] `diagram_add_text` adds free text (a title, an explanation, a red note). It can be placed relative to an anchor (below, right or above) or in a screenshot's own pixels.
- [ ] `diagram_add_pointer` draws an arrow from a note to a spot, which can be an anchor name or pixel coordinates on a screenshot.
- [ ] `diagram_add_highlight` outlines part of a screenshot or of the canvas, with no fill.
- [ ] `diagram_add_arrow` connects two elements with an arrow, which can have a label.
- [ ] `diagram_add_frame` adds a named frame that groups one screen or one part.
- [ ] `diagram_add_image` places a PNG on the drawing. It only accepts files from the session folder.
- [ ] `diagram_set_text` changes the text of a text, box label, arrow label or frame name.
- [ ] `diagram_move` moves an element. Its label, frame content and arrows follow.
- [ ] `diagram_delete` deletes elements with their labels and attached arrows.
- [ ] The tool answers warn when elements overlap. An unknown anchor answer lists what can be targeted. Escaped line breaks (`\n`) become real ones. A missing drawing file is reported.

### Odoo tools

- [ ] `odoo_screenshots` takes every requested page of a fresh local Odoo database in one call, logged in as admin, and saves them in the session's `screenshots/` folder. For each screenshot it returns a map of what is on it: fields, labels, buttons, columns, tabs, and report texts. Two screenshots with the same file name are refused. The first call for a version and set of modules makes the database, which can take minutes.
- [ ] Screenshots can show a record in a given state (a scenario): a copy of the demo record is made and changed through Odoo's own buttons, values and activities, with a button clicked, a warning pop-up or a wizard opened. The original record is never changed, and the copy is removed afterwards.
- [ ] On a protected database, prototypes, scenarios and missing apps are refused, with a message the AI passes on.
- [ ] `odoo_views` reads, in seconds, what each model's screens hold from Odoo's own views: every field, button, tab and list column with its label and tab, when it is hidden, and what only a setting or some users show.
- [ ] `odoo_model` gives everything Odoo has on a model from the whole source of the version (Community and Enterprise): the fields each module adds, statuses, view buttons, and methods several modules override. With `fields` it gives full details.
- [ ] `odoo_where_used` shows where a field or method name is used across all modules: which modules define or override it, and which code and views use it.
- [ ] The model "knowledge graph" behind `odoo_model` and `odoo_where_used` is built once per version from the source (`graph_build.py`) and kept as `graph.json`, beside the source and never in it.
- [ ] `odoo_look_up` answers one question in one call, for one or several versions: the labels on the screens (menus and settings with their path; fields and buttons with their tab and section, when they are hidden or locked, and who sees them), the code asked for, every use of a name, and what the session's database has of its own (Studio fields with how many records fill them in and what uses them, automations, custom modules). It never reads records. The answer is cut before it gets too long for the AI to read at once, and says when to stop looking.
- [ ] The labels and code of each version are kept in one search file (`knowledge.db`), made in the background when the app starts, after a download, an update or when a folder is linked, and again when the source changes. If it is not there yet, the first question makes it (about half a minute).

### `spec_build` (the whole spec from one plan)

- [ ] `spec_build` builds the whole drawing from one plan: the title, the need, business context, numbered sections (as-is, to-be, config) with real Odoo screens, red notes pointing at what they are about, new fields drawn where they will appear, dashed links between screens, and test cases.
- [ ] Calling it again replaces what it built before. Elements added by hand stay and are kept below the new spec.
- [ ] Before any screenshot, the plan is checked and mistakes are refused. At least one section is needed. Screen names must be unique. A `model:` page must name a new model of the prototype. A new field's place must be "below" or "right". A link must name existing screens. A section can have at most 8 lines, and a note can only be a few lines long. A note's side must be left or right.
- [ ] Wording that reads like code (for example `action_cancel()`) is flagged, because the readers are business people. Comparisons such as "Total > 5,000" are rewritten as "Total above 5,000".
- [ ] New fields, models and buttons are really created on the local database (like Studio, as `x_` records) just for the screenshots, then removed. This way, to-be screens show them in their real place. New fields the plan lists but did not prototype are prototyped anyway.
- [ ] Each screenshot opens the tab that holds what its notes point at. The chatter is hidden unless something points into it.
- [ ] Layout rules: notes go on the side nearest to what they point at. Header-button notes go above the screen, or move to a side column when crowded. List-column notes go below. Colours rotate so neighbours differ, and orange is kept for conditions and cases. Notes can sit in empty space inside a screenshot. Screens can be placed side by side.
- [ ] Links between screens run in their own lanes and margins. They never run through a screenshot or a note, and their labels sit in the gap between screens.
- [ ] The finished layout is checked, and the AI is warned to fix: a note covering a screenshot, an arrow crossing a screenshot or a text, two arrows crossing, or two arrows running on the same line. Warnings from the previous plan are still reported.
- [ ] Anchors can be a technical name (`validity_date`), a kind plus a name (`label:`, `field:`, `button:`, `column:`, `tab:`, `text:`, `row:`), or the visible text.
- [ ] A pop-up that Odoo could not open is drawn beside the screenshot instead.

## 11. Instructions and guides the AI gets

- [ ] Every session gets the general instructions (`assistant_core.md`): who Obis helps, how to answer, the data rule, checking what is possible first, which guide to read for which request, rough effort only when asked, never prices.
- [ ] Built-in guides are written into each session's `guides/` folder and refreshed when the app is updated: odoo-howto, version-comparison, gap-analysis, process-map, dev-spec, analysis, impact-check, lessons, moving-to-sh, odoo-online, odoo-sh, spec-patterns, upgrade-impact. The AI reads them only when they are needed.
- [ ] `odoo_compare` tells the AI what changed between two versions on this computer: apps, models, fields and their properties. A value that cannot be read is never reported as a change. <sub>tool `odoo_compare`</sub> For the given apps it starts with the menus, settings, buttons and tabs that only one version has, or that have another name or place.
- [ ] Files the AI makes go into the session's `outputs/` folder and appear in Artifacts.

## 12. Skills

- [ ] The Skills page lists built-in skills (the guides, read-only) first, then the person's own skills by name. They can be searched, for example by source "like Odoo", and sorted newest first. <sub>`list_skills`, `read_skill`</sub>
- [ ] A new skill is written in a form (name, description, instructions) and saved. Its id comes from its name ("Stock valuation check" becomes `stock-valuation-check`). A name that is empty or already taken is refused. <sub>`save_skill`</sub>
- [ ] **Write with AI** asks Claude Code to draft a skill from a description. The draft opens in the form and is saved only when the person saves it. Claude Code must be installed and logged in. <sub>`write_skill_with_ai`</sub>
- [ ] Any skill can be duplicated (from ⋯, or several at once with their checkboxes) into an editable copy, and exported as a `.md` file. Own skills can be deleted, but built-in skills never can. <sub>`duplicate_skill`, `export_skill`, `delete_skill`</sub>
- [ ] `/skill-id` in a message makes the AI follow that skill. Own skills are copied into each session with an index the AI reads. <sub>`send_message`</sub>

## 13. Databases page

- [ ] The page lists every local database in one list. For each one it shows the name, version, apps (named the way people know them), size, last use (in plain words), status, and its project. <sub>`list_databases`, `database_projects`</sub>
- [ ] Search works like Odoo, with facets for name, app and database ID that must all match. There are filters for version and running status, sorting by column header, and pages of 20. <sub>—</sub>
- [ ] **New database** suggests the next numbered name (db-19-3) and lets the person choose the version (only versions on this computer), Enterprise (only where it is set up), apps and demo data. A name the person typed is kept when the version changes. The page says that creating takes a while and shows what a busy database is doing. <sub>`database_form`, `create_database`</sub>
- [ ] The row menu (⋯) has Open, Start and Stop, Rename, Duplicate (a copy with its files), Reset to fresh (same name and apps, everything else lost), and Delete. Reset and Delete tell how many sessions use the database and ask for confirmation. <sub>`start_database`, `stop_database`, `rename_database`, `duplicate_database`, `reset_database`, `delete_database`</sub>
- [ ] Deleting a database that other sessions use is refused. <sub>`delete_database`</sub>
- [ ] Actions apply to the selected databases. Custom modules or a Studio export can be added only to databases outside projects. <sub>`own_database_customizations`, `install_project_customization`</sub>
- [ ] With no databases, the page invites the person to create the first one. If projects cannot be read, the databases are still listed. <sub>—</sub>
- [ ] The app only lists or deletes databases whose name starts with `specs_`. It never restores a client backup. <sub>`list_databases`</sub>
- [ ] Odoo servers keep running between chat turns and stop when the app closes. A server that does not stop when asked is killed after a timeout. <sub>app exit</sub>
- [ ] At start, databases left by older app versions are found and recorded, with their apps. <sub>startup</sub>

## 14. Settings and Odoo versions

- [ ] Settings opens and closes from ⚙ in the sidebar. Each change is saved at once, without a Save button. <sub>`get_settings`, `save_settings`</sub>
- [ ] **General**: the default Odoo version and demo data for new databases, the theme (System, Light, Dark, Plum, Plum dark or Sand), the text size, and **Open setup**. A broken settings file is moved aside as `settings.json.bad` and the defaults are used. <sub>`get_settings`, `save_settings`</sub>
- [ ] **AI services** lists each service as connected, or with a **Log in** button. <sub>`provider_status`, `login_provider`</sub>
- [ ] **Odoo versions** lists the versions on this computer at once, with their editions, size, last update and folders. The versions published on GitHub load next to them. The page says when GitHub cannot be reached, and the list scrolls. <sub>`odoo_versions`, `odoo_published_versions`</sub>
- [ ] A version can be updated now or removed. Versions older than a week are updated quietly at start. Folders the person linked are never changed. <sub>`update_odoo_version`, `remove_odoo_version`, startup</sub>
- [ ] A version can be downloaded: Community then Enterprise, each with progress. Community only can be chosen. Enterprise can be added later, also next to a Community folder the person already had. If Community fails, the download stops and says why. <sub>`download_odoo`, event `setup-progress` (keys `community:<v>`, `enterprise:<v>`)</sub>
- [ ] After Community is downloaded, Odoo's Python packages are prepared, so the first spec is fast. (Changes in the rewrite: the Docker image replaces this.) <sub>`download_odoo`</sub>
- [ ] The page says whether the GitHub account can download Enterprise, and offers to connect GitHub only for downloading. "No access" shows as "not available yet", never as a crash. (Changes in the rewrite: connecting is done with an in-app device code.) <sub>`github_status_cmd`, `github_connect`</sub>
- [ ] A folder the person already has can be used for a version's Community or Enterprise, either for a version already here or for a new one. (Changes in the rewrite: this moves to the **Advanced** settings.) <sub>`use_odoo_folder`</sub>
- [ ] Downloads share one repository per edition that holds only the latest commit of each version, so each extra version costs little to download. <sub>`download_odoo`</sub>

## 15. App updates

- [ ] When a newer version is out, a banner says so. **What's new** shows the release notes. It stays hidden when the app is up to date, in development builds, and when GitHub cannot be reached. <sub>`check_update`</sub>
- [ ] **Update now** downloads the `.deb` (only from this app's own GitHub releases), installs it after a password prompt, and restarts. If it fails, it says why and offers to try again or wait until later. <sub>`install_update`</sub>

## 16. Data the app stores (for the rewrite)

| Where | What |
| --- | --- |
| `~/OdooSpecs/<Project>/<session-id>/` | `session.json` (title, times, provider, conversation ids, hosting, version, access, other AIs' conversations), `spec.excalidraw`, `transcript.jsonl` (one JSON line per entry), `screenshots/`, `attachments/`, `outputs/`, `guides/`, `skills/` + `INDEX.md`, `odoo.json` (chosen database), `odoo-progress.txt`, `odoo-needs-database.txt`, `project` (owning project after a move), `.agents/mcp_config.json` (Antigravity) |
| `~/OdooSpecs/.sessions/` | Sessions without a project. A folder never moves, because the AIs resume a conversation by its folder. |
| `~/OdooSpecs/<Project>/.removed` | Marks a deleted project whose folder still holds sessions moved elsewhere |
| `~/OdooSpecs/<Project>/.context/` | `description.md`, `instructions.md`, `memory.md`, `project.json` (default database, exceptions), `attachments/`, `modules/` (uploads, `.import.json`), `databases/<db>.json` (per-database module records) |
| `~/OdooSpecs/.skills/` | The person's own skills, one Markdown file each with front matter |
| `~/.config/odoo-dev-specs/settings.json` | Provider, default version, demo data |
| `~/.local/share/odoo-dev-specs/runtime/` | `sources/repos/{odoo,enterprise}`, `sources/<version>/{odoo,enterprise}` (worktree or link), `venvs/<version>`, `ssh/` (app key), `data/filestore`, `state/servers.json` and logs, `databases.json` (catalog), `graph.json` per source |
| `~/odoo-versions/` | Visible download folder, one folder per version |
| PostgreSQL | Databases named `specs_db_<19>_<n>` / `specs_db_saas_18_2_<n>`, shown as `db-19-1` |
| UI localStorage | `textSize`, `canvasTheme`, `effort`, `sidebar.openClients`, `sidebar.closedSections`, order, and spec panel state |
| Read only | `~/.claude/.credentials.json` (or `$CLAUDE_CONFIG_DIR`) for plan usage |

## 17. Not carried over

These are dropped on purpose (see PLAN.md):

- Importing data from the old app. The new app starts empty, and old installs are removed by hand.
- Connecting GitHub with an SSH key (the app's own key, added through `gh` in a terminal). It is replaced by an in-app device code, with HTTPS downloads and the token stored in the keyring. <sub>`github_connect` (SSH form)</sub>
- Installing PostgreSQL, Python/venv, Git, Chrome and poppler on the computer with `pkexec`, and **Repair PostgreSQL**. Docker replaces them. <sub>`install_tools`, `repair_postgres`, `prepare_odoo` (host venv form)</sub>
- Detecting odev worktrees and the usual folders automatically (`use_found_sources`, the "found" list in setup). It is replaced by the Advanced "use existing folder" setting. <sub>`use_found_sources`, `use_source_folder` in setup</sub>
- The app's own data paths and name (`odoo-dev-specs`) change with the rebranding to `obis`.
