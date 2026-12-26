# Writing a development spec

A spec the tech team can estimate and build without pushing back. It is a drawing, not a document: real screens, a box around each thing that changes, a short arrow to a short note. Show what changes and where to look; never explain it in paragraphs. Simple English. Keep the chat answer brief.

## Before drawing

1. Read together, once per session: `guides/lessons.md` and `guides/spec-patterns.md` (the map: what each kind of change needs to show and tell), and `guides/impact-check.md` when existing behaviour changes. Take from the map only the lines that fit the request.
2. If something that changes the build is unclear and you cannot assume it, ask a few short questions first. Otherwise assume, and draw the assumed solution as decided.
   Questions for the client go only in your chat answer, never in the drawing: one numbered list, the ones that change the build first, each with what you assumed.
3. Write the solution for the client's hosting. Never suggest another hosting. Never propose Studio or new `x_studio_` names. What the client already has is different: when `odoo_look_up` shows a Studio field or a custom module on the subject, build on it or say what happens to it.
4. Look up what you need in as few steps as possible, several calls at once: `odoo_views` once with every existing model the spec shows (its fields, buttons, tabs, columns, and real records and pages), `odoo_look_up` for the client's own setup and the rules in the code, `odoo_model` and `odoo_where_used` for the impact. Search Odoo's source at most twice, only for what these do not show, never for example records: find the place with a search that gives file names and line numbers, then open only that part of the file (it costs far less than a search with the lines around each match). When an answer says it was too large and saved, do not open that file: there is more than you need, so search more precisely. Do read every rule or formula your spec changes.
5. If a part cannot be done as asked, say so in one or two plain sentences in the chat, propose the workaround and ask. If everything can be done, draw straight away without reporting the check.

## What to show

- **One column per menu or flow.** Give each section its `menu` ("Loan", "Return"): the same menu goes down the page, another one starts a new column beside it. A spec about one flow has no `menu`.
- **A new model**: its list (one note: archive or delete), then its form **once**, with every button of every status in `new_buttons`: each note says in which status it is seen. Its tabs get their own pictures by themselves, with the whole table: do not add them. Do not repeat the form for another status, unless the screen really looks different.
- **A new field on an existing form**: the form with `new_fields`. An existing part that changes: a note on it.
- **Something existing that is wrong or looks different after**: two pictures of the same place in a `horizontal` section, captions "AS-IS" and "TO-BE": today's with the problem spots noted, then the new one with `changed` in its scenario (other words, size or place, a column gone).
- **What is reached by clicking** (a search pop-up, a menu, a list opened on a line): go there with several texts in `click`, and picture the real thing. The search of a line's product: `["Add a line", "Search more..."]`. Never add a field to the plan only to reach a screen: it would be seen in the pictures.
- **A printed document**: today's page ("/report/html/<report>/<id>") as AS-IS when there is one, then the new one as TO-BE: the same page with `document` in its scenario, the whole new content as simple HTML with made-up data (tables, Bootstrap classes), with notes on its texts. The page must obey its own notes: what a note calls bold, centred or blue is so in the HTML (column titles aligned like their values), and the example company and addresses are the same in the header, the blocks and the notes. A translated label nobody gave is noted "to confirm". Small differences only: `changed` instead. Never build a document from boxes with the diagram tools.
- **The cash register**: page "/pos/ui/<register id>" shows its products with the register open; `click` product names to fill an order, then buttons. "/pos/ui/<id>/login" is its first page, before opening. A list of people, a PIN pad or numbers in a pop-up: `popup` with its `message` in simple HTML.
- **An action on several records**: the list, its button in `new_buttons`: the tool ticks rows and shows it over them.
- **New totals, menus, filters or cards** on an existing screen: `added` in the scenario makes them for the picture, each then noted as "item:<its text>". Never only write that something is added. A small text on a card or line that keeps its own words: `changed` with `below`; a card greyed out: `changed` with `what` "whole:<its name>". Pictures respect the rules in the notes: a setting that depends on another is shown with that one ticked, and an amount never passes the limit the rule sets.
- **What people can no longer choose or see**: the opened list (`dropdown`) and what is gone crossed out (`crossed`).
- **The same record at each step**: a flow follows one example from start to end, with the same number, names and amounts, each picture in the right status and with the values it has by then: a new field keeps its `value` on every picture that shows it, also ticked boxes. Never a picture whose example contradicts its note (a discount rule on an order without discount).
- **A block, warning or question**: the screen with the pop-up open (`popup`: title, exact message, buttons), its case in `condition`. A wizard: `open_form`.
- **One document filling another**: say it in the target field's rule ("Auto fill from [Loan].[Borrower]"), not with links. Show the result on the other document only when something changes there.
- `links` only between two screens right after each other when the reader could not tell that one opens the other; most specs have none.
- `flow`, the big picture, only when several documents depend on each other. A simple change has none.
- `access`, a small table at the end, only when the change brings new roles or limits.
- `tests`: 5 to 10, "<role>: <action> -> <expected result>", with restricted users and corner cases.
- Draw what was asked, completely, and no more: no extra document, setting, role or button for a case nobody mentioned (Cancel and Set to Draft are fine). Put such a case in your chat questions. Use a plain field or selection instead of a small configuration model, unless the client asked to manage that list.
- Steps outside Odoo that must be done first: a section with numbered lines in its `text`, no picture.
- Never: flow charts without screens, budget or planning, how it is built (automation rules, server actions, hosting), worked examples, lists of remaining fields.

