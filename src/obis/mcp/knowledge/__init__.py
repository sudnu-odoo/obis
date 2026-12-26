"""What Odoo's source says, ready to search: one index file per Odoo version, holding the
labels people see (menus, settings, fields, buttons) and the code in small pieces."""

from .index import Hit, Index, Label, Search
from .store import ensure, in_memory

__all__ = ["Hit", "Index", "Label", "Search", "ensure", "in_memory"]
