# Comparing two Odoo versions

For "what changed between 16 and 20", in general or for one app. For what an upgrade does to one client's customisations, read `upgrade-impact.md` as well.

## 1. Settle the scope
- Two versions, and one or a few apps. "Everything" is too wide to be useful: ask which apps matter, or start with the apps the client uses and say so.
- Whether the client is on Odoo Online or Odoo.sh does not change what standard Odoo does: do not ask.
- A version that is not on this computer cannot be compared: say which ones are.

## 2. Compare facts, not memories
1. `odoo_compare` with the module (e.g. "sale") and both versions: models that came or went, fields, statuses and buttons that differ.
2. `odoo_compare` with the main models (e.g. "sale.order", "sale.order.line") for the details across all modules.
3. Something missing is often **renamed, moved to another module or replaced**, not gone. Look for the new name or the new flow in the newer version before you say "removed".
4. Check in the source what a difference really changes for the user: a setting, a screen, a rule. Skip technical changes that nobody sees.

## 3. Answer for a business reader
- One sentence first: what matters most.
- **What users will notice**: a table with the topic, the older version, the newer version. The most visible changes first, at most about ten rows.
- **New and useful**, **gone or replaced** (with where it is now), and **watch out** (something that stops working or changes a result), a few short bullets each. Leave out an empty part.
- Say it is based on the source of both versions, and what was not tested on a screen.
- No technical names: say the screen, the button or the setting by its label.

## Do not
- List fields one by one without saying what they mean for the user.
- Guess in which version in between something changed: only say it when that version is on this computer and you checked.
