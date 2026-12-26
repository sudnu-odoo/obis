"""Looking up what Odoo's source says, one index file per Odoo version.

Reading the source: `files` (which files), `pieces` (code cut into methods, fields, views),
`labels` and `places` (what people see on the screens, and where).
Keeping it: `index` (the search), `store` (the file beside each version's source).
Answering: `look_up` (the answer to one look-up, within what an AI reads at once).
"""

from .index import Hit, Index, Label, Search
from .look_up import Wanted, answer, cut
from .store import ensure, in_memory

__all__ = ["Hit", "Index", "Label", "Search", "Wanted", "answer", "cut", "ensure", "in_memory"]
