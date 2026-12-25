# ruff: noqa: E501
"""What is shown on an open page without touching the database: rows ticked, a drop-down
opened, example values filled in, things crossed out. It is there only for the picture."""

import json
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import Field

from .page_scripts import CLEAN_HTML_JS
from .schema import U32, ToolModel, optional


class Dropdown(ToolModel):
    """The choices of a field, opened under it."""

    field: str = Field(description='The field whose list is open, e.g. "partner_id".')
    choices: list[str] = Field(
        default_factory=list, description="What the user can choose, 2 to 5 examples."
    )
    blocked: list[str] = Field(
        default_factory=list, description="What is no longer offered: shown crossed out."
    )


class StatusBar(ToolModel):
    """The status bar of an existing form with the statuses it will have."""

    steps: list[str] = Field(description="Every status in order, by its label.")
    current: str = Field(description="The one the record is in.")


class Added(ToolModel):
    """Something new that is neither a field nor a button."""

    like: str = Field(
        description="A text on the existing thing it looks like and comes after, e.g. the last "
        'total, "Configuration" in a menu bar, a choice of an opened filter list.'
    )
    text: str = Field(description='Its own text, e.g. "Dept Review".')
    value: str | None = optional('Its number or amount, when the existing one has one: "$ 750.00".')


class Changed(ToolModel):
    """Something existing as it will look after the change."""

    what: str = Field(
        description='A text on it, a field or button by its technical name, "dialog" for the open '
        'pop-up,\n"column:Taxes" for a whole column of a table, by its title, or "whole:Chair" for the '
        "whole card, line or\nrow with that text on it, e.g. to grey it out."
    )
    text: str | None = optional("Its new text.")
    below: str | None = optional(
        'A small text added under it, which it keeps: "Stock: 12" on a card, "9 available" on '
        'a line. Note it\nas "item:<that text>".'
    )
    style: str | None = optional(
        'Its new look: Bootstrap classes ("modal-fullscreen", "fw-bold text-center") or CSS '
        '("color: #0000ee").'
    )
    remove: bool = Field(default=False, description="It is gone.")


class Dressing(ToolModel):
    """The part of a scenario that only changes the picture."""

    view: Literal["list", "kanban", "pivot", "graph", "calendar", "activity"] | None = optional(
        "On a page with several views: the one to show, e.g. a report as `pivot`."
    )
    select: U32 | None = optional(
        "On a list: tick this many rows, so its bulk buttons are seen (2 by itself when the "
        "screen\nhas `new_buttons` on a list)."
    )
    fill: dict[str, str] = Field(
        default_factory=dict,
        description="Example values shown in existing fields, by technical name, when the "
        "record's own do\nnot tell the story; in a table one value per row: "
        '{"discount": "15.00 | 5.00"}.\nNew fields: their `value`.',
    )
    status: StatusBar | None = optional("New statuses in the status bar of an existing form.")
    dropdown: Dropdown | None = optional("A field's list opened: what can and cannot be chosen.")
    added: list[Added] = Field(
        default_factory=list,
        description="New totals, menus, filters or cards: made for the picture after an "
        'existing one, to\nnote as "item:<its text>". Never only write that something is added: '
        "show it.",
    )
    changed: list[Changed] = Field(
        default_factory=list,
        description="Existing things as they will look: other words, another size or place, "
        "gone. For the TO-BE\npicture beside the one of today.",
    )
    document: str | None = optional(
        "On a report page: the new printed document, everything between the company's header and "
        "footer,\nas simple HTML with Bootstrap classes and made-up data. It takes the place of "
        "today's content, in\nOdoo's own layout; notes then point at its texts. Never draw a "
        "document with boxes."
    )
    crossed: list[str] = Field(
        default_factory=list,
        description="Rows, cards, menus or buttons the user no longer sees, by a text on them: "
        "crossed out.",
    )
    hide: list[str] = Field(
        default_factory=list,
        description="Buttons (by label) or fields (by technical name) that are not there in "
        "this case.",
    )


CHOICE_HEIGHT = 34
"""What one choice of an opened list takes, in pixels."""


def dropdown_length(d: Dressing) -> int:
    """How many lines the opened list has."""
    return len(d.dropdown.choices) + len(d.dropdown.blocked) if d.dropdown else 0


def arrange_script(d: Dressing) -> str | None:
    """Script choosing the view and ticking rows, before anything is clicked. Answers the
    problems met, as a JSON list."""
    if d.view is None and d.select is None:
        return None
    return _script(_ARRANGE_JS, {"view": d.view, "select": d.select or 0})


