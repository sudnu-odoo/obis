# Comparing two Odoo versions

For "what changed between 16 and 20", in general or for one app. For what an upgrade does to one client's customisations, read `upgrade-impact.md` as well.

## 1. Settle the scope
- Two versions, and one or a few apps. "Everything" is too wide to be useful: ask which apps matter, or start with the apps the client uses and say so.
- Do not ask for the hosting: it does not change what standard Odoo does.
- A version that is not on this computer cannot be compared: say which ones are.

## 2. Compare facts, not memories
- In one step: `odoo_compare` with the app's main modules (for quotations: "sale", "sale_management"), and `odoo_look_up` with both versions for the rules behind the subject.
- "Not in the new version under this name" is not "removed": it is often renamed, moved to another module or replaced. Look for the new way in the newer version first, with one more call for all of them.
- Skip technical changes that nobody sees.

## 3. Answer for a business reader
- One sentence first: what matters most.
- A table with the topic, the older version, the newer version: the most visible changes first, at most 8 rows, one short line per cell.
- Then **watch out**: what stops working or changes a result after an upgrade, at most three bullets.
- Say it is based on the source of both versions, not tested on a screen.
- No technical names: the screen, the button or the setting by its label.

## Do not
- List fields one by one without saying what they mean for the user.
- Guess in which version in between something changed: only say it when that version is on this computer and you checked.
