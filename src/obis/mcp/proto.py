# ruff: noqa: E501
"""Prototyping: the new fields and models of a spec are really created on the local
database (like Studio would, as `x_` data records) just for the screenshots, then removed.
So "to be" screens show the new field in its real place."""

import json
from typing import Any

from pydantic import Field, PrivateAttr

from .errors import ToolError
from .page_scripts import RPC_JS
from .proto_views import button_name, form_field, model_views, tab_content
from .schema import ToolModel, optional

# Field types that can be created as data (what Studio offers).
TYPES = (
    "char",
    "text",
    "html",
    "integer",
    "float",
    "monetary",
    "boolean",
    "date",
    "datetime",
    "selection",
    "many2one",
    "many2many",
    "one2many",
    "signature",
)
RELATIONS = ("many2one", "many2many", "one2many")


class ProtoModel(ToolModel):
    model: str = Field(
        description='Technical name starting with x_, e.g. "x_approval_matrix". A screen shows its\n'
        'list with page "model:x_approval_matrix", a new record with "model:x_approval_matrix/new".'
    )
    label: str = Field(description='Name the user sees, e.g. "Approval Matrix".')
    technical: str | None = Field(
        default=None,
        description='Its real name in the module, written in the spec: e.g. "material.request" on\n'
        "Odoo.sh. None = the `x_` name above (Odoo Online).",
    )
    menu: str | None = optional(
        'Where people open it, from the app down, e.g. "Equipment > Configuration >\n'
        "Equipment Categories\": made for real, so its screens show the new app's menu bar. Leave\n"
        "it out for lines, seen only inside their document."
    )
    name_label: str | None = optional('Label of its `x_name`, e.g. "Loan Number".')
    name_rules: list[str] = Field(
        default_factory=list,
        description='The rules of that name, e.g. ["Read only", "Sequence: LOAN/YYYY/0001"].',
    )
    samples: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Example records, so its list and form are not empty: values by field name, e.g.\n"
        '{"x_name": "MR/0001", "x_state": "Submitted", "x_project_id": "Office Design"}.\n'
        "A selection takes its choice's label, a many2one the related record's name, a\n"
        "many2many a list of names, a one2many its lines as records:\n"
        '{"x_line_ids": [{"x_name": "Drill", "x_days": 3}]}. Shown with page\n'
        '"model:x_name/1" (the first one). A signature takes the name of who signs.',
    )
    chatter: bool = Field(
        default=False,
        description="Its form has a chatter (messages, activities): set by itself when a "
        "screen's scenario\nposts one.",
    )
    _untitled: bool = PrivateAttr(default=False)

    @property
    def untitled(self) -> bool:
        """A pop-up whose plan gives its record no name: the form does not show the one
        every record has on the database."""
        return self._untitled

    def leave_untitled(self) -> None:
        self._untitled = True


class ProtoField(ToolModel):
    model: str = Field(description='Model it goes on, e.g. "sale.order" or a new "x_..." model.')
    name: str = Field(description='Technical name starting with x_, e.g. "x_delivery_deadline".')
    label: str = Field(description='Label the user sees, e.g. "Delivery Deadline".')
    field_type: str = Field(
        alias="type",
        description="char, text, html, integer, float, monetary, boolean, date, datetime, "
        "selection,\nmany2one, many2many (tags), one2many (lines, shown as a table) or signature.",
    )
    relation: str | None = optional(
        'For many2one / many2many / one2many: the model it points to, e.g. "res.partner"; for a\n'
        'one2many a new model, e.g. "x_loan_line".'
    )
    inverse: str | None = optional(
        "For one2many: the many2one of the lines that points back. Found, or made, for you."
    )
    selection: list[str] = Field(
        default_factory=list, description='For selection: the choices, e.g. ["Draft", "Approved"].'
    )
    after: str | None = optional(
        'On an existing model: the field it is shown after on the form, e.g. "validity_date".'
    )
    rules: list[str] = Field(
        default_factory=list,
        description="On a new model: its rules, at most 2 lines of 8 words; the tool writes the note, "
        'with the\ntype, beside the field. E.g. ["Required", "Read only once approved", '
        '"Only confirmed POs",\n"Auto fill from [Purchase Order].[Vendor]", "Compute => Total - '
        'Cost"]. None when the type\nsays it all.',
    )
    list_after: str | None = optional(
        'Also show it as a list column, after this column, e.g. "date_order".'
    )
    tab: str | None = Field(
        default=None,
        description='Or in a new tab of the form, by its label, e.g. "Approval": fields with the\n'
        "same tab go together in it, after the form's last tab (as Studio does). On a new\n"
        "model too: its form gets these tabs, in this order.",
    )


