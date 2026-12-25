# Map of customizations

What each kind of change usually needs in a spec: **Show** = its pictures, **Tell** = the rules people forget. A request is often several kinds together: use the lines that fit and skip the others. It is a guide, not a form: never add a picture or a rule the request has no use for, and draw a request that fits no line with your own judgement.

## Screens and data

- **New field on a form.** Show: the form with the field filled in (`value`). Tell: required when, editable until when, where its value comes from, what it copies to. If it belongs in the list, a filter or a printed document too, show that place.
- **New column on a list or on lines.** Show: that list, one example value per row. Tell: the formula, and the total under it when it adds up.
- **New document (model).** Show: its list, its form with a full example, then one picture per moment that really looks different. Tell: numbering, statuses and what moves it from one to the next, what is locked once done, who can go back.
- **Lines under a document.** Tell: the unit of each quantity, the link to the line they come from, what happens when more is used than remains.
- **Master data the client manages** (types, categories, rules). Show: its list with 2 or 3 examples. Tell: archive or delete, what the documents take from it.
- **Setting.** Show: the setting on its page, then what changes on the documents: one case per value when both matter. Tell: per company or global, the default, and that empty means no restriction.
- **Computed or cumulative value.** Show: an example whose numbers add up. Tell: the formula in words; in which order records count (by date, not by entry) and what a late, corrected or cancelled one changes for those after it.

## Flows

- **Approval.** Show: the button that asks, the status bar with the new steps, the approver's activity, then approved and refused. Tell: who approves at each level and from which amount, what is locked while waiting, that a refusal needs a reason and goes back to whom, what a change after approval does, what if the approver is also the one who asks.
- **Approval rules table.** Show: its form or list with the levels filled in. Tell: which rule wins when several fit, and what happens when none does.
- **Status bar.** Show: `status` for new steps on an existing form. Tell: whether people can click it (usually not: only the buttons move it).
- **Action on several records.** Show: the list with rows ticked and the button over it (put `new_buttons` on the list screen), then the result. Tell: what happens to ticked records that do not qualify: the whole action stops, or they are skipped and told.
- **Block or warning.** Show: the message over the screen where it happens, with its exact words and example numbers. Tell: whether it can be passed, by whom, and that import and other apps follow the same rule.
- **Wizard.** Show: the pop-up filled in (give its model one sample), then what it made.
- **Document made from another.** Show: the button, then the new document with what was filled in. Tell: what is copied, what stays editable, the link back (a smart button), whether a second one can be made and for how much.
- **Money given then accounted for** (an advance, a deposit). Show: each ending on its own: exact, money returned, money to pay extra. Tell: the accounts debited and credited in each, when the entry is posted, what stays open until then.
- **Signature.** Show: the document with each signature, name and date (field type `signature`). Tell: when it is asked, and that it cannot be changed after.
- **Reminder or scheduled check.** Show: the activity or email as received. Tell: when it runs, for which records, who gets it, that it is not sent twice.

## Access

- **Who sees what** (by unit, branch, team, warehouse). Show: where it is set on the user; an opened list with what they can choose and, crossed out, what they cannot (`dropdown`); the lists and menus with the hidden rows crossed out (`crossed`); the same for each document that follows the rule. Tell: a user with several values, one with none, records without a value, what shared records and transfers between two values do, reports and totals.
- **Moving a user to another value.** Show: before and after, side by side. Tell: what happens to what they made earlier.
- **Special role.** Show: what this role sees that others do not (a button, a menu). Tell: which existing role it adds to.
- **Hiding a price or a cost.** Check: products, pricelists, order lines and totals, analysis reports, stock moves, invoices, PDFs, the chatter, pivot measures, list actions.

## Other systems

- **Sending to another system.** Show: the connection's settings with a test button, the codes each side uses on the records concerned, the button or moment that sends, and the document after, with the request and the answer in its chatter (`message` step, a short example of the data in full). Tell: which records qualify, which field goes to which, where the other system's number is kept.
- **Receiving from it.** Show: the document after the answer came, its log in the chatter. Tell: how it is matched, partial or different quantities, the same answer twice, an unknown code.
- **When it fails.** Show: the error as the user sees it, and how to send again. Tell: what the user can still do by hand and the warning they get, cancelling after it was sent, no answer.
- When the other direction works the same way, say only what differs.
- Steps done outside Odoo, before anything works (an account, keys, addresses to allow): a short section of numbered lines in its `text`.
- **Import.** Show: the list after it. Tell: the columns expected, how existing records are found, what a wrong line does.

## Output

- **Printed document (PDF).** Show: today's (page "/report/html/<report>/<id>") beside the new one as a real page (`document`), each change noted on the new one: source field; a computed value gets its formula. Tell: date format, language, what repeats on each page.
- **Report or analysis.** Show: the report with its rows and columns (`view`: "pivot"); for a new one, its columns as a new model's list with example records. Tell: where each column comes from, filters and dates, what is left out.
- **Dashboard or smart button.** Show: the button with a count, then the list it opens. Tell: what is counted.

## Attached reports

When a message lists attached reports, the person wants the client's document mapped onto Odoo's standard report:
1. Read the attached `.md` (the report's text, page by page, in its original columns; personal data is replaced by [email], [amount] and the like). Look at its layout picture only for where blocks sit: its words are unreadable on purpose.
2. Find the standard Odoo report for that document in the source (its `ir.actions.report`, e.g. the quotation is `sale.report_saleorder`), and take a screenshot of it on the local Odoo with page "/report/html/<report>/<record id>".
3. Compare them field by field: what the standard report already prints (often under another label), what is missing, and where the client wants it. Prefer what Odoo already has (a field, a setting, the report's options) over new development.
4. Draw it like any report change: the standard report's screenshot with a note for each difference ("Client prints PO Number here: standard field Customer Reference, already printed as Your Reference"). Never copy the client's data into the spec: not their names, numbers or references, also not in test cases; use made-up examples (e.g. "PO-12345").

## Lessons from past specs

- "Empty setting = no restriction" is a clean way to keep head-office users seeing everything.
- Default-type settings (e.g. a user's default warehouse) must stay consistent with a new restriction: add a constraint and a test case.
- Restricting by warehouse with record rules covers: warehouse, location (no warehouse OR allowed), operation type, quant, transfer and move (source OR destination allowed).
- Hiding cost or sales price: check products, pricelists, vendor pricelists, order lines and totals, analysis reports, partner totals, move lines, invoices (may need a record-level block), PDFs, chatter tracking, pivot measures, and list actions (e.g. the price list report).
- Check before calling something a leak: custom Group By does not offer float / monetary fields. Some fixes are configuration, not development: removing the Export right (Allow Export group; check the groups that imply it). Typical accepted SaaS limitations: custom filter, pivot measures, records readable by URL through existing access rights, chatter tracking.
