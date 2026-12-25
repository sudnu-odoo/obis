# ruff: noqa: E501
"""Scripts run in the logged-in Odoo page."""

import json
from collections.abc import Sequence

from .shots import KINDS

# `rpc(model, method, args, kwargs)`: a model method called through Odoo's JSON-RPC as the
# logged-in user, throwing Odoo's message on error. Inlined at the top of the page scripts
# that need it.
RPC_JS = r"""
  const rpc = async (model, method, args, kwargs) => {
    const r = await fetch('/web/dataset/call_kw/' + model + '/' + method, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ jsonrpc: '2.0', method: 'call',
        params: { model, method, args, kwargs: kwargs || {} } }) });
    const j = await r.json();
    if (j.error) throw new Error((j.error.data && j.error.data.message) || j.error.message);
    return j.result;
  };
"""

# `cleanHtml(text)`: simple HTML written for a picture, without anything that runs or that
# would be fetched from outside.
CLEAN_HTML_JS = r"""
  const cleanHtml = (text) => {
    const doc = new DOMParser().parseFromString(text, 'text/html');
    doc.querySelectorAll('script, iframe, object, embed, link, meta, base, form, svg').forEach((e) => e.remove());
    for (const e of doc.querySelectorAll('*'))
      for (const { name, value } of [...e.attributes])
        if (/^on/i.test(name) || ['srcset', 'srcdoc', 'action', 'formaction', 'background'].includes(name) ||
            (['src', 'href', 'poster'].includes(name) && !/^(data:image\/|\/(?!\/)|#)/i.test(value.trim())) ||
            (name === 'style' && /url\s*\(|@import/i.test(value))) e.removeAttribute(name);
    doc.querySelectorAll('style').forEach((e) => { if (/url\s*\(|@import/i.test(e.textContent)) e.remove(); });
    return doc.body.innerHTML;
  };
"""

# The height a printed document needs to be seen whole.
# Where the printed words end: a page is pictured down to its last line, noted or not.
PRINTED_BOTTOM_JS = r"""(() => {
  const walk = document.createTreeWalker(document.querySelector('main') || document.body, NodeFilter.SHOW_TEXT);
  let bottom = 0;
  while (walk.nextNode()) {
    if (!walk.currentNode.data.trim()) continue;
    const words = document.createRange();
    words.selectNodeContents(walk.currentNode);
    bottom = Math.max(bottom, words.getBoundingClientRect().bottom);
  }
  return String(Math.ceil(bottom));
})()"""

REPORT_HEIGHT_JS = "String(Math.ceil(document.querySelector('main, body').scrollHeight))"

# Forgets the app of the page before: Odoo keeps it for a page that does not name one, and
# the picture would have the menu bar of another app.
FORGET_APP_JS = "sessionStorage.clear()"

# The menu bar of the app that has the model's own menu, when the page did not say its app.
_SHOW_APP_JS = r"""(async () => { __RPC__
  const named = () => (document.querySelector('.o_menu_brand') || {}).innerText;
  if (named()) return 'ok';
  const menus = odoo.__WOWL_DEBUG__.root.env.services.menu;
  const actions = await rpc('ir.actions.act_window', 'search', [[['res_model', '=', __MODEL__]]]);
  const apps = menus.getAll().filter((m) => m.appID && m.actionID && actions.includes(m.actionID)).map((m) => m.appID);
  if (!apps.length) return 'none';
  const count = (id) => apps.filter((a) => a === id).length;
  menus.setCurrentMenu(apps.reduce((a, b) => (count(b) > count(a) ? b : a)));
  await new Promise((r) => setTimeout(r, 200));
  return 'ok';
})()"""


def show_app_js(model: str) -> str:
    return _SHOW_APP_JS.replace("__RPC__", RPC_JS).replace("__MODEL__", json.dumps(model))


# Whether the page shows one record, as a form.
SHOWS_FORM_JS = "!!document.querySelector('.o_form_view')"