class ProtoButton(ToolModel):
    model: str = Field(description='Model of the form, e.g. "sale.order".')
    label: str = Field(
        description='Text on the button, e.g. "Revise Quotation" or, for a smart button, "Revisions".'
    )
    after: str | None = optional(
        'Header button: the existing button it comes after, e.g. "action_confirm".'
    )
    smart: bool = Field(
        default=False,
        description="A smart button (top right of the form) instead of a header button.",
    )
    bulk: bool = Field(
        default=False, description="A button over the list, seen once rows are ticked."
    )
    value: str | None = optional('Smart button: the example count shown, e.g. "2".')
    states: list[str] = Field(
        default_factory=list,
        description='On a new model: the statuses it is seen in, e.g. ["Draft"]; empty = all.',
    )


class ProtoMove(ToolModel):
    model: str = Field(description='Model of the form, e.g. "sale.order".')
    field: str = Field(description='The existing field that moves, e.g. "client_order_ref".')
    after: str = Field(description='The form field it now comes after, e.g. "payment_term_id".')


class ProtoShow(ToolModel):
    model: str = Field(
        description='Model of the form or list that holds the column, e.g. "sale.order".'
    )
    field: str = Field(description='The column, e.g. "discount".')


class Prototype(ToolModel):
    models: list[ProtoModel] = Field(
        default_factory=list,
        description='New models, e.g. {"model": "x_approval_matrix", "label": "Approval Matrix"}.',
    )
    fields: list[ProtoField] = Field(
        default_factory=list, description="New fields, on existing models or on the new ones."
    )
    buttons: list[ProtoButton] = Field(
        default_factory=list,
        description="New buttons on an existing form: in the header, or a smart button.",
    )
    moves: list[ProtoMove] = Field(
        default_factory=list, description="Existing fields moved to another place on the form."
    )
    shows: list[ProtoShow] = Field(
        default_factory=list,
        description="Existing columns hidden by default (optional), shown for the screenshot, e.g.\n"
        '{"model": "sale.order", "field": "discount"} for the order lines\' Disc.%.',
    )

    def is_empty(self) -> bool:
        return not (self.models or self.fields or self.buttons or self.moves or self.shows)


def can_make(kind: str) -> bool:
    """A field type that can be made as data."""
    return kind in TYPES


def validate(p: Prototype) -> None:
    new_models = [m.model for m in p.models]
    for m in p.models:
        if not _is_x_name(m.model):
            raise ToolError(
                "A new model's name starts with x_ and has only lowercase letters, digits, _ "
                f'and . (not "{m.model}").'
            )
    for f in p.fields:
        _validate_field(f, f.model in new_models)
        if f.field_type == "one2many" and f.relation not in new_models:
            raise ToolError(
                f"Field {f.name} shows lines: its `relation` must be a new model of the "
                f"prototype (not {f.relation})."
            )
    for b in p.buttons:
        _ensure_technical(b.model, b.after)
    for s in p.shows:
        _ensure_technical(s.model, s.field)
    for m in p.moves:
        _ensure_technical(m.model, m.field, m.after)


def _validate_field(f: ProtoField, on_new_model: bool) -> None:
    if not (_is_x_name(f.name) and "." not in f.name):
        raise ToolError(
            "A new field's name starts with x_ and has only lowercase letters, digits and _ "
            f'(not "{f.name}").'
        )
    if f.field_type not in TYPES:
        raise ToolError(
            f'Field {f.name} has type "{f.field_type}"; use one of: {", ".join(TYPES)}.'
        )
    if f.field_type in RELATIONS and f.relation is None:
        raise ToolError(f"Field {f.name} needs `relation`.")
    if f.field_type == "selection" and not f.selection:
        raise ToolError(f"Field {f.name} needs `selection`.")
    if not (on_new_model or f.after is not None or f.list_after is not None or f.tab is not None):
        raise ToolError(
            f"Field {f.name} is on an existing model: give `after` (the form field it is shown "
            "after), `tab` (a new tab) or `list_after`."
        )
    _ensure_technical(f.model, f.relation, f.after, f.list_after)


def is_technical(name: str) -> bool:
    """A model or field name as Odoo writes it: lowercase ASCII letters, digits, `_` and,
    in a model name, `.`. Every name a plan puts into a page script or an XPath passes
    this check, so a plan cannot inject code."""
    return bool(name) and all(c in _TECHNICAL for c in name)


def is_field_name(name: str) -> bool:
    """A field or method name: technical, without the `.` of a model name."""
    return is_technical(name) and "." not in name


