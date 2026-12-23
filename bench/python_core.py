"""The workspace on the Rust app's dataset, measured like bench/rust-baseline: the
median of N runs after one warm-up run. Prints JSON; budgets from docs/BASELINE.md."""

import json
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path

from odoo_ai.core.search import search
from odoo_ai.core.workspace import Workspace

DATA = Path(__file__).parent / "data"
BUDGETS_MS = {
    "list_projects": 100,
    "read_big_transcript": 100,
    "search_all_sessions": 300,
    "load_scene": 150,
    "save_scene": 150,
}


def median_ms(runs: int, work: Callable[[], object]) -> float:
    work()
    timings = []
    for _ in range(runs):
        start = time.perf_counter()
        work()
        timings.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(timings), 3)


def main() -> None:
    ws = Workspace(DATA / "workspace")
    big = (DATA / "big_session_id.txt").read_text().strip()
    scene = ws.read_scene(big)
    measured = {
        "list_projects": median_ms(20, ws.list),
        "read_big_transcript": median_ms(20, lambda: ws.read_transcript(big)),
        "search_all_sessions": median_ms(10, lambda: search(ws, "delivery deadline", 50)),
        "load_scene": median_ms(20, lambda: json.loads(ws.read_scene(big))),
        "save_scene": median_ms(20, lambda: ws.write_scene(big, scene)),
    }
    over = [name for name, ms in measured.items() if ms > BUDGETS_MS[name]]
    print(json.dumps({"median_ms": measured, "budget_ms": BUDGETS_MS, "over": over}, indent=2))
    sys.exit(1 if over else 0)


if __name__ == "__main__":
    main()