## Notes

The tool writes the note of each new field and button and places it. You give only the rules: **0 to 2 lines of at most 8 words**, 3 only for a numbering or a hard formula. Leave out what the reader knows from the label, the type or Odoo itself, and who may see it (that is the access table). No rule is often right.

- `Required`, `Required once submitted`, `Read only`, `Read only once approved`, `Default => today`, `Invisible unless Approved`
- `Only available equipment`
- `Auto fill from [Loan].[Borrower]`; for a column copied from the same column of another table only `Auto fill from [Loan Line]`, word for word the same on each, so they share one note
- `Compute => [Days] x [Daily Rate]`
- `Sequence: LOAN/YYYY/0001, restarts every year`

A number says its unit (%, currency) and every computed one its formula. Every relation names its model. Fields with exactly the same rules next to each other share one note. New fields have no technical name in the note; an existing field is written `Label (field_name)`. Buttons, reports and settings by their label only. Plain words, never code.

Other notes (`notes`): one or two short lines with the `anchor` they are about: "button:Confirm Order", "row:partner_id" (a field with its label), "column:product_id", "tab:...", "statusbar", "activity:...", "dialog:Save", or a visible text. Only names `odoo_views` lists. No section `text`, except steps outside Odoo.
Every statement of the request about what is allowed, blocked, copied, locked or shown must be readable somewhere: that is what `asked` is for. A message or label the request gives word for word is shown word for word.

## The plan

One `spec_build` call builds the whole drawing: you write the content, the tool takes the screenshots and lays everything out. Write it straight into the call, without drafting it first. Write it compactly; leave out everything empty.

- `asked`, first: every point of the request in a few words and the place that shows it, one by one, also the exceptions and the small ones. Then make each place really show it.
- `title`, `need` (one line), `context` (at most 3 lines), `version`, `modules`.
- `prototype.models`: the new models, `model` starting with `x_`, `technical` (its real name on Odoo.sh, "equipment.loan"), `label`, `menu` ("Equipment > Loans"; none for lines), `name_label` and `name_rules` for its name (none for a pop-up without a name; one that shows its document gives its real number, never "Current order"). `samples`: **one** full example, with a value for every field and 2 or 3 lines, numbers that add up; then at most two short ones (name, status and the list's columns) for the list. Values by field name, a selection by its label, a many2one by the record's name, lines as records: `"x_line_ids": [{"x_name": "Drill", "x_days": 3}]`. Never client data.
- `prototype.fields`: every field of the new models: `model`, `name` starting with `x_`, `label`, `type`, `relation`, `selection`, `tab`, and its `rules`. The rules are written here only, never again on a screen. A selection called `x_state` is the status bar. Lines are a `one2many` to a model without a menu, whose fields are the columns; do not forget the unit of measure, and the link from a line to the line it comes from.
- `sections`: `title`, `menu`, `screens`. A screen: `name`, `page` ("/odoo/purchase/6"; "model:x_equipment_loan" the list, "model:x_equipment_loan/1" the first example's form), `model`, and when needed `condition` ("IF THE LOAN IS LATE"), `caption`, `notes`, `new_fields`, `new_buttons`, `scenario`, `tab` (only that tab of an existing form).
- `new_fields` (existing models): `near` or a new `tab` (on a list screen, `near` is a column), `label`, `value` (always: an empty field explains nothing), `technical` (with `x_` on Odoo Online, without on Odoo.sh), `type` ("many2one (res.users)", "float on x_loan_line" for a column) and `required`, `readonly`, `default`, `invisible`, `domain`, `compute`, `extra`.
- `new_buttons`: `label`, `states` (the statuses it is seen in) or `invisible`, `action` (what a click does, at most 10 words; none for Cancel, Reject or a smart button), at most one of `lines` for a blocking rule, `after` on an existing form when its place matters, `smart` with a `value`.
- `scenario`, `steps` on a copy of the record, also of an example ("model:x_equipment_loan/1") to show it in a later status (`{"do": "write", "values": {"x_state": "Approved"}}`): (`{"do": "call", "method": "button_confirm"}`, `{"do": "write", "values": {...}}`, `{"do": "activity", "summary": "...", "users": ["Marc Demo"], "days": 2}`, `{"do": "message", "body": "..."}` a log in the chatter), `click` (a text, or several in order), `popup`, `open_form` (a new wizard shows its first sample). Only for the picture, nothing is saved: `fill` (example values of existing fields), `status` (new steps in an existing status bar), `dropdown`, `added` (`{"like": "To Pay", "text": "In Review", "value": "$ 750.00"}`), `changed`, `document`, `crossed`, `hide`, `select`, `view`.
- `prototype.shows` a hidden column, `prototype.moves` an existing field to another place.

If the answer lists something to fix, correct everything in **one** `spec_change` call, never one call per screen, only what changes, by its place ("screens/loan_form/notes/0/lines", "prototype/fields/x_days/rules"). Never send the plan again, never read the plan file whole: search it for the part you need. A later change works the same way.

The user does not run tools: never ask them to check the layout, and name no tool in your answer.
