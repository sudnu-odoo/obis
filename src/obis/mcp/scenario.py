# ruff: noqa: E501
"""Scenarios: a screen of a storyboard shows a record in a given state (Ready, Done, with
its approval activities...). Before the screenshot, a copy of the demo record is made and
put in that state through Odoo's own methods; the original never changes, and the copy is
removed afterwards when Odoo allows it."""

import json
import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from .dress import CHOICE_HEIGHT, Dressing, arrange_script, dress_script, dropdown_length
from .errors import ToolError
from .page_scripts import CLEAN_HTML_JS, RPC_JS
from .proto import is_field_name
from .schema import I64, ToolModel
from .shots import ShotScenario

if TYPE_CHECKING:
    from .plan.schema import Screen


class Call(BaseModel):
    """Call one of the record's buttons, e.g. "action_confirm", "action_assign",
    "button_validate", "action_cancel"."""

    model_config = ConfigDict(extra="ignore")
    do: Literal["call"]
    method: str


class Write(BaseModel):
    """Set field values, e.g. {"scheduled_date": "2026-12-01 10:00:00"}."""

    model_config = ConfigDict(extra="ignore")
    do: Literal["write"]
    values: dict[str, Any]


class Activity(BaseModel):
    """Schedule a to-do activity on the record, for these users (their names; none =
    the logged-in user), due in `days` days."""

    model_config = ConfigDict(extra="ignore")
    do: Literal["activity"]
    summary: str
    users: list[str] = Field(default_factory=list)
    days: I64 | None = None


class ActivitiesDone(BaseModel):
    """Mark the record's activities as done (shown in the chatter)."""

    model_config = ConfigDict(extra="ignore")
    do: Literal["activities_done"]


class Message(BaseModel):
    """A message logged in the record's chatter, e.g. what was sent to another system and
    what it answered. Line breaks are kept."""

    model_config = ConfigDict(extra="ignore")
    do: Literal["message"]
    body: str


class Step(
    RootModel[
        Annotated[Call | Write | Activity | ActivitiesDone | Message, Field(discriminator="do")]
    ]
):
    pass


class Popup(ToolModel):
    title: str = Field(description='e.g. "Validation Error".')
    message: str = Field(
        description='The exact message, e.g. "You cannot confirm this bill: it bills more than '
        'received". For more than words (a list to choose\nfrom, a table, a field or a PIN pad): its '
        'content as simple HTML with Bootstrap classes, e.g.\n<ul class="list-group"><li '
        'class="list-group-item">Anna</li></ul>.'
    )
    buttons: list[str] = Field(
        default_factory=list,
        description='Button labels, the main one first, e.g. ["Confirm", "Cancel"]; none = "Ok".',
    )


class Scenario(Dressing):
    steps: list[Step] = Field(default_factory=list, description="Steps on the copy, in order.")
    click: str | list[str] | None = Field(
        default=None,
        description="Once the page is open, click what shows this text, really, as a person: a "
        "button, tab,\nmenu, choice, card, or a field or list cell by its technical name. Several, "
        'in order, to get\nsomewhere: ["product_id", "Search more..."] opens the search of a line\'s '
        "product.",
    )
    popup: Popup | None = Field(
        default=None,
        description="A message the change will show (a warning, a blocking error, a question),"
        "\nopened as Odoo's own pop-up over the page before the screenshot.",
    )
    open_form: str | None = Field(
        default=None,
        description="A wizard: this (new) model's form opened as a pop-up over the page, as Odoo"
        '\nopens wizards, e.g. "x_overbill_reason".',
    )

    @property
    def clicks(self) -> tuple[str, ...]:
        if self.click is None:
            return ()
        return (self.click,) if isinstance(self.click, str) else tuple(self.click)


def popup_script(p: Popup) -> str:
    """Script opening Odoo's own pop-up with this text over the open page. Answers "ok", or
    why it could not."""
    return _fill(
        _POPUP_JS,
        CLEAN=CLEAN_HTML_JS,
        BUTTONS=_js(p.buttons),
        TITLE=_js(p.title),
        MESSAGE=_js(p.message),
    )