# Whether the form's status bar has too little room, so that Odoo folded its steps away.
STATUS_FOLDED_JS = r"""(() => {
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1; };
  const bar = [...document.querySelectorAll('.o_form_view .o_statusbar_status')].find(seen);
  return !!bar && [...bar.querySelectorAll('.dropdown-toggle')].some(seen);
})()"""

# Submits Odoo's login form as admin when the page shows one; returns whether it did.
LOGIN_JS = (
    "(() => { const login = document.querySelector('input[name=login]'); "
    "if (!login || !login.form) return false; login.value = 'admin'; "
    "login.form.querySelector('input[name=password]').value = 'admin'; "
    "login.form.submit(); return true; })()"
)

# True once an Odoo view is drawn and nothing is loading any more. Other pages (a report, the
# cash register, the website) have no web client around them: they are ready once loaded, with
# something on them, and no longer growing since the last time this was asked.
READY_JS = r"""(() => {
  if (document.querySelector('.o_loading_indicator, .o_blockUI, .o_loading, .pos-loader, .o-autocomplete .fa-spin')) return false;
  const path = location.pathname;
  if (/^\/(odoo|web)(\/|$)/.test(path)) return !!document.querySelector('.o_action_manager > *, .o_home_menu');
  if (path.startsWith('/report/')) return document.readyState === 'complete';
  const size = document.querySelectorAll('body *').length, before = window.__obis_size;
  window.__obis_size = size;
  return document.readyState === 'complete' && size === before && !!document.body.innerText.trim();
})()"""

# Runs before each page's own scripts.
NO_ANIMATION_JS = (
    "document.addEventListener('DOMContentLoaded', () => { "
    "const s = document.createElement('style'); "
    "s.textContent = '*, *::before, *::after { transition: none !important; "
    "animation: none !important; }'; document.head.appendChild(s); })"
)

# Hides a form's chatter: the sheet then takes the whole width.
HIDE_CHATTER_JS = (
    "(() => { const s = document.createElement('style'); "
    "s.textContent = '.o-mail-Form-chatter, .o-mail-ChatterContainer { display: none !important; }'; "
    "document.head.appendChild(s); return 'ok'; })()"
)