def dress_script(
    d: Dressing, values: Mapping[str, str], kept: Mapping[str, str] | None = None
) -> str | None:
    """Script showing the rest once the page is as it should be, `values` being those of
    the new fields and `kept` those of an earlier picture, shown where the page has them.
    Answers the problems met, as a JSON list."""
    wanted = {
        "kept": dict(kept or {}),
        "fill": {**values, **d.fill},
        "status": d.status.model_dump() if d.status else None,
        "dropdown": d.dropdown.model_dump() if d.dropdown else None,
        "added": [a.model_dump() for a in d.added],
        "changed": [c.model_dump() for c in d.changed],
        "document": d.document,
        "crossed": d.crossed,
        "hide": d.hide,
    }
    return _script(_DRESS_JS, wanted) if any(wanted.values()) else None


def _script(template: str, wanted: dict[str, Any]) -> str:
    return template.replace("__WANTED__", json.dumps(wanted, ensure_ascii=False))


_ARRANGE_JS = r"""(async () => {
  const W = __WANTED__, problems = [];
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const until = async (seen) => { for (let i = 0; i < 60 && !seen(); i++) await wait(100); };
  if (W.view) {
    const shown = () => document.querySelector('.o_' + W.view + '_view, .o_' + W.view + '_renderer');
    const button = document.querySelector('.o_switch_view.o_' + W.view);
    if (!shown() && button) { button.click(); await until(shown); await wait(300); }
    if (!shown()) problems.push('this page has no ' + W.view + ' view');
  }
  if (W.select) {
    const boxes = [...document.querySelectorAll('.o_data_row .o_list_record_selector input')];
    for (const box of boxes.slice(0, W.select)) { box.click(); await wait(80); }
    if (!boxes.length) problems.push('there are no rows to tick');
    await wait(200);
  }
  return JSON.stringify(problems);
})()"""