_TECHNICAL = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_.")


def _ensure_technical(*names: str | None) -> None:
    for name in names:
        if name is not None and not is_technical(name):
            raise ToolError(f'"{name}" is not a technical name.')


def _is_x_name(name: str) -> bool:
    return len(name) > 2 and name.startswith("x_") and is_technical(name)


def setup_js(p: Prototype) -> str:
    """Script run in the logged-in Odoo page: creates everything and answers a JSON string
    {"pages": {"model:x_..": "/web#..."}, "undo": {...}, "error"?: "..."}."""
    args = p.model_dump(by_alias=True)
    for f, field in zip(args["fields"], p.fields, strict=True):
        f["form"] = form_field(p, field)
    for m, model in zip(args["models"], p.models, strict=True):
        screens = model_views(p, model)
        m["form"], m["list"] = screens.form, screens.list
    new = {m.model for m in p.models}
    args["tabs"] = _new_tabs(p, new)
    args["buttonNames"] = [button_name(i) for i in range(len(p.buttons))]
    return SETUP_JS.replace("__RPC__", RPC_JS).replace(
        "__ARGS__", json.dumps(args, ensure_ascii=False)
    )


def _new_tabs(p: Prototype, new_models: set[str]) -> list[dict[str, str]]:
    """The tabs added to existing forms, with their fields."""
    tabs: dict[tuple[str, str], list[ProtoField]] = {}
    for f in p.fields:
        if f.model not in new_models and f.tab and not f.after:
            tabs.setdefault((f.model, f.tab), []).append(f)
    return [
        {"model": model, "tab": tab, "content": tab_content(p, fields)}
        for (model, tab), fields in tabs.items()
    ]