# Visible fields, labels, buttons, list columns and tabs with their boxes, then the short
# texts that are none of these. Returned as a JSON string.
_ELEMENTS_JS = r"""(() => {
  const K = __KINDS__;
  const out = [], seen = new Set();
  const dialog = [...document.querySelectorAll('.modal.show .modal-content, .o_dialog .modal-content')].pop();
  // Behind an open pop-up: the reader does not see it.
  const covered = (el, r) => {
    if (!dialog || dialog.contains(el) || el.classList.contains('o_obis_item')) return false;
    const d = dialog.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    return x > d.left && x < d.right && y > d.top && y < d.bottom;
  };
  const add = (kind, name, text, el, box) => {
    const r = box || el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.bottom <= 0 || r.right <= 0 ||
        r.top >= innerHeight || r.left >= innerWidth) return;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none' || st.opacity === '0') return;
    if (covered(el, r)) return;
    // What the chatter says is looked for whole; elsewhere the start of a text names it.
    const t = (text || '').replace(/[\u200b\u200c]/g, '').replace(/\s+/g, ' ').trim()
      .slice(0, [K.message, K.activity].includes(kind) ? 600 : 60);
    const key = [kind, name, t, Math.round(r.x), Math.round(r.y)].join('|');
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ kind, name: name || '', text: t, x: Math.round(r.x), y: Math.round(r.y),
               w: Math.round(r.width), h: Math.round(r.height) });
  };
  // A field's box ends where its value does, not where its column of the form does.
  const pen = document.createElement('canvas').getContext('2d');
  const tight = (el) => {
    const r = el.getBoundingClientRect();
    if (el.matches('.o_field_x2many, .o_field_html, .o_field_text, .o_field_boolean')) return r;
    let right = r.left + 60;
    el.querySelectorAll('input, select').forEach(i => {
      const st = getComputedStyle(i);
      pen.font = st.fontWeight + ' ' + st.fontSize + ' ' + st.fontFamily;
      const shown = i.value || i.placeholder || '';
      right = Math.max(right, i.getBoundingClientRect().left + pen.measureText(shown).width + 14);
    });
    el.querySelectorAll('img').forEach(i => { right = Math.max(right, i.getBoundingClientRect().right); });
    const words = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    while (words.nextNode()) {
      if (!words.currentNode.data.trim()) continue;
      const text = document.createRange();
      text.selectNodeContents(words.currentNode);
      for (const part of text.getClientRects()) right = Math.max(right, part.right + 8);
    }
    return new DOMRect(r.x, r.y, Math.min(r.right, right) - r.x, r.height);
  };
  // What an editable field holds is not among the page's texts.
  const typed = (el) => { const i = el.querySelector('input:not([type=checkbox]), select, textarea'); return i ? (i.selectedOptions ? (i.selectedOptions[0] || {}).text : i.value) : ''; };
  // A column from its title down to its last line.
  const column = (th) => {
    const r = th.getBoundingClientRect();
    const rows = th.closest('table').querySelectorAll('.o_data_row');
    const last = rows.length ? rows[rows.length - 1].getBoundingClientRect().bottom : r.bottom;
    return new DOMRect(r.x, r.y, r.width, Math.max(Math.min(last, innerHeight), r.bottom) - r.y);
  };
  const all = (sel, f) => document.querySelectorAll(sel).forEach(f);
  // An open pop-up comes first: what is behind it is not what the reader sees.
  if (dialog) {
    add(K.dialog, 'dialog', (dialog.querySelector('.modal-title') || {}).innerText, dialog);
    dialog.querySelectorAll('.o_field_widget[name]').forEach(el =>
      add(K.dialog, el.getAttribute('name'), el.innerText, el));
    dialog.querySelectorAll('button, a.btn').forEach(el =>
      add(K.dialog, el.getAttribute('name') || '', el.innerText, el));
  }
  // The status bar, and each of its steps: "statusbar", "status:ready".
  // The status the record is in names the whole bar.
  const now = (bar) => bar.querySelector('.o_arrow_button_current, [aria-checked=true], [aria-current=step]');
  all('.o_statusbar_status', el => add(K.statusbar, 'statusbar', (now(el) || el).innerText, el));
  all('.o_statusbar_status button, .o_statusbar_status .o_arrow_button', el =>
    add(K.status, el.getAttribute('data-value') || (el.innerText || '').trim().toLowerCase(), el.innerText, el));
  all('.o-mail-Activity', el => add(K.activity, '', el.innerText, el));
  all('.o-mail-Message', el => add(K.message, '', (el.querySelector('.o-mail-Message-body') || el).innerText, el));
  all('.o_obis_item', el => add(K.item, '', el.innerText, el));
  // List cells of the first rows, by their field: "cell:product_id".
  document.querySelectorAll('.o_data_row').forEach((row, i) => {
    if (i < 3) row.querySelectorAll('td[name]').forEach(el => add(K.cell, el.getAttribute('name'), el.innerText, el));
  });
  all('.o_field_widget[name]', el => add(K.field, el.getAttribute('name'), el.innerText || typed(el), el, tight(el)));
  all('.o_form_label, label[for]', el =>
    add(K.label, (el.getAttribute('for') || '').replace(/_\d+$/, ''), el.innerText, el));
  all('th[data-name]', el => add(K.column, el.dataset.name, el.innerText, el, column(el)));
  all('button, a.btn, .oe_stat_button', el => {
    if (el.closest('.o_statusbar_status, .modal-content, .o-mail-Chatter')) return;
    add(K.button, el.getAttribute('name'), el.innerText, el);
  });
  all('.o_notebook_headers .nav-link, .nav-tabs .nav-link', el =>
    add(K.tab, el.getAttribute('name'), el.innerText, el));
  // Any other short text (the totals over a list, a page's title), so a note can name it.
  const named = new Set(out.map(e => e.text));
  const report = !out.some(e => e.kind === K.field || e.kind === K.column);
  all(report ? 'h1, h2, h3, h4, strong, span, td, th, p, div' : '.o_action_manager *, .o_main_navbar *, .modal *', el => {
    if (el.children.length || (!report && el.closest('.o_data_row, .o-mail-Chatter'))) return;
    const t = (el.innerText || '').trim();
    if (t && t.length <= 60 && (report || !named.has(t))) add(K.text, '', t, el);
  });
  return JSON.stringify(out.slice(0, 500));
})()"""