def for_screen(
    screen: "Screen", values: Mapping[str, str], kept: Mapping[str, str] | None = None
) -> ShotScenario | None:
    """What the browser does around a screen's screenshot: make the record copy, click,
    open a pop-up, show the example `values` of its new fields and those `kept` from an
    earlier picture of the record. `None` when nothing."""
    sc = screen.scenario or Scenario()
    if screen.scenario is None and not values and not kept:
        return None
    model = screen.model or ""
    if sc.open_form is not None:
        popup: str | None = open_form_script(sc.open_form)
    else:
        popup = popup_script(sc.popup) if sc.popup is not None else None
    return ShotScenario(
        model=model,
        setup=script(model, sc) if sc.steps else None,
        arrange=arrange_script(sc),
        clicks=sc.clicks,
        popup=popup,
        dress=dress_script(sc, values, kept or {}),
        room=60 + CHOICE_HEIGHT * dropdown_length(sc),
    )


def record_id(page: str) -> int | None:
    """The record id at the end of a page like "/odoo/action-stock.action_picking_tree_all/7"."""
    found = re.search(r"(?:^|[/=])([0-9]+)$", page.rstrip("/"))
    return int(found.group(1)) if found else None


def validate(model: str | None, page: str, s: Scenario) -> None:
    if not s.steps:
        return
    if not model:
        raise ToolError("A screen with scenario steps needs its `model`.")
    if record_id(page) is None:
        raise ToolError(
            "A screen with scenario steps needs a page ending with a record id, e.g. "
            f"/odoo/inventory/receipts/7 (not {page})."
        )
    for step in s.steps:
        match step.root:
            case Call(method=method) if not is_field_name(method) or method.startswith("_"):
                raise ToolError(f'"{method}" is not a button\'s method name.')


def script(model: str, s: Scenario) -> str:
    """Script for the logged-in page, once `on_page` tells it the record: copies the
    record, runs the steps on the copy and answers a JSON string {"page": the copy's page,
    "copy": id} or {"error": "..."}."""
    steps = [_step_json(step.root) for step in s.steps]
    return _fill(
        _SCRIPT_JS,
        RPC=RPC_JS,
        MODEL=_js(model),
        STEPS=_js(steps),
    )


def on_page(setup: str, page: str) -> str:
    """The script of `script` for the record shown by the real `page`."""
    return _fill(setup, ID=str(record_id(page) or 0), PAGE=_js(page))


def _step_json(step: Call | Write | Activity | ActivitiesDone | Message) -> dict[str, Any]:
    match step:
        case Call(method=method):
            return {"do": "call", "method": method}
        case Write(values=values):
            return {"do": "write", "values": values}
        case Activity(summary=summary, users=users, days=days):
            return {"days": days or 0, "do": "activity", "summary": summary, "users": users}
        case ActivitiesDone():
            return {"do": "done"}
        case Message(body=body):
            return {"body": body, "do": "message"}


def open_form_script(model: str) -> str:
    """Script opening `model`'s form as a pop-up over the open page. Answers "ok" or why it
    could not."""
    return _fill(_OPEN_FORM_JS, RPC=RPC_JS, MODEL=_js(model))


def leftover(answer: str, model: str) -> str | None:
    """What the undo script's answer says was left in the database, if anything."""
    try:
        kept = json.loads(answer)
    except ValueError:
        kept = None
    if not (isinstance(kept, list) and all(isinstance(k, str) for k in kept)):
        return f"a copy of {model} made for the screen may still be on the local demo database"
    return "; ".join(kept) if kept else None


def undo_script(model: str, answer: str) -> str:
    """Script removing the copy a scenario made (cancelling it first when needed). Answers
    "[]" when done, else what could not be removed."""
    try:
        parsed = json.loads(answer)
    except ValueError:
        parsed = None
    copy = parsed.get("copy") if isinstance(parsed, dict) else None
    if not (isinstance(copy, int) and not isinstance(copy, bool) and copy >= 0):
        return "'[]'"
    return _fill(_UNDO_JS, RPC=RPC_JS, MODEL=_js(model), COPY=str(copy))


def _fill(template: str, **values: str) -> str:
    return re.sub(r"__([A-Z]+)__", lambda m: values.get(m.group(1), m.group(0)), template)


def _js(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, sort_keys=True)


_POPUP_JS = r"""(async () => { try { __CLEAN__
  const env = odoo.__WOWL_DEBUG__.root.env;
  const m = odoo.loader.modules.get('@web/core/confirmation_dialog/confirmation_dialog');
  const b = __BUTTONS__;
  const message = __MESSAGE__, html = /<\/?[a-z][^>]*>/i.test(message);
  const props = { title: __TITLE__, body: html ? ' ' : message, confirm: () => {}, confirmLabel: b[0] || 'Ok' };
  if (b.length > 1) { props.cancel = () => {}; props.cancelLabel = b[1]; }
  env.services.dialog.add(b.length > 1 ? m.ConfirmationDialog : m.AlertDialog, props);
  const body = () => [...document.querySelectorAll('.modal .modal-body')].pop();
  for (let i = 0; html && i < 30 && !body(); i++) await new Promise((r) => setTimeout(r, 50));
  if (html && body()) body().innerHTML = cleanHtml(message);
  return 'ok';
} catch (e) { return String(e.message || e); } })()"""

