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

# Submits Odoo's login form as admin when the page shows one; returns whether it did.
LOGIN_JS = (
    "(() => { const login = document.querySelector('input[name=login]'); "
    "if (!login || !login.form) return false; login.value = 'admin'; "
    "login.form.querySelector('input[name=password]').value = 'admin'; "
    "login.form.submit(); return true; })()"
)

# True once an Odoo view is drawn and nothing is loading any more. A report page
# (/report/html/...) has no web client around it: it is ready once loaded.
READY_JS = (
    "(location.pathname.startsWith('/report/') ? document.readyState === 'complete' "
    ": !!document.querySelector('.o_action_manager > *, .o_home_menu')) "
    "&& !document.querySelector('.o_loading_indicator, .o_blockUI, .o_loading')"
)

# Hides a form's chatter: the sheet then takes the whole width.
HIDE_CHATTER_JS = (
    "(() => { const s = document.createElement('style'); "
    "s.textContent = '.o-mail-Form-chatter, .o-mail-ChatterContainer { display: none !important; }'; "
    "document.head.appendChild(s); return 'ok'; })()"
)

# Visible fields, labels, buttons, list columns and tabs with their boxes; on pages without
# any (reports), short visible texts instead. Returned as a JSON string.
_ELEMENTS_JS = r"""(() => {
  const K = __KINDS__;
  const out = [], seen = new Set();
  const add = (kind, name, text, el) => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.bottom <= 0 || r.right <= 0 ||
        r.top >= innerHeight || r.left >= innerWidth) return;
    const st = getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none' || st.opacity === '0') return;
    const t = (text || '').replace(/\s+/g, ' ').trim().slice(0, 60);
    const key = [kind, name, t, Math.round(r.x), Math.round(r.y)].join('|');
    if (seen.has(key)) return;
    seen.add(key);
    out.push({ kind, name: name || '', text: t, x: Math.round(r.x), y: Math.round(r.y),
               w: Math.round(r.width), h: Math.round(r.height) });
  };
  const all = (sel, f) => document.querySelectorAll(sel).forEach(f);
  // An open pop-up comes first: what is behind it is not what the reader sees.
  const dialog = document.querySelector('.modal.show .modal-content, .o_dialog .modal-content');
  if (dialog) {
    add(K.dialog, 'dialog', (dialog.querySelector('.modal-title') || {}).innerText, dialog);
    dialog.querySelectorAll('button, a.btn').forEach(el =>
      add(K.dialog, el.getAttribute('name') || '', el.innerText, el));
  }
  // The status bar, and each of its steps: "statusbar", "status:ready".
  all('.o_statusbar_status', el => add(K.statusbar, 'statusbar', el.innerText, el));
  all('.o_statusbar_status button, .o_statusbar_status .o_arrow_button', el =>
    add(K.status, el.getAttribute('data-value') || (el.innerText || '').trim().toLowerCase(), el.innerText, el));
  all('.o-mail-Activity', el => add(K.activity, '', el.innerText, el));
  all('.o-mail-Message', el => add(K.message, '', (el.querySelector('.o-mail-Message-body') || el).innerText, el));
  // List cells of the first rows, by their field: "cell:product_id".
  document.querySelectorAll('.o_data_row').forEach((row, i) => {
    if (i < 3) row.querySelectorAll('td[name]').forEach(el => add(K.cell, el.getAttribute('name'), el.innerText, el));
  });
  all('.o_field_widget[name]', el => add(K.field, el.getAttribute('name'), el.innerText, el));
  all('.o_form_label, label[for]', el =>
    add(K.label, (el.getAttribute('for') || '').replace(/_\d+$/, ''), el.innerText, el));
  all('th[data-name]', el => add(K.column, el.dataset.name, el.innerText, el));
  all('button, a.btn, .oe_stat_button', el => {
    if (el.closest('.o_statusbar_status, .modal-content, .o-mail-Chatter')) return;
    add(K.button, el.getAttribute('name'), el.innerText, el);
  });
  all('.o_notebook_headers .nav-link, .nav-tabs .nav-link', el =>
    add(K.tab, el.getAttribute('name'), el.innerText, el));
  if (!out.some(e => e.kind === K.field || e.kind === K.column)) {
    all('h1, h2, h3, h4, strong, span, td, th, p, div', el => {
      if (el.children.length) return;
      const t = (el.innerText || '').trim();
      if (t && t.length <= 60) add(K.text, '', t, el);
    });
  }
  return JSON.stringify(out.slice(0, 300));
})()"""


def elements_js() -> str:
    """The page script mapping what is on the page, with the kind names Python reads."""
    kinds = json.dumps({k.value: k.value for k in KINDS}, separators=(",", ":"))
    return _ELEMENTS_JS.replace("__KINDS__", kinds)


def open_tab_js(want: Sequence[str]) -> str:
    """Script opening the first notebook tab that shows a wanted field missing from the open
    one; answers "opened" or "none". Tabs are tried in order, and left on the first one that
    has it (or back on the first tab when none does)."""
    names = json.dumps(list(want), separators=(",", ":"), ensure_ascii=False)
    return (
        f"(async () => {{ const want = {names}; "
        "const on = (n) => document.querySelector('.o_field_widget[name=\"' + n + '\"], "
        "div[name=\"' + n + '\"]'); "
        "const missing = want.filter((n) => !on(n)); "
        "if (!missing.length) return 'none'; "
        "const there = () => missing.some(on); "
        "const tabs = [...document.querySelectorAll('.o_notebook .nav-link')]; "
        "const first = tabs.find((t) => t.classList.contains('active')); "
        "for (const t of tabs) { t.click(); await new Promise((r) => setTimeout(r, 250)); "
        "if (there()) return 'opened'; } "
        "if (first) first.click(); return 'none'; })()"
    )
