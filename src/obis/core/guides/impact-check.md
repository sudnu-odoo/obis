# Impact check: what else does this change touch?

Read this before proposing any change to existing behaviour: a changed rule, a new step in a flow, a field that changes meaning, something done "before" or "after" what Odoo does. The goal: find what the change breaks or alters that nobody asked about, and design it so it does not.

Search first, conclude second. Never say "no impact" from memory. `odoo_look_up` with an exact name (e.g. `stock.picking.button_validate`) gives every module's part of it, and `odoo_where_used` every code and view using a field: start there, then read only the places that matter.

This guide says where to look, never what a version does: Odoo changes how it values stock, posts entries and locks periods from one version to the next. Take every fact from the source of the version asked about.

## 1. Scale the check to the change
| Change | Check |
|---|---|
| A label, a new field shown only for information | Skip |
| A new isolated field or screen | Quick: does something with that name already exist? |
| A changed rule, flow step, compute, domain, view or access right | Full check (sections 2 to 4) |
| Renaming, removing, or changing what a field means | Full check, plus the client's own setup (section 4) |

## 2. Follow the flow downstream, in the source
Odoo documents chain: one action writes the next document. Trace what the changed step creates or updates, and what reads it after. Typical chains to follow:
- **Stock → valuation → accounting**: a validated stock move has a value, and the accounting follows from it. How and when differs a lot by version (an entry for each move, or one at the invoice or the closing): look up what the move writes and what reads its **date**, **quantity** and **cost**, then say what a backdated, cancelled or differently priced move changes.
- **Sale / purchase → delivery / receipt → invoice → payment**: quantities delivered or received decide what is invoiced; prices and taxes flow to the invoice.
- **Manufacturing**: components consumed and finished products produced make stock moves, hence valuation too.
- **Accounting rules that refuse changes**: the **lock dates** (no entry before them), posted entries that cannot be edited, reconciled lines, fiscal years, tax reports already filed.
- **Costing methods**: with FIFO or average cost, check whether the version orders moves by date and recalculates later ones: if so, a move inserted in the past changes them.
- **Multi-company and multi-currency**: which company and currency each document uses, and the rate at which date.
- **Reports and analysis** built on these documents (stock valuation, aged balances, margins): they change too.

For each step: say what the change alters there, in plain words.

## 3. Who else uses the same thing
Checklist for a rule that blocks or changes a step (go through every line):
customer portal (signing, paying online) · e-commerce orders · duplicating a record ·
import · list / batch actions · mobile and barcode apps · scheduled actions · API.

- Other screens, reports, automations and modules that read the same field, button or rule.
- Other ways the same records are made or moved on: import, duplicating a record, the customer portal (signing, paying online), e-commerce, email, scheduled actions, other apps. A rule that blocks a button must also hold on those paths.
- Edge cases: several records at once, archived or cancelled records, zero quantities, several companies.

## 4. The client's own setup
With a database in the session, `odoo_look_up` shows its Studio fields, automations and custom modules: say what is already there, what blocks the change and what overlaps. Without one, or for what it does not show (saved filters, dashboards, outside systems), list them in the chat, not in the drawing, as **questions to confirm with the client** ("Do any of your reports use the Delivery Date?").

## 5. Revise the proposal
When the change has side effects, do not just warn: **redesign it** and say why in one or two plain sentences.
Example of the shape, not of the facts: "Backdating a delivery would change the cost of later ones and reach into a closed period. Instead: keep the real date on the move and add an 'Effective date' field shown on the delivery and its report." Then the spec shows the safer design, with a short **Impact** note listing what else changes.
