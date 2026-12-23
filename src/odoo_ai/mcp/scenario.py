# ruff: noqa: E501
"""Scenarios: a screen of a storyboard shows a record in a given state (Ready, Done, with
its approval activities...). Before the screenshot, a copy of the demo record is made and
put in that state through Odoo's own methods; the original never changes, and the copy is
removed afterwards when Odoo allows it."""

import json
import re
from typing import TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from .errors import ToolError
from .page_scripts import RPC_JS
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


class Step(
    RootModel[Annotated[Call | Write | Activity | ActivitiesDone, Field(discriminator="do")]]
):
    pass


class Popup(ToolModel):
    title: str = Field(description='e.g. "Validation Error".')
    message: str = Field(
        description='The exact message, e.g. "You cannot confirm this bill: it bills more than '
        'received".'
    )
    buttons: list[str] = Field(
        default_factory=list,
        description='Button labels, the main one first, e.g. ["Confirm", "Cancel"]; none = "Ok".',
    )


class Scenario(ToolModel):
    steps: list[Step] = Field(default_factory=list, description="Steps on the copy, in order.")
    click: str | None = Field(
        default=None,
        description="Once the page is open, click the button with this text, e.g. to show a "
        'pop-up\n("Mark as Todo" opening "Schedule Activity").',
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


def popup_script(p: Popup) -> str:
    """Script opening Odoo's own pop-up with this text over the open page. Answers "ok", or
    why it could not."""
    return _fill(_POPUP_JS, BUTTONS=_js(p.buttons), TITLE=_js(p.title), MESSAGE=_js(p.message))


def for_screen(screen: "Screen") -> ShotScenario | None:
    """What the browser does around a screen's screenshot: make the record copy, click,
    open a pop-up. `None` for a screen without a scenario."""
    sc = screen.scenario
    if sc is None:
        return None
    model = screen.model or ""
    if sc.open_form is not None:
        popup: str | None = open_form_script(sc.open_form)
    else:
        popup = popup_script(sc.popup) if sc.popup is not None else None
    return ShotScenario(
        model=model,
        setup=script(model, screen.page, sc) if sc.steps else None,
        click=sc.click,
        popup=popup,
    )


def record_id(page: str) -> int | None:
    """The record id at the end of a page like "/odoo/action-stock.action_picking_tree_all/7"."""
    found = re.search(r"([0-9]+)$", page.rstrip("/"))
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


def script(model: str, page: str, s: Scenario) -> str:
    """Script for the logged-in page: copies the record, runs the steps on the copy and
    answers a JSON string {"page": the copy's page, "copy": id} or {"error": "..."}."""
    steps = [_step_json(step.root) for step in s.steps]
    return _fill(
        _SCRIPT_JS,
        RPC=RPC_JS,
        MODEL=_js(model),
        ID=str(record_id(page) or 0),
        PAGE=_js(page),
        STEPS=_js(steps),
    )


def _step_json(step: Call | Write | Activity | ActivitiesDone) -> dict[str, Any]:
    match step:
        case Call(method=method):
            return {"do": "call", "method": method}
        case Write(values=values):
            return {"do": "write", "values": values}
        case Activity(summary=summary, users=users, days=days):
            return {"days": days or 0, "do": "activity", "summary": summary, "users": users}
        case ActivitiesDone():
            return {"do": "done"}


def open_form_script(model: str) -> str:
    """Script opening `model`'s form as a pop-up over the open page. Answers "ok" or why it
    could not."""
    return _fill(_OPEN_FORM_JS, MODEL=_js(model))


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


def click_script(text: str) -> str:
    """Script clicking the button (or link) whose text is `text`. Answers "ok" or
    "missing"."""
    return _fill(_CLICK_JS, TEXT=_js(text))


def _fill(template: str, **values: str) -> str:
    return re.sub(r"__([A-Z]+)__", lambda m: values.get(m.group(1), m.group(0)), template)


def _js(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, sort_keys=True)


_POPUP_JS = """(() => { try {
  const env = odoo.__WOWL_DEBUG__.root.env;
  const m = odoo.loader.modules.get('@web/core/confirmation_dialog/confirmation_dialog');
  const b = __BUTTONS__;
  const props = { title: __TITLE__, body: __MESSAGE__, confirm: () => {}, confirmLabel: b[0] || 'Ok' };
  if (b.length > 1) { props.cancel = () => {}; props.cancelLabel = b[1]; }
  env.services.dialog.add(b.length > 1 ? m.ConfirmationDialog : m.AlertDialog, props);
  return 'ok';
} catch (e) { return String(e.message || e); } })()"""

_SCRIPT_JS = r"""(async () => { __RPC__
  const model = __MODEL__, id = __ID__, page = __PAGE__, steps = __STEPS__;
  try {
    let copy = await rpc(model, 'copy', [[id]]);
    copy = Array.isArray(copy) ? copy[0] : copy;
    for (const s of steps) {
      if (s.do === 'call') await rpc(model, s.method, [[copy]]);
      else if (s.do === 'write') await rpc(model, 'write', [[copy], s.values]);
      else if (s.do === 'activity') {
        let users = [null];
        if (s.users.length) users = await rpc('res.users', 'search', [[['name', 'in', s.users]]]);
        const due = new Date(Date.now() + s.days * 86400000).toISOString().slice(0, 10);
        for (const user of users) {
          const kw = {act_type_xmlid: 'mail.mail_activity_data_todo', summary: s.summary, date_deadline: due};
          if (user) kw.user_id = user;
          await rpc(model, 'activity_schedule', [[copy]], kw);
        }
      } else if (s.do === 'done') {
        const acts = await rpc('mail.activity', 'search', [[['res_model', '=', model], ['res_id', '=', copy]]]);
        if (acts.length) await rpc('mail.activity', 'action_feedback', [acts]);
      }
    }
    return JSON.stringify({page: page.replace(/\d+\/?$/, String(copy)), copy});
  } catch (e) { return JSON.stringify({error: String(e.message || e)}); }
})()"""

_OPEN_FORM_JS = """(async () => { try {
  const env = odoo.__WOWL_DEBUG__.root.env;
  env.services.action.doAction({ type: 'ir.actions.act_window', res_model: __MODEL__,
    views: [[false, 'form']], target: 'new' });
  await new Promise((r) => setTimeout(r, 800));
  return document.querySelector('.modal .o_form_view') ? 'ok' : 'no pop-up';
} catch (e) { return String(e.message || e); } })()"""

_UNDO_JS = """(async () => { __RPC__
  const model = __MODEL__, copy = __COPY__;
  try { await rpc(model, 'unlink', [[copy]]); return '[]'; } catch (e) {}
  try { await rpc(model, 'action_cancel', [[copy]]); await rpc(model, 'unlink', [[copy]]); return '[]'; }
  catch (e) { return JSON.stringify(['kept a copy of ' + model + ' ' + copy + ' on the local demo database']); }
})()"""

_CLICK_JS = """(() => { const want = __TEXT__.trim().toLowerCase();
  const all = [...document.querySelectorAll('button, a.btn, .o_statusbar_buttons button')];
  const b = all.find(e => e.offsetParent && e.innerText.trim().toLowerCase() === want);
  if (!b) return 'missing'; b.click(); return 'ok'; })()"""