_SCRIPT_JS = r"""(async () => { __RPC__
  const model = __MODEL__, id = __ID__, page = __PAGE__, steps = __STEPS__;
  // The line prices written last that the copy does not have at the end.
  const changedPrices = async (copy) => {
    const asked = {};
    for (const s of steps) if (s.do === 'write')
      for (const [name, value] of Object.entries(s.values))
        if (Array.isArray(value) && value.some((c) => c && c[2] && 'price_unit' in c[2]))
          asked[name] = value.filter((c) => c && c[2] && 'price_unit' in c[2]).map((c) => c[2].price_unit);
    const wrong = [];
    try {
      for (const [name, prices] of Object.entries(asked)) {
        const [{ [name]: ids }] = await rpc(model, 'read', [[copy], [name]]);
        const field = (await rpc(model, 'fields_get', [[name]], { attributes: ['relation'] }))[name];
        const left = (await rpc(field.relation, 'read', [ids, ['price_unit']])).map((l) => l.price_unit);
        for (const price of prices) {
          const at = left.findIndex((p) => Math.abs(p - price) < 0.005);
          if (at < 0) wrong.push(price); else left.splice(at, 1);
        }
      }
    } catch (e) { /* only a check: the screen is taken all the same */ }
    return wrong;
  };
  // A selection may be given by its label and a relation by its record's name.
  const stored = async (values, owner = model) => {
    const known = await rpc(owner, 'fields_get', [Object.keys(values)], { attributes: ['type', 'selection', 'relation'] });
    const out = {};
    for (const [name, value] of Object.entries(values)) {
      const f = known[name] || {};
      out[name] = value;
      if (f.type === 'selection') {
        const choice = f.selection.find(([key, label]) => key === value || label === value);
        if (choice) out[name] = choice[0];
      } else if (f.type === 'one2many' && Array.isArray(value) && value.some((line) => line && !Array.isArray(line) && typeof line === 'object')) {
        out[name] = await linesOf(f, name, value);
      } else if (f.type === 'many2one' && typeof value === 'string') {
        const [found] = await rpc(f.relation, 'name_search', [], { name: value, limit: 1 });
        if (!found) throw new Error('no ' + f.relation + ' is called "' + value + '"');
        out[name] = found[0];
      }
    }
    return out;
  };
  // Lines given as records: the ones the copy has under that name change, others are added.
  const linesOf = async (f, name, lines) => {
    const [{ [name]: ids }] = await rpc(model, 'read', [[copied], [name]]);
    const there = await rpc(f.relation, 'read', [ids, ['display_name']]);
    const out = [];
    for (const line of lines) {
      const called = line.x_name || line.name;
      const own = there.find((r) => called && r.display_name === called);
      const values = await stored(line, f.relation);
      out.push(own ? [1, own.id, values] : [0, 0, values]);
    }
    return out;
  };
  let copied = 0;
  // The picture shows the same record a step later: not one called "... (copy)".
  const keepNames = async (copy) => {
    const lines = Object.entries(await rpc(model, 'fields_get', [], { attributes: ['type', 'relation'] }))
      .filter(([, f]) => f.type === 'one2many' && f.relation.startsWith('x_'));
    const [doc] = await rpc(model, 'read', [[copy], ['x_name', ...lines.map(([name]) => name)]]);
    const named = [[model, [doc]]];
    for (const [name, f] of lines) named.push([f.relation, await rpc(f.relation, 'read', [doc[name], ['x_name']])]);
    for (const [owner, records] of named)
      for (const r of records)
        if (/ \(copy\)$/.test(r.x_name || ''))
          await rpc(owner, 'write', [[r.id], { x_name: r.x_name.replace(/ \(copy\)$/, '') }]);
  };
  // Two copies made together may not have one name (a transfer's reference): the same name
  // is then written with a mark nobody sees.
  const write = async (copy, values) => {
    // Written as an import does: Odoo then keeps a line's price instead of taking the
    // vendor's or the pricelist's when the document is confirmed.
    const context = { import_file: true };
    try { await rpc(model, 'write', [[copy], values], { context }); }
    catch (e) {
      if (typeof values.name !== 'string') throw e;
      const mark = copy.toString(2).replace(/0/g, '\u200b').replace(/1/g, '\u200c');
      await rpc(model, 'write', [[copy], { ...values, name: values.name + mark }], { context });
    }
  };
  // A button may ask something first (make a backorder?): the usual answer is yes.
  const asked = [];
  const press = async (copy, method) => {
    const next = await rpc(model, method, [[copy]]);
    if (!next || next.type !== 'ir.actions.act_window' || next.target !== 'new') return;
    try {
      const context = next.context || {};
      const made = next.res_id || (await rpc(next.res_model, 'create', [[{}]], { context }))[0];
      await rpc(next.res_model, 'process', [[made]], { context });
    } catch (e) { asked.push(method); }
  };
  const post = async (copy, text) => {
    const body = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/^ +/gm, (s) => '&nbsp;'.repeat(s.length)).replace(/\n/g, '<br>');
    const note = { body, message_type: 'comment', subtype_xmlid: 'mail.mt_note' };
    // From Odoo 17 on, a text is escaped unless told to be HTML; before, that is unknown.
    try { await rpc(model, 'message_post', [[copy]], { ...note, body_is_html: true }); }
    catch (e) { await rpc(model, 'message_post', [[copy]], note); }
  };
  try {
    let copy = await rpc(model, 'copy', [[id]]);
    copy = Array.isArray(copy) ? copy[0] : copy;
    copied = copy;
    if (model.startsWith('x_')) await keepNames(copy);
    for (const s of steps) {
      if (s.do === 'call') await press(copy, s.method);
      else if (s.do === 'write') await write(copy, await stored(s.values));
      else if (s.do === 'activity') {
        let users = [null];
        if (s.users.length) users = await rpc('res.users', 'search', [[['name', 'in', s.users]]]);
        const due = new Date(Date.now() + s.days * 86400000).toISOString().slice(0, 10);
        for (const user of users) {
          const kw = {act_type_xmlid: 'mail.mail_activity_data_todo', summary: s.summary, date_deadline: due};
          if (user) kw.user_id = user;
          await rpc(model, 'activity_schedule', [[copy]], kw);
        }
      } else if (s.do === 'message') await post(copy, s.body);
      else if (s.do === 'done') {
        const acts = await rpc('mail.activity', 'search', [[['res_model', '=', model], ['res_id', '=', copy]]]);
        if (acts.length) await rpc('mail.activity', 'action_feedback', [acts]);
      }
    }
    return JSON.stringify({page: page.replace(/\d+\/?$/, String(copy)), copy, asked, changed: await changedPrices(copy)});
  } catch (e) { return JSON.stringify({error: String(e.message || e)}); }
})()"""

