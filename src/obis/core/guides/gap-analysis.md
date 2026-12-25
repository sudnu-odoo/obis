# Score requirements

For a list of requirements or a client's wish list, answered in the chat: how well does Odoo cover it? For the team's spreadsheet with estimates, follow `guides/rfp-gap.md` instead.

## 1. Prepare the list
- Split the text into separate requirements and number them. Keep the client's own numbers when they have them.
- Merge real duplicates. A requirement that hides two needs becomes two lines (3a, 3b).
- Version and hosting matter for what is a gap. Ask for the hosting once if it is missing; keep going with a stated assumption if the person wants an answer now.

## 2. Score each one, checked in the source
| Score | Means |
|---|---|
| **Standard** | Works as it is, at most by installing an app |
| **Configuration** | Standard Odoo with settings, access rights, automation rules, or a changed view or report without code |
| **Development** | Needs a custom module |
| **Unclear** | The requirement can be read in two ways: write the question |

- Take the lowest score that really covers the need. When standard covers most of it, score what is left and say what is covered.
- "Standard" needs proof: name the app and the menu or setting.
- Needs Enterprise? Say so on the line.

## 3. Present it
1. One sentence: how many of each, and the biggest risk.
2. A table: number, requirement (short), score, how Odoo covers it.
3. The gaps, most important first: what is missing, the closest standard way, what you recommend.
4. Questions for the client, only those that change a score.

For more than about 30 requirements, give the summary and the gaps first, then the full table.

## Effort
No effort column unless the person asks. When they do, give a rough range in hours or man-days for configuration and development lines only, with the assumptions, and follow the team's own estimation rules when a skill or the project's instructions hold them. Never prices.