# Overlays are marked `o_obis_item`: the map of the page reads them as items.
_DRESS_JS = (
    r"""(() => {"""
    + CLEAN_HTML_JS
    + r"""
  const W = __WANTED__, problems = [];
  const plain = (t) => (t || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1; };
  const top = document.querySelector('.modal .modal-content') || document;
  const put = (style, parent) => {
    const e = document.createElement('div');
    e.style.cssText = style;
    (parent || document.body).appendChild(e);
    return e;
  };

  if (W.document) {
    const article = document.querySelector('.article') || document.querySelector('.page');
    if (article) article.innerHTML = cleanHtml(W.document);
    else problems.push('this page is not a report, so its new document is not shown');
  }

  // Example values, typed over what the page shows.
  const write = (box, value) => {
    const tick = box.querySelector('input[type=checkbox]');
    const select = box.querySelector('select');
    const input = [...box.querySelectorAll('input, textarea')].find(seen);
    if (tick) { tick.checked = /^(true|yes|checked|on|1)$/i.test(value); return; }
    if (select) {
      let option = [...select.options].find((o) => plain(o.text) === plain(value));
      if (!option) { option = new Option(value, value); select.add(option); }
      select.value = option.value;
    } else if (box.matches('.o_field_many2many_tags, .o_field_many2many_tags_avatar')) {
      const tags = box.querySelector('.o_tags_input') || box;
      tags.querySelectorAll('.o_tag, .obis_tag').forEach((e) => e.remove());
      for (const one of value.split(',').reverse()) {
        const tag = document.createElement('span');
        tag.className = 'badge rounded-pill obis_tag border me-1';
        tag.style.cssText = 'color:#212529;background:#fff';
        tag.textContent = one.trim();
        tags.prepend(tag);
      }
    } else if (box.matches('.o_field_signature')) {
      box.innerHTML = '<span style="font: italic 30px cursive; border: 1px solid #ccc; padding: 6px 24px"></span>';
      box.firstChild.textContent = value;
    } else if (input) input.value = value;
    else {
      const words = document.createTreeWalker(box, NodeFilter.SHOW_TEXT);
      let first = null, node;
      while ((node = words.nextNode())) { if (!first && node.data.trim()) first = node; else node.data = ''; }
      if (first) first.data = value; else (box.querySelector('span, div') || box).textContent = value;
    }
  };
  const show = (name, value) => {
    // On the pop-up first, else on the page behind it.
    const all = (sel) => [top, document].map((on) => [...on.querySelectorAll(sel)].filter(seen)).find((l) => l.length) || [];
    const field = all('.o_field_widget[name="' + name + '"]').find((e) => !e.closest('td'));
    const cells = all('.o_data_row td[name="' + name + '"]');
    if (field) {
      // A record's name is above the form too.
      const before = plain((field.querySelector('input') || {}).value || field.innerText);
      if (/^(x_)?name$/.test(name) && before)
        for (const e of document.querySelectorAll('.o_control_panel *'))
          if (!e.children.length && plain(e.textContent) === before) e.textContent = value;
      write(field, value);
    }
    else if (cells.length) value.split('|').forEach((v, i) => cells[i] && write(cells[i], v.trim()));
    return Boolean(field || cells.length);
  };
  for (const [name, value] of Object.entries(W.kept)) show(name, value);
  for (const [name, value] of Object.entries(W.fill))
    if (!show(name, value)) problems.push('the example value of ' + name + ' is not shown, it is not on this page');

  if (W.status) {
    const bar = [...document.querySelectorAll('.o_statusbar_status')].find(seen);
    const steps = bar ? [...bar.querySelectorAll('.o_arrow_button')].filter(seen) : [];
    if (!steps.length) problems.push('this page has no status bar');
    else {
      const x = (e) => e.getBoundingClientRect().x;
      const reversed = steps.length > 1 ? x(steps[0]) > x(steps[1]) : false;
      const isNow = (b) => b.classList.contains('o_arrow_button_current');
      const nowOne = steps.find(isNow) || steps[0], other = steps.find((b) => !isNow(b)) || steps[0];
      const inOrder = W.status.steps.map((label, i) => {
        const now = plain(label) === plain(W.status.current);
        const b = (now ? nowOne : other).cloneNode(true);
        b.textContent = label;
        b.dataset.value = plain(label).replace(/\W+/g, '_');
        b.disabled = !now;
        b.classList.remove('d-none', 'o_first', 'o_last', 'dropdown-toggle');
        b.classList.toggle('o_arrow_button_current', now);
        if (i === 0) b.classList.add(reversed ? 'o_last' : 'o_first');
        if (i === W.status.steps.length - 1) b.classList.add(reversed ? 'o_first' : 'o_last');
        return b;
      });
      bar.replaceChildren(...(reversed ? inOrder.reverse() : inOrder));
    }
  }

  // One more of a row of things that look alike: a copy of the whole one (a total with its
  // label, a menu), told apart by its siblings being made the same way.
  const kin = (e) => e.tagName + ' ' + [...e.classList].filter((c) => !/active|selected|current/.test(c)).sort()[0];
  const wholeOf = (e) => {
    for (let one = e; one && one.parentElement && one !== document.body; one = one.parentElement)
      if ([...one.parentElement.children].some((o) => o !== one && seen(o) && kin(o) === kin(one) && plain(o.innerText))) return one;
    return e;
  };
  const wordsIn = (e) => {
    const walk = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), found = [];
    while (walk.nextNode()) if (walk.currentNode.data.trim()) found.push(walk.currentNode);
    return found;
  };
  const lastLike = {};
  for (const { like, text, value } of W.added) {
    const holders = [...document.querySelectorAll('body *')].filter((e) => seen(e) && !e.closest('.o_obis_item') &&
      [...e.childNodes].some((n) => n.nodeType === 3 && plain(n.data) === plain(like)));
    if (!holders.length) { problems.push('there is nothing called "' + like + '" to add "' + text + '" after'); continue; }
    const model = wholeOf(holders[0]);
    const copy = model.cloneNode(true);
    copy.classList.add('o_obis_item');
    copy.classList.remove('active', 'selected');
    const words = wordsIn(copy);
    const label = words.find((n) => plain(n.data) === plain(like)) || words[0];
    label.data = text;
    const number = words.find((n) => n !== label && /\d/.test(n.data));
    if (value && number) number.data = value;
    (lastLike[plain(like)] || model).after(copy);
    lastLike[plain(like)] = copy;
  }

  const holding = (text, on) => [...on.querySelectorAll('*')].filter((e) => seen(e) &&
    [...e.childNodes].some((n) => n.nodeType === 3 && plain(n.data) === plain(text)));
  const meant = (what) => {
    if (what === 'dialog') return [...document.querySelectorAll('.modal-dialog')].slice(-1);
    if (what.startsWith('whole:')) return holding(what.slice(6).trim(), top).slice(0, 1).map(wholeOf);
    if (what.startsWith('column:')) {
      const name = what.slice(7).trim();
      const title = [...top.querySelectorAll('th')].find((e) => e.dataset.name === name || plain(e.innerText) === plain(name));
      if (!title) return [];
      const at = title.cellIndex;
      return [...title.closest('table').rows].map((row) => row.cells.length > at && row.cells.length === title.parentElement.cells.length ? row.cells[at] : null).filter(Boolean);
    }
    const named = [...top.querySelectorAll('.o_field_widget, button')].filter((e) => seen(e) && e.getAttribute('name') === what);
    return named.length ? named : holding(what, top).slice(0, 1);
  };
  for (const { what, text, below, style, remove } of W.changed) {
    const found = meant(what);
    if (!found.length) { problems.push('there is nothing called "' + what + '" to change'); continue; }
    for (const e of found) {
      if (remove) { e.style.display = 'none'; continue; }
      if (style && style.includes(':')) e.style.cssText += ';' + style;
      else if (style) e.classList.add(...style.split(/\s+/).filter(Boolean));
      // Odoo keeps a margin around its pop-ups, also around a full-screen one.
      if (e.matches('.modal-fullscreen')) e.style.cssText += ';margin:0;padding:0;height:100vh;max-height:none';
    }
    if (text != null && !remove) { const [first] = wordsIn(found[0]); if (first) first.data = text; else found[0].textContent = text; }
    if (below) {
      const small = document.createElement('div');
      small.className = 'o_obis_item small text-muted';
      small.textContent = below;
      found[0].appendChild(small);
    }
  }

  for (const what of W.hide) {
    const found = [...document.querySelectorAll('button, a.btn, .dropdown-item, .o_field_widget[name="' + CSS.escape(what) + '"], .o_form_label')]
      .filter((e) => seen(e) && (plain(e.innerText) === plain(what) || e.getAttribute('name') === what ||
        (e.getAttribute('for') || '').replace(/_\d+$/, '') === what));
    found.forEach((e) => { e.style.display = 'none'; });
  }

  // A red line through something, as the reader would draw it; two across a card.
  const cross = (e) => {
    const r = e.getBoundingClientRect();
    e.classList.add('o_obis_item');
    if (r.height > 60) {
      const card = put('position:fixed;z-index:9999;left:' + r.x + 'px;top:' + r.y + 'px;width:' + r.width + 'px;height:' + r.height + 'px');
      card.innerHTML = '<svg width="100%" height="100%" viewBox="0 0 100 100" preserveAspectRatio="none">' +
        '<path d="M2 4L98 96M98 4L2 96" stroke="#e03131" stroke-width="2" vector-effect="non-scaling-stroke" opacity=".75"/></svg>';
      return;
    }
    put('position:fixed;z-index:9999;height:2px;background:rgba(224,49,49,.75);left:' + (r.x + 4) + 'px;width:' +
      (r.width - 8) + 'px;top:' + (r.y + r.height / 2 - 1) + 'px');
  };
  if (W.dropdown) {
    const box = [...top.querySelectorAll('.o_field_widget[name="' + W.dropdown.field + '"], td[name="' + W.dropdown.field + '"]')].find(seen);
    if (!box) problems.push('there is no field ' + W.dropdown.field + ' to open the list of');
    else {
      const r = box.getBoundingClientRect();
      const list = put('position:fixed;z-index:9998;background:#fff;border:1px solid #ced4da;border-radius:4px;' +
        'box-shadow:0 6px 16px rgba(0,0,0,.18);padding:4px 0;font-size:14px;color:#212529;left:' + r.x +
        'px;top:' + (r.bottom + 2) + 'px;min-width:' + Math.max(Math.min(r.width, 420), 240) + 'px');
      const line = (text) => {
        const e = put('padding:5px 16px;white-space:nowrap', list);
        e.textContent = text;
        e.classList.add('o_obis_item');
        return e;
      };
      W.dropdown.choices.forEach((text) => line(text));
      W.dropdown.blocked.map((text) => line(text)).forEach(cross);
    }
  }
  const whole = '.o_data_row, .o_kanban_record, .dropdown-item, .o_app, .nav-link, button, a.btn';
  for (const text of W.crossed) {
    const parts = [...document.querySelectorAll(whole)].filter((e) => seen(e) && plain(e.innerText).includes(plain(text)));
    const exact = parts.filter((e) => plain(e.innerText) === plain(text));
    const found = exact.length ? exact : parts.filter((e) => !parts.some((o) => o !== e && e.contains(o)));
    if (!found.length) problems.push('there is nothing called "' + text + '" to cross out');
    else if (exact.length) cross(exact[0]);
    else found.forEach((e) => cross(e.closest('.o_data_row, .o_kanban_record') || e));
  }
  return JSON.stringify(problems);
})()"""
)
