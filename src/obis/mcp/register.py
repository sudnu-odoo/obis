# ruff: noqa: E501
"""The cash register's own pages (/pos/ui/<id>): a register must be open and a cashier
logged in before its products are seen. The pictures get it ready and close it again."""

import json
import re
from collections.abc import Iterable

from .page_scripts import RPC_JS

_PAGE = re.compile(r"^/pos/(?:ui|web)(?:/|\?config_id=)(\d+)")


def register_of(page: str) -> int | None:
    """The register a page belongs to."""
    found = _PAGE.match(page)
    return int(found.group(1)) if found else None


def shows_login(page: str) -> bool:
    """Whether the page asked for is the register's first one, before it is opened."""
    return register_of(page) is not None and page.partition("?")[0].rstrip("/").endswith("/login")


def to_open(pages: Iterable[str]) -> list[int]:
    """The registers these pages need open."""
    asked = (register_of(page) for page in pages if not shows_login(page))
    return sorted({register for register in asked if register is not None})


def open_script(registers: list[int]) -> str:
    """Script opening the registers that are closed; answers the sessions it opened, for
    `close_script`, as a JSON list."""
    return _OPEN_JS.replace("__RPC__", RPC_JS).replace("__REGISTERS__", json.dumps(registers))


def close_script(opened: str) -> str:
    """Script closing the sessions `open_script` answered."""
    try:
        sessions = [int(one) for one in json.loads(opened)]
    except (ValueError, TypeError):
        sessions = []
    return _CLOSE_JS.replace("__RPC__", RPC_JS).replace("__SESSIONS__", json.dumps(sessions))


_OPEN_JS = r"""(async () => { __RPC__
  const opened = [];
  for (const id of __REGISTERS__) try {
    const now = async () => (await rpc('pos.session', 'search_read', [[['config_id', '=', id], ['state', '!=', 'closed']]], { fields: ['state'], limit: 1 }))[0];
    let session = await now();
    if (!session) { await rpc('pos.config', 'open_ui', [[id]]); session = await now(); }
    if (!session) await rpc('pos.session', 'create', [[{ config_id: id }]]);
    session = await now();
    if (session.state === 'opened') continue;
    // The name of this step changed over the versions.
    for (const method of ['set_opening_control', 'set_cashbox_pos'])
      try { await rpc('pos.session', method, [[session.id], 0, '']); break; } catch (e) {}
    opened.push(session.id);
  } catch (e) { /* the page then shows why the register cannot be opened */ }
  return JSON.stringify(opened);
})()"""

_CLOSE_JS = r"""(async () => { __RPC__
  for (const id of __SESSIONS__) try { await rpc('pos.session', 'action_pos_session_closing_control', [[id]]); } catch (e) {}
  return 'ok';
})()"""

# On the first page of an open register: go in, as the first cashier when it asks which.
ENTER_JS = r"""(async () => {
  const wait = async (seen) => { for (let i = 0; i < 40 && !seen(); i++) await new Promise((r) => setTimeout(r, 100)); return seen(); };
  const first = () => document.querySelector('.open-register-btn, .screen-login button, .login-overlay button');
  if (!first()) return 'none';
  first().click();
  await wait(() => !first() || document.querySelector('.modal'));
  // A register that could not be opened beforehand asks for its opening cash.
  await wait(() => document.querySelector('.modal .btn-primary'));
  const opening = document.querySelector('.modal textarea, .modal .cash-input') && document.querySelector('.modal .btn-primary');
  if (opening) { opening.click(); await wait(() => !document.querySelector('.modal')); return 'ok'; }
  const cashier = document.querySelector('.modal .selection-item, .modal .list-group-item, .modal .modal-body button');
  if (cashier) { cashier.click(); await wait(() => !document.querySelector('.modal')); }
  return 'ok';
})()"""