def elements_js() -> str:
    """The page script mapping what is on the page, with the kind names Python reads."""
    kinds = json.dumps({k.value: k.value for k in KINDS}, separators=(",", ":"))
    return _ELEMENTS_JS.replace("__KINDS__", kinds)


# Shows the open tab's table with every column title in full, however wide that makes it;
# answers the width the window needs for it. The table is laid out by its contents instead
# of Odoo's own column widths, which cut titles short.
WIDEN_TABLE_JS = r"""(() => {
  const s = document.createElement('style');
  s.textContent = `
    .o_form_sheet, .o_form_sheet_bg { max-width: none !important; }
    .o_notebook .o_list_table { table-layout: auto !important; width: auto !important; min-width: 100% !important; }
    .o_notebook .o_list_table th { width: auto !important; max-width: none !important; white-space: nowrap !important; }
    .o_notebook .o_list_table th * { overflow: visible !important; text-overflow: clip !important; max-width: none !important; }
    .o_notebook .o_list_renderer { overflow: visible !important; }`;
  document.head.appendChild(s);
  const book = document.querySelector('.o_notebook');
  if (!book) return '0';
  const tables = [...book.querySelectorAll('.o_list_table')].filter(t => t.offsetParent);
  // Against the tabs' own box: what is between may have grown with the table already.
  const edge = book.getBoundingClientRect().right;
  const more = Math.max(0, ...tables.map(t => t.getBoundingClientRect().right - edge));
  return String(Math.ceil(innerWidth + (more > 0 ? more + 16 : 0)));
})()"""

# Shows a list's column titles in full: the table is laid out by its contents.
WHOLE_TITLES_JS = r"""(() => {
  const s = document.createElement('style');
  s.textContent = `
    .o_list_view .o_list_table { table-layout: auto !important; width: 100% !important; }
    .o_list_view .o_list_table th { width: auto !important; max-width: none !important; white-space: nowrap !important; }
    .o_list_view .o_list_table th * { overflow: visible !important; text-overflow: clip !important; max-width: none !important; }`;
  document.head.appendChild(s);
  return 'ok';
})()"""

# Brings what the notes are about on the picture: Settings, one long page of every app, is
# scrolled to it. Answers how far down the window the lowest of it is then.
_LOOK_AT_JS = r"""(async () => {
  const names = __NAMES__;
  const plain = (t) => (t || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1; };
  const labelsNow = () => [...document.querySelectorAll('label, .o_form_label, button, h2, .o_setting_box a')].filter(seen);
  const search = (labels) => names.map((name) =>
    [...document.querySelectorAll('.o_field_widget[name="' + CSS.escape(name) + '"], button[name="' + CSS.escape(name) + '"]')].find(seen) ||
    labels.find((e) => plain(e.innerText) === plain(name))).filter(Boolean);
  let found = search(labelsNow());
  // One app of the Settings is open at a time.
  if (!found.length)
    for (const app of document.querySelectorAll('.settings_tab .tab')) {
      app.click();
      for (let i = 0; i < 8 && !found.length; i++) {
        await new Promise((r) => setTimeout(r, 150));
        found = search(labelsNow());
      }
      if (found.length) break;
    }
  if (!found.length) return '0';
  const ends = () => found.map((e) => e.getBoundingClientRect());
  if (document.querySelector('.o_setting_container') && Math.max(...ends().map((r) => r.bottom)) > innerHeight) {
    const first = found.reduce((a, b) => a.getBoundingClientRect().top <= b.getBoundingClientRect().top ? a : b);
    const inView = () => { const { top } = first.getBoundingClientRect(); return top > 90 && top < innerHeight / 2; };
    // An app just opened goes back to its top a moment later.
    for (let still = 0, i = 0; still < 2 && i < 12; i++) {
      if (inView()) still++;
      else {
        still = 0;
        (first.closest('.o_setting_box') || first).scrollIntoView({ block: 'start', behavior: 'instant' });
        // The block's title stays above it.
        for (let e = first.parentElement; e; e = e.parentElement)
          if (e.scrollTop > 0) { e.scrollTop -= 90; break; }
      }
      await new Promise((r) => setTimeout(r, 250));
    }
  }
  return String(Math.ceil(Math.max(...ends().map((r) => r.bottom))));
})()"""


