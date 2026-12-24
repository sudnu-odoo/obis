# Drawing a process or a solution

For a business process, a flow between teams or apps, or an overview of a solution, on the whiteboard. It is for the client and the business team. A spec for developers with real screens is another job: `dev-spec.md`.

## 1. Agree on what it shows
- One drawing, one question: "how does an order become an invoice?". A second question is a second drawing.
- Name the start, the end and who takes part. If one of these is missing and you cannot infer it, ask.
- Check in the source that Odoo really goes through these steps.

## 2. Lay it out
- Left to right, one row for each role or app, with its name at the left. Between 5 and 12 steps: more than that, group some.
- A step is a verb and a document: "Confirm quotation", "Validate delivery". At most five words.
- A decision is a box with a question; its arrows say the answer ("Yes", "Above 5,000").
- The same distance between boxes, at least 80 between columns and 60 between rows. Boxes of the same kind have the same size and colour. Colours mean something: one for manual steps, one for what Odoo does by itself, one for what is new. Add a small key.
- The frame's name is the title: it is written just above the frame, so put nothing there. No technical names.

## 3. Draw and check
- Look at what is on the whiteboard first (`diagram_summary`) and never remove what the person drew. Put a new drawing next to it, in its own frame.
- Use `diagram_add_frame`, `diagram_add_box`, `diagram_add_arrow` and `diagram_add_text`. Do not use `spec_build` here.
- Read `diagram_summary` once more at the end: nothing overlaps, every arrow has both ends, every branch ends somewhere.

In the chat: one or two sentences on what the drawing shows, and what the person should confirm. Do not describe it box by box.
