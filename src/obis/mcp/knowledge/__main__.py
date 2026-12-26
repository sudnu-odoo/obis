"""Makes the index of one Odoo version.

usage: python -m obis.mcp.knowledge OUT.db SOURCE_DIR [SOURCE_DIR ...]
"""

import os
import sys
from pathlib import Path

from .files import source_files
from .index import Index


def main() -> None:
    out, roots = Path(sys.argv[1]), [Path(root) for root in sys.argv[2:]]
    # Made aside, then put in place: a chat may be reading the previous one.
    part = out.with_name(f"{out.name}.{os.getpid()}.part")
    part.unlink(missing_ok=True)
    try:
        Index.build(source_files(roots), part).close()
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)


main()