def look_at_js(names: Sequence[str]) -> str:
    return _LOOK_AT_JS.replace("__NAMES__", json.dumps(list(names), ensure_ascii=False))


# Where the form's tabs are, with what the open one shows: "[left, top, width]". A table
# takes the whole width; fields leave most of it empty.
TABS_BOX_JS = r"""(() => {
  const book = document.querySelector('.o_notebook');
  if (!book) return '';
  const r = book.getBoundingClientRect();
  const ends = [...book.querySelectorAll('.nav-link, .o_field_widget, .o_form_label')]
    .filter(e => e.offsetParent).map(e => e.getBoundingClientRect().right);
  const tables = [...book.querySelectorAll('.o_list_table')].filter(t => t.offsetParent)
    .map(t => t.getBoundingClientRect());
  const left = Math.min(r.left, ...tables.map(t => t.left));
  const right = Math.max(Math.min(r.right, Math.max(...ends) + 24), ...tables.map(t => t.right));
  return JSON.stringify([left, r.top, right - left]);
})()"""


def open_named_tab_js(label: str) -> str:
    """Script opening the form's tab with this label; answers "opened", or the labels
    there are."""
    return (
        f"(async () => {{ const label = {json.dumps(label, ensure_ascii=False)}.toLowerCase(); "
        "const tabs = [...document.querySelectorAll('.o_notebook .nav-link')]; "
        "const tab = tabs.find((t) => t.innerText.trim().toLowerCase() === label); "
        "if (!tab) return tabs.map((t) => t.innerText.trim()).join(', ') || 'none'; "
        "tab.click(); "
        "for (let i = 0; i < 40 && !tab.classList.contains('active'); i++) "
        "await new Promise((r) => setTimeout(r, 50)); "
        "return 'opened'; })()"
    )


def open_tab_js(want: Sequence[str]) -> str:
    """Script opening the notebook tab that shows most of the wanted fields; answers
    "opened" or "none". Several tabs can have a field of the same name (each document's
    "amount"), so all are counted; the open one stays when none shows more."""
    names = json.dumps(list(want), separators=(",", ":"), ensure_ascii=False)
    return (
        f"(async () => {{ const want = {names}; "
        "const on = (n) => document.querySelector('.o_field_widget[name=\"' + n + '\"], "
        "div[name=\"' + n + '\"], "
        "th[data-name=\"' + n + '\"]'); "
        "const shown = () => want.filter(on).length; "
        "let most = shown(); "
        "if (most === want.length) return 'none'; "
        "const tabs = [...document.querySelectorAll('.o_notebook .nav-link')]; "
        "const wait = (ms) => new Promise((r) => setTimeout(r, ms)); "
        "const open = async (t) => { t.click(); "
        "for (let i = 0; i < 40 && !t.classList.contains('active'); i++) await wait(50); "
        "await wait(250); }; "
        "const first = tabs.find((t) => t.classList.contains('active')); "
        "let best = first; "
        "for (const t of tabs) { if (t === first) continue; await open(t); "
        "if (shown() > most) { most = shown(); best = t; } } "
        "if (!best) return 'none'; await open(best); return 'opened'; })()"
    )
