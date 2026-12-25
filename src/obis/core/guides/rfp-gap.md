# RFP & GAP sheet

The team's spreadsheet for one client: the RFP (what the client asks, with a first estimate) and, later, the GAP analysis (how each need will work, with a detailed estimate). Only `rfp_gap_write` and `rfp_gap_read` touch it. The person sees it in the side panel, can type in it, and copies or downloads it from there.

## Which part
- **RFP**: the usual start. From the client's text, notes or documents.
- **GAP**: detail of the RFP items, normally once the deal is won. Do it only when the person asks for it.
- When the session already has a sheet, read it first with `rfp_gap_read`: the person may have typed in it. Change only what was asked.

## 1. Read the request
- Take only what the client said. What is not said stays empty: company size, dates, volumes, number of users.
- One need per line. Two needs in one sentence become two lines; real duplicates become one.
- Include what the client takes for granted but someone must do, only when the request gives reason for it: data to migrate, a connection with a system that stays, a printed document. Say in the solution that it follows from the request.
- Ask before starting only when the version or hosting is missing and changes many lines. Else state the assumption and go on.

## 2. Check Odoo, then classify
Look in the Odoo source of the version for each need that is not plainly standard. Look up several needs in one go.

| Type | When |
|---|---|
| Standard | Works with settings, rights or reports Odoo has |
| Studio | A field, a view, a simple automation, a printed document changed without code |
| Custom | Needs a custom module |
| Integration | Exchanges data with another system |
| Data Migration | Bringing over existing data |
| To Validate | Odoo probably covers it, the client must confirm how |
| Need More Info | Cannot be judged yet: write the question in the solution |
| Not Possible | Cannot be done, with the reason and the nearest way |

On Odoo Online a custom module is not possible: use Studio, an automation, or Not Possible.

## 3. Write each line
- **Group**, exactly one of: General & Access Rights, CRM, Sales, Purchase, Inventory & Warehouse, Manufacturing, Accounting & Finance, Tax & Localization, Project & Billing, Approvals & Documents, Maintenance, Fleet, Rental, HR, Payroll, Helpdesk & Field Service, Website & eCommerce, Point of Sale, Quality, Reporting & Dashboards, Data Migration, Integration, Other.
- **Title**: 3 to 7 words, the need, not the solution.
- **Need**: "As a <role>, I want <what>, so that <why>." With the client's own rules and numbers.
- **Acceptance**: what the client can see or test, one to three short points.
- **Solution**: how Odoo covers it, in words the client understands: app, menu, setting. For Custom: what is built, and what standard Odoo already does. No technical names here.
- **Priority**: Must when the client cannot start without it, Should when important, Nice when wished for, Future for a later phase. Not said: Should.
- Roles and departments, never people's names. Simple English, unless the person asks for another language.

## 4. Estimate in days
Ranges for one RFP item, with configuration, test and explanation included:

| Type | Usual range |
|---|---|
| Standard | 0.5 to 5 |
| Studio | 1 to 2 |
| Custom | 1 to 6 |
| Integration | 5 to 15 |
| Data Migration | 2 to 4 |
| To Validate | 1 to 3 |

- Stay in the range; go outside only with the reason in the solution. Not Possible and Need More Info get no days.
- A narrow range says you are sure. When the need is vague, the range is wide.
- The sheet adds project management, contingency and the team's rates by itself. Do not add them to the days.
- Risk: Low when most is standard, High when integrations or unclear needs weigh most, else Medium.
- Licenses: the template starts at 10 full users. Always set full and light users to what the client said; when they said nothing, ask for it in the chat.
- Write in the assumptions what the estimate rests on: version, hosting, what the client delivers, what is left out.

## 5. The GAP lines
- One line per piece of work, linked to its RFP item; an item can have several. Work that was not in the RFP uses NEW.
- **Need** is how the client works today. **Solution** is how it will work in Odoo, precise enough to agree on. **Technical notes** may use technical names: what to build and where.
- DEV days are building only. BA days are analysis, configuration, tests and explanation: about 0.4 to 0.8 day for each DEV day, and at least 0.25 on a line.
- Lines of code only for Custom and Integration.
- Validated stays TBD until the person says the client agreed.
- The total of the item's lines should fit the RFP range. When it does not, say which item and why.

## 6. What stays with the team
Never fill in or advise on day rates, license prices, discounts, amounts, or the status of the deal. A need the client gives up is set to Drop, so that it stays on record.

## 7. Answer in the chat
Short, the sheet holds the detail:
1. What was filled in: number of items per type and the days from the tool's answer.
2. The two or three items that weigh most or are least sure.
3. Questions for the client that would change a type or an estimate.
4. The checks that are still open, only those the person can solve now.
Say that the days are a first estimate for the team to confirm.