def undo_js(answer: str) -> str:
    """Script removing what `setup_js` created, given its answer."""
    try:
        parsed = json.loads(answer)
    except ValueError:
        parsed = None
    undo = parsed.get("undo") if isinstance(parsed, dict) else None
    plain = json.dumps(undo, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
    return UNDO_JS.replace("__RPC__", RPC_JS).replace("__UNDO__", plain)


SETUP_JS = r"""(async () => {
  const P = __ARGS__;
  __RPC__
  const undo = { menus: [], actions: [], views: [], server: [], access: [], lines: [], fields: [], models: [], records: [] };
  const esc = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const pages = {};
  const session = (await (await fetch('/web/session/get_session_info', { method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: {} }) })).json()).result || {};
  const major = parseInt(String((session.server_version_info || [])[0] || '').replace(/\D+/g, '')) || 99;
  // The screens are written for today's Odoo: lists were called "tree" up to 17, and up
  // to 16 a condition was a domain in "attrs".
  const dated = (arch) => {
    if (major < 18) arch = arch.replace(/<(\/?)list\b/g, '<$1tree').replace('<chatter/>',
      '<div class="oe_chatter"><field name="message_follower_ids"/><field name="activity_ids"/><field name="message_ids"/></div>');
    if (major < 17) arch = arch.replace(/column_invisible=/g, 'invisible=')
      .replace(/invisible="(\w+) not in \((.*?),\)"/g, "attrs=\"{'invisible': [('$1', 'not in', [$2])]}\"");
    return arch;
  };
  const view = (vals) => rpc('ir.ui.view', 'create', [{ ...vals, arch: dated(vals.arch),
    ...(vals.type === 'list' && major < 18 ? { type: 'tree' } : {}) }]);
  const problems = [];
  // Every mistake of the plan is told at once: finding them one by one costs a build each.
  const mistakes = [];
  const attempt = async (work) => { try { await work(); } catch (e) { mistakes.push(String((e && e.message) || e)); } };
  try {
    // Records of a kind are created together: Odoo reloads all its models after each call.
    const createAll = async (model, list) => list.length ? [].concat(await rpc(model, 'create', [list])) : [];
    undo.models = await createAll('ir.model',
      P.models.map((m) => ({ name: m.label, model: m.model, state: 'manual',
        ...(m.chatter ? { is_mail_thread: true, is_mail_activity: true } : {}) })));
    for (const [i, m] of P.models.entries()) {
      const id = undo.models[i];
      // Internal users may use it: "ir.model.access" until Odoo 19, "ir.access" after.
      const group = (await rpc('ir.model.data', 'search_read', [[['module', '=', 'base'],
        ['name', '=', 'group_user']]], { fields: ['res_id'] }))[0].res_id;
      try {
        undo.access.push(['ir.model.access', await rpc('ir.model.access', 'create', [{ name: 'prototype ' + m.model,
          model_id: id, group_id: group, perm_read: true, perm_write: true, perm_create: true, perm_unlink: true }])]);
      } catch (e) {
        undo.access.push(['ir.access', await rpc('ir.access', 'create', [{ name: 'prototype ' + m.model,
          model_id: id, group_id: group, operation: 'crud' }])]);
      }
    }
    // Lines last: they need the field that points back.
    const isLines = (f) => f.type === 'one2many';
    const modelIds = {};
    const modelId = async (model) => {
      if (!modelIds[model]) [modelIds[model]] = await rpc('ir.model', 'search', [[['model', '=', model]]]);
      if (!modelIds[model]) throw new Error('There is no model ' + model + ' on this database (is its module installed?).');
      return modelIds[model];
    };
    const fieldVals = async (f) => {
      const vals = { model_id: await modelId(f.model), name: f.name, field_description: f.label, ttype: f.type === 'signature' ? 'binary' : f.type, state: 'manual' };
      // The lines go along when a scenario copies their document.
      if (f.type === 'one2many') vals.copied = true;
      if (f.relation) vals.relation = f.relation;
      if (f.inverse) vals.relation_field = f.inverse;
      if (f.type === 'selection')
        vals.selection_ids = f.selection.map((s, i) => [0, 0, { value: s.toLowerCase().replace(/\W+/g, '_'), name: s, sequence: i }]);
      return vals;
    };
    for (const [kept, fields] of [['fields', P.fields.filter((f) => !isLines(f))], ['lines', P.fields.filter(isLines)]]) {
      const vals = [];
      for (const f of fields) vals.push(await fieldVals(f));
      undo[kept] = await createAll('ir.model.fields', vals);
    }
    const isNew = (model) => P.models.some((m) => m.model === model);
    const parentOf = async (model, type, what) => {
      let parents = [];
      for (const t of type === 'list' ? ['list', 'tree'] : [type]) {
        if (parents.length) break;
        try {
          parents = await rpc('ir.ui.view', 'search', [[['model', '=', model], ['type', '=', t],
            ['mode', '=', 'primary'], ['inherit_id', '=', false]]], { order: 'priority, id', limit: 1 });
        } catch (e) { /* "tree" is not a view type any more */ }
      }
      if (!parents.length) throw new Error('No ' + type + ' view of ' + model + ' to add ' + what + ' to.');
      return parents[0];
    };
    const hidden = '[not(self::page or self::notebook or self::sheet)]';
    // A field sharing its row with others (an address, a tax number and its button) sits in
    // boxes inside the group: the new one goes after the outer box, on a row of its own.
    const hiddenAfter = (after) => {
      const target = '(//field[@name=\'' + after + '\'][not(ancestor::field)])[1]';
      const shown = target + '[not(ancestor::*[@invisible]' + hidden + ')]';
      return target + '/ancestor::*[@invisible]' + hidden + '[last()] | ' +
        shown + '/parent::div/ancestor-or-self::div[parent::group][not(.//group)] | ' + shown;
    };
    // From Odoo 20 a column can wrap its field: the new one goes after the whole column.
    const columnNamed = (list, name) => list + '/column[@name=\'' + name + '\'] | ' +
      list + '/field[@name=\'' + name + '\'][not(parent::column)]';
    // Every view of the type, base ones first: a menu may open another than the main one.
    const viewsOf = async (model, wanted) => {
      let found = [];
      for (const type of wanted === 'list' ? ['list', 'tree'] : [wanted]) {
        if (found.length) break;
        try {
          found = await rpc('ir.ui.view', 'search_read', [[['model', '=', model], ['type', '=', type],
            ['mode', '=', 'primary']]], { fields: ['inherit_id'], order: 'priority, id' });
        } catch (e) { /* "tree" is not a view type any more */ }
      }
      return [...found.filter((v) => !v.inherit_id), ...found.filter((v) => v.inherit_id)].map((v) => v.id);
    };
    const archOf = async (model, id, type) => {
      const types = type === 'list' && major < 18 ? 'tree' : type;
      const { views } = await rpc(model, 'get_views', [[[id, types]]]);
      return views[types].arch;
    };
    // A field gets its label from the group it is in: elsewhere it is given one.
    const labelled = async (f, view, after, field) => {
      const xml = new DOMParser().parseFromString(await archOf(f.model, view, 'form'), 'text/xml');
      const at = xml.evaluate(hiddenAfter(after), xml, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
      const parent = at && at.parentElement ? at.parentElement.tagName : 'group';
      if (parent === 'group') return field;
      if (parent === 'block') return '<setting string="' + esc(f.label) + '">' + field + '</setting>';
      if (['form', 'sheet', 'page'].includes(parent)) return '<group><group>' + field + '</group></group>';
      return '<div class="mt-2"><label for="' + f.name + '" class="me-2"/>' + field + '</div>';
    };
    // The view with `field` after `after`, or at its end when that is not in it.
    const addColumn = async (f, view, field, after) => {
      const add = (expr, position) => rpc('ir.ui.view', 'create', [{ name: 'prototype ' + f.name, model: f.model,
        inherit_id: view, mode: 'extension', priority: 99,
        arch: '<xpath expr="' + expr + '" position="' + position + '">' + field + '</xpath>' }]);
      try { undo.views.push(await add(columnNamed('/', after), 'after')); }
      catch (e) { undo.views.push(await add('/*', 'inside')); }
    };
    const extend = async (f, type, after) => {
      const field = type === 'form' ? dated(f.form) : '<field name="' + f.name + '"' +
        (f.type === 'many2many' ? ' widget="many2many_tags"' : '') + ' optional="show"/>';
      // Lines (order lines, moves, invoice lines) are seen in the list inside their
      // document's form, as Studio adds a column there: one for each form holding them.
      let placed = 0, error = null;
      if (type === 'list') {
        const o2m = await rpc('ir.model.fields', 'search_read', [[['ttype', '=', 'one2many'], ['relation', '=', f.model]]],
          { fields: ['model', 'name'] });
        for (const o of o2m) {
          let parent;
          try { parent = await parentOf(o.model, 'form', f.name); } catch (e) { continue; }
          try {
            undo.views.push(await rpc('ir.ui.view', 'create', [{ name: 'prototype ' + f.name + ' in ' + o.model,
              model: o.model, inherit_id: parent, mode: 'extension', priority: 99,
              arch: '<xpath expr="' + columnNamed('//field[@name=\'' + o.name + '\']//*[self::list or self::tree]', after) +
                '" position="after">' + field + '</xpath>' }]));
            placed++;
          } catch (e) { /* that form does not show the lines with this column */ }
        }
        for (const id of await viewsOf(f.model, 'list')) {
          try {
            if ((await archOf(f.model, id, 'list')).includes('name="' + f.name + '"')) { placed++; continue; }
            await addColumn(f, id, field, after);
            placed++;
          } catch (e) { error = e; }
        }
        if (!placed) throw error || new Error('No list of ' + f.model + ' to add ' + f.name + ' to.');
        return;
      }
      const main = await parentOf(f.model, type, f.name);
      const forms = [main, ...(await viewsOf(f.model, 'form')).filter((id) => id !== main)];
      for (const [i, inherit_id] of forms.entries()) {
        try {
          if (i && (await archOf(f.model, inherit_id, 'form')).includes('name="' + f.name + '"')) continue;
          undo.views.push(await rpc('ir.ui.view', 'create', [{ name: 'prototype ' + f.name, model: f.model,
            inherit_id, mode: 'extension', priority: 99,
            // A field hidden with its whole block (a group or setting shown only when a
            // box is ticked): after that block, so the new field is seen.
            arch: '<xpath expr="' + hiddenAfter(after) + '" position="after">' +
              await labelled(f, inherit_id, after, field) + '</xpath>' }]));
          placed++;
        } catch (e) { error = error || e; }
      }
      if (!placed) {
        const xml = new DOMParser().parseFromString(await archOf(f.model, main, 'form'), 'text/xml');
        const there = [...xml.querySelectorAll('field[name]')].filter((n) => !n.parentElement.closest('field'))
          .map((n) => n.getAttribute('name'));
        if (there.includes(after)) throw error;
        throw new Error('New field ' + f.name + ': the form of ' + f.model + ' has no field ' + after +
          ' to put it near. It has: ' + [...new Set(there)].slice(0, 60).join(', ') + '.');
      }
    };
    // New tabs, as Studio makes them: after the form's last tab (a new notebook when
    // it has none).
    for (const { model, tab, content } of P.tabs) {
      const slug = tab.toLowerCase().replace(/[^a-z0-9]+/g, '_');
      const page = '<page string="' + esc(tab) + '" name="proto_tab_' + slug + '">' + dated(content) + '</page>';
      const parent = await parentOf(model, 'form', tab);
      try {
        undo.views.push(await rpc('ir.ui.view', 'create', [{ name: 'prototype tab ' + tab, model, inherit_id: parent,
          mode: 'extension', priority: 99,
          arch: '<xpath expr="(//notebook/page[not(ancestor::field)])[last()]" position="after">' + page + '</xpath>' }]));
      } catch (e) {
        undo.views.push(await rpc('ir.ui.view', 'create', [{ name: 'prototype tab ' + tab, model, inherit_id: parent,
          mode: 'extension', priority: 99,
          arch: '<xpath expr="//sheet" position="inside"><notebook>' + page + '</notebook></xpath>' }]));
      }
    }
    // Then fields placed after another (which may be in one of those new tabs).
    // Each goes right after its neighbour: of those with the same one, the last comes first,
    // so that they read in the plan's order.
    const inOrder = (key) => {
      const beside = new Map();
      for (const f of P.fields.filter((f) => !isNew(f.model) && f[key])) {
        const place = f.model + ' ' + f[key];
        beside.set(place, [f, ...(beside.get(place) || [])]);
      }
      return [...beside.values()].flat();
    };
    for (const f of inOrder('after')) await attempt(() => extend(f, 'form', f.after));
    for (const f of inOrder('list_after')) await attempt(() => extend(f, 'list', f.list_after));
    // An existing field shown somewhere else on the form.
    for (const m of P.moves) await attempt(async () => {
      undo.views.push(await rpc('ir.ui.view', 'create', [{ name: 'prototype move ' + m.field, model: m.model,
        inherit_id: await parentOf(m.model, 'form', m.field), mode: 'extension', priority: 99,
        arch: '<xpath expr="//field[@name=\'' + m.after + '\']" position="after">' +
          '<xpath expr="//field[@name=\'' + m.field + '\']" position="move"/></xpath>' }]));
    });
    // What only a setting shows (Discounts on order lines, Units of Measure...): the
    // view keeps it for an access group; admin gets that group for the screenshot.
    const uid = session.uid;
    const granted = new Set();
    for (const c of P.shows) {
      if (!uid) break;
      let archs = [];
      try {
        archs = await rpc('ir.ui.view', 'search_read', [[['model', '=', c.model], ['arch_db', 'ilike', 'name="' + c.field + '"']]], { fields: ['arch_db'] });
      } catch (e) { continue; }
      for (const a of archs) {
        const xml = new DOMParser().parseFromString(a.arch_db, 'text/xml');
        for (const node of xml.querySelectorAll('field[name="' + c.field + '"][groups]')) {
          for (const g of node.getAttribute('groups').split(',').map((g) => g.trim()).filter((g) => g && !g.startsWith('!'))) {
            if (granted.has(g)) continue;
            granted.add(g);
            if (await rpc('res.users', 'has_group', [[uid], g]).catch(() => true)) continue;
            const [module, name] = g.split('.');
            const found = await rpc('ir.model.data', 'search_read', [[['model', '=', 'res.groups'], ['module', '=', module], ['name', '=', name]]], { fields: ['res_id'], limit: 1 });
            if (!found.length) continue;
            const gid = found[0].res_id;
            try { await rpc('res.users', 'write', [[uid], { group_ids: [[4, gid]] }]); }
            catch (e) { await rpc('res.users', 'write', [[uid], { groups_id: [[4, gid]] }]); }
            (undo.groups = undo.groups || []).push([uid, gid]);
          }
        }
      }
    }
    // A hidden optional column made visible, in the form's lines or in the list.
    for (const c of P.shows) {
      for (const [type, path] of [['form', '//list//field'], ['form', '//tree//field'], ['list', '//field']]) {
        try {
          undo.views.push(await rpc('ir.ui.view', 'create', [{ name: 'prototype show ' + c.field, model: c.model,
            inherit_id: await parentOf(c.model, type, c.field), mode: 'extension', priority: 99,
            arch: '<xpath expr="' + path + '[@name=\'' + c.field + '\']" position="attributes">' +
              '<attribute name="optional">show</attribute></xpath>' }]));
        } catch (e) { /* not in this view */ }
      }
      // Not in any view: nothing to show (the note then says the anchor is missing).
    }
    // A button does nothing: it is only there for the screenshot.
    for (const b of P.buttons.filter((b) => !isNew(b.model))) {
      const act = await rpc('ir.actions.server', 'create', [{ name: 'prototype ' + b.label, model_id: await modelId(b.model),
        state: 'code', code: 'pass' }]);
      undo.server.push(act);
      const button = '<button name="' + act + '" type="action" string="' + esc(b.label) + '"/>';
      const place = async (type, choices) => {
        const parents = type === 'list' ? await viewsOf(b.model, 'list') : [await parentOf(b.model, type, 'the button ' + b.label)];
        let placed = false, error = null;
        for (const inherit_id of parents) {
          // A list made from another has its button already.
          if (type === 'list' && (await archOf(b.model, inherit_id, type)).includes('name="' + act + '"')) continue;
          for (const arch of choices) {
            try {
              undo.views.push(await rpc('ir.ui.view', 'create', [{ name: 'prototype button ' + b.label, model: b.model,
                inherit_id, mode: 'extension', priority: 99, arch }]));
              placed = true;
              break;
            } catch (e) { error = e; }
          }
        }
        if (!placed) throw error || new Error('There is no place for the button ' + b.label + ' on ' + b.model + '.');
      };
      const inHeader = [
        '<xpath expr="(//header/button)[last()]" position="after">' + button + '</xpath>',
        '<xpath expr="//header" position="inside">' + button + '</xpath>',
        '<xpath expr="/*/*[1]" position="before"><header>' + button + '</header></xpath>'];
      if (b.bulk) await attempt(() => place('list', inHeader));
      else if (!b.smart) await attempt(() => place('form', [
        ...(b.after ? ['<xpath expr="(//header/button[@name=\'' + b.after + '\'])[last()]" position="after">' + button + '</xpath>'] : []),
        ...inHeader]));
      else await attempt(() => place('form', ['<xpath expr="//div[@name=\'button_box\']" position="inside"><button name="' + act +
          '" type="action" class="oe_stat_button" icon="fa-files-o"><div class="o_stat_info">' +
          '<span class="o_stat_value">' + esc(b.value || '') + '</span><span class="o_stat_text">' + esc(b.label) +
          '</span></div></button></xpath>']));
    }
    if (mistakes.length) throw new Error(mistakes.join('\n'));
    // Menus by their path from the app down; a part that exists already is used as it is.
    const menuAt = async (path, action) => {
      let parent = false, root = false;
      const parts = path.split('>').map((t) => t.trim()).filter(Boolean);
      for (const [i, name] of parts.entries()) {
        const last = i === parts.length - 1;
        const found = await rpc('ir.ui.menu', 'search', [[['name', '=', name], ['parent_id', '=', parent]]], { limit: 1 });
        const target = 'ir.actions.act_window,' + action;
        if (found.length && !last) parent = found[0];
        else {
          // An app opens its first screen.
          // Configuration comes last, as in Odoo's own apps.
          const vals = { name, parent_id: parent,
            sequence: (/^(configuration|settings)$/i.test(name) ? 900 : 1) + undo.menus.length };
          if (last || i === 0) vals.action = target;
          parent = await rpc('ir.ui.menu', 'create', [vals]);
          undo.menus.push(parent);
        }
        root = root || parent;
      }
      return root;
    };
    const actionOf = {}, rootOf = {};
    for (const m of P.models) {
      let form = m.form;
      // Its buttons do nothing: they are only there for the screenshot.
      for (const [i, b] of P.buttons.entries()) {
        if (b.model !== m.model) continue;
        const act = await rpc('ir.actions.server', 'create', [{ name: 'prototype ' + b.label,
          model_id: await modelId(m.model), state: 'code', code: 'pass' }]);
        undo.server.push(act);
        form = form.replace('name="' + P.buttonNames[i] + '"', 'name="' + act + '"');
        m.list = m.list.replace('name="' + P.buttonNames[i] + '"', 'name="' + act + '"');
      }
      undo.views.push(await view({ name: 'prototype ' + m.model + ' list', model: m.model, type: 'list', arch: m.list }));
      undo.views.push(await view({ name: 'prototype ' + m.model + ' form', model: m.model, type: 'form', arch: form }));
      const action = await rpc('ir.actions.act_window', 'create', [{ name: m.label, res_model: m.model,
        view_mode: (major < 18 ? 'tree' : 'list') + ',form' }]);
      undo.actions.push(action);
      actionOf[m.model] = action;
      if (m.menu) rootOf[m.model] = await menuAt(m.menu, action);
    }
    // Lines have no menu of their own: they are shown in the app of the others.
    const app = Object.values(rootOf)[0];
    const pageOf = (model, type) => '/web#action=' + actionOf[model] + '&model=' + model + '&view_type=' + type +
      (rootOf[model] || app ? '&menu_id=' + (rootOf[model] || app) : '');
    const slugOf = (label) => String(label).toLowerCase().replace(/\W+/g, '_');
    // A name written by hand, as a picture.
    const signed = (name) => {
      const paper = document.createElement('canvas');
      [paper.width, paper.height] = [360, 110];
      const pen = paper.getContext('2d');
      pen.font = 'italic 44px cursive';
      pen.fillStyle = '#1c3d8f';
      pen.fillText(String(name), 14, 70, 330);
      return paper.toDataURL('image/png').split(',')[1];
    };
    // A sample's values as Odoo stores them; what cannot be found is left out and told.
    const valuesOf = async (model, sample) => {
      const vals = {};
      for (const [name, value] of Object.entries(sample)) {
        const f = P.fields.find((d) => d.model === model && d.name === name);
        if (!f && name !== 'x_name') { problems.push('Example record: ' + model + ' has no field ' + name + '.'); continue; }
        const ref = async (n) => {
          let id = ((await rpc(f.relation, 'name_search', [], { name: String(n), limit: 1 }))[0] || [])[0];
          // An example the database lacks is made for the pictures, when a name is enough.
          if (!id) try {
            id = (await rpc(f.relation, 'name_create', [String(n)]))[0];
            if (!isNew(f.relation)) undo.records.push([f.relation, id]);
          } catch (e) { id = 0; }
          if (!id) problems.push('Example record: no ' + f.relation + ' is called "' + n + '", so ' + name + ' is empty.');
          return id;
        };
        if (value === null || value === undefined) continue;
        if (f && f.type === 'many2one') { const id = await ref(value); if (id) vals[name] = id; }
        else if (f && f.type === 'many2many') {
          const ids = [];
          for (const n of [].concat(value)) { const id = await ref(n); if (id) ids.push(id); }
          vals[name] = [[6, 0, ids]];
        } else if (f && f.type === 'one2many') {
          vals[name] = [];
          for (const line of [].concat(value))
            vals[name].push([0, 0, await valuesOf(f.relation, typeof line === 'object' ? line : { x_name: line })]);
        } else if (f && f.type === 'selection') vals[name] = slugOf(value);
        else if (f && f.type === 'signature') vals[name] = signed(value);
        else vals[name] = value;
      }
      return vals;
    };
    for (const m of P.models) {
      pages['model:' + m.model] = pageOf(m.model, 'list');
      pages['model:' + m.model + '/new'] = pageOf(m.model, 'form');
      // Example records, removed with the model.
      for (const [i, sample] of (m.samples || []).entries()) {
        const vals = await valuesOf(m.model, sample);
        let id;
        try { id = await rpc(m.model, 'create', [vals]); }
        catch (e) {
          problems.push('Example record ' + (i + 1) + ' of ' + m.model + ' has only its name: ' + String((e && e.message) || e));
          id = await rpc(m.model, 'create', [{ x_name: vals.x_name || m.label + ' ' + (i + 1) }]);
        }
        id = Array.isArray(id) ? id[0] : id;
        pages['model:' + m.model + '/' + (i + 1)] = pageOf(m.model, 'form') + '&id=' + id;
      }
    }
  } catch (e) {
    return JSON.stringify({ pages, undo, error: String((e && e.message) || e) + ' (on ' + location.href + ')' });
  }
  // Odoo 19+ keeps views in a browser cache it only clears for changes made through
  // its own client: clear it, or the screenshots show the views from before.
  try {
    odoo.loader.modules.get('@web/core/network/rpc').rpcBus.trigger('CLEAR-CACHES');
    await new Promise((r) => setTimeout(r, 300));
  } catch (e) { /* older Odoo: no such cache */ }
  return JSON.stringify({ pages, undo, problems: [...new Set(problems)] });
})()"""

UNDO_JS = r"""(async () => {
  const U = __UNDO__ || {};
  __RPC__
  const errors = [];
  // Access given to admin for the screenshot, taken back first.
  for (const [uid, gid] of (U.groups || [])) {
    try { await rpc('res.users', 'write', [[uid], { group_ids: [[3, gid]] }]); }
    catch (e) {
      try { await rpc('res.users', 'write', [[uid], { groups_id: [[3, gid]] }]); }
      catch (e2) { errors.push(String((e2 && e2.message) || e2)); }
    }
  }
  const steps = [['ir.ui.menu', U.menus], ['ir.actions.act_window', U.actions], ['ir.ui.view', U.views], ['ir.actions.server', U.server],
    ...(U.access || []).map(([model, id]) => [model, [id]]),
    // Lines before the field pointing back, which Odoo keeps while they use it.
    ['ir.model.fields', U.lines], ['ir.model.fields', U.fields], ['ir.model', U.models],
    ...(U.records || []).map(([model, id]) => [model, [id]])];
  for (const [model, ids] of steps) {
    if (!ids || !ids.length) continue;
    try { await rpc(model, 'unlink', [ids.slice().reverse()]); }
    catch (e) { errors.push(String((e && e.message) || e)); }
  }
  return JSON.stringify(errors);
})()"""