_OPEN_FORM_JS = """(async () => { try {
  __RPC__
  const env = odoo.__WOWL_DEBUG__.root.env;
  const [named] = await rpc('ir.model', 'search_read', [[['model', '=', __MODEL__]]], { fields: ['name'] });
  // A new wizard's first example record is what it shows.
  const [example] = __MODEL__.startsWith('x_') ? await rpc(__MODEL__, 'search', [[]], { order: 'id', limit: 1 }) : [];
  env.services.action.doAction({ type: 'ir.actions.act_window', name: named && named.name, res_model: __MODEL__,
    views: [[false, 'form']], target: 'new', ...(example ? { res_id: example } : {}) });
  // A new model's form can take a while the first time.
  for (let i = 0; i < 80 && !document.querySelector('.modal .o_form_view'); i++)
    await new Promise((r) => setTimeout(r, 100));
  await new Promise((r) => setTimeout(r, 400));
  return document.querySelector('.modal .o_form_view') ? 'ok' : 'no pop-up';
} catch (e) { return String(e.message || e); } })()"""

_UNDO_JS = """(async () => { __RPC__
  const model = __MODEL__, copy = __COPY__;
  const removed = () => rpc(model, 'unlink', [[copy]]).then(() => true, () => false);
  if (await removed()) return '[]';
  // Orders call these button_..., other documents action_...; one it lacks changes nothing.
  for (const step of ['unlock', 'cancel', 'draft'])
    for (const kind of ['button_', 'action_'])
      try { await rpc(model, kind + step, [[copy]]); if (await removed()) return '[]'; } catch (e) {}
  { return JSON.stringify(['kept a copy of ' + model + ' ' + copy + ' on the local demo database']); }
})()"""
