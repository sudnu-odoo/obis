# ruff: noqa: E501
"""Finding on an open page what a person would click, by what they read on it."""

import json

TARGET = "data-obis-click"
"""Marks the element found, for the browser to click it like a mouse does."""


def find_script(text: str) -> str:
    """Script marking what shows `text`: a button, link, tab, menu or choice first (also
    without the count of a smart button: "Vendor Bills" for "1 Vendor Bills"), else a field
    or a cell by its technical name, else any text on the page. Only the open pop-up or list
    is searched when there is one with it. Answers "ok", "chosen" for a choice of an opened
    list, or the texts there are, as JSON."""
    wanted = json.dumps(text, ensure_ascii=False)
    return _FIND_JS.replace("__TEXT__", wanted).replace("__TARGET__", TARGET)


OPEN_LIST_JS = r"""(() => {
  const at = document.activeElement;
  if (!at || document.querySelector('.o-autocomplete--dropdown-menu, .o_select_menu_menu')) return 'none';
  const inputs = '.o-autocomplete--input, .o_select_menu_toggler';
  // The product of a line is chosen in a list laid over the text that gets the focus.
  const input = at.matches(inputs) ? at : (at.closest('td') || at).querySelector(inputs);
  if (!input) return 'none';
  input.setAttribute('__TARGET__', '');
  return 'ok';
})()""".replace("__TARGET__", TARGET)
"""Marks the field that a click made editable when its list is still closed."""

UNMARK_JS = f"document.querySelectorAll('[{TARGET}]').forEach((e) => e.removeAttribute('{TARGET}'))"

FORGET_CHANGES_JS = "navigator.sendBeacon = () => true"
"""Odoo saves what was typed on a form when its page is left; a picture changes nothing."""

_FIND_JS = r"""(() => {
  document.querySelectorAll('[__TARGET__]').forEach((e) => e.removeAttribute('__TARGET__'));
  const plain = (t) => (t || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const words = (t) => plain(t).replace(/[\d.,%/]+/g, ' ').replace(/\s+/g, ' ').trim();
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== 'hidden'; };
  const text = __TEXT__, wanted = plain(text);
  const pressed = 'button, a, .nav-link, .dropdown-item, .o-autocomplete--dropdown-item, [role=button], [role=option], [role=menuitem], [role=tab], label.btn, article';
  const inside = (on) => {
    const all = [...on.querySelectorAll(pressed)].filter((e) => seen(e) && plain(e.innerText));
    const named = /^[a-z_0-9]+$/.test(text)
      ? [...on.querySelectorAll('.o_field_widget[name="' + text + '"], td[name="' + text + '"], button[name="' + text + '"]')].filter(seen) : [];
    // Some versions show a line's product and its description in one column of its own name.
    if (!named.length && /^product(_template|_tmpl)?_id$/.test(text)) {
      const both = [...on.querySelectorAll('.o_selected_row td, .o_data_row td')].filter((e) => seen(e) && /product/.test(e.getAttribute('name') || ''));
      named.push(...both.slice(0, 1));
    }
    const box = named[0] && (named[0].matches('td') ? named[0] : [...named[0].querySelectorAll('input, select, textarea')].find(seen) || named[0]);
    const leaf = () => [...on.querySelectorAll('*')].find((e) => seen(e) &&
      [...e.childNodes].some((n) => n.nodeType === 3 && plain(n.data) === wanted));
    return all.find((e) => plain(e.innerText) === wanted) ||
      (words(text) && all.find((e) => words(e.innerText) === words(text))) || box || leaf();
  };
  const open = [...document.querySelectorAll('.o-autocomplete--dropdown-menu, .o-dropdown--menu, .o_select_menu_menu, .modal .modal-content')].filter(seen).reverse();
  let found = null;
  // The link adding a line is worded differently from one app and version to the next.
  const adding = /^add (a |an )?(new )?(line|product|item)$/.test(wanted) &&
    [...document.querySelectorAll('.o_field_x2many_list_row_add a, .o_field_x2many_list_row_add button')].find(seen);
  for (const on of [...open, document]) if ((found = inside(on))) break;
  found = found || adding;
  if (!found) {
    const all = [...document.querySelectorAll(pressed)].filter((e) => seen(e) && plain(e.innerText));
    return JSON.stringify([...new Set(all.map((e) => e.innerText.replace(/\s+/g, ' ').trim().slice(0, 40)))].slice(0, 25));
  }
  found.setAttribute('__TARGET__', '');
  return found.closest('.o-autocomplete--dropdown-menu, .o-dropdown--menu, .o_select_menu_menu') ? 'chosen' : 'ok';
})()"""
