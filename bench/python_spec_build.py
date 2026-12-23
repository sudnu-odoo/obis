"""The spec builder and the drawing's load and save on the dataset of
bench/rust-baseline, measured like it: the median of N runs after one warm-up run.
Prints JSON; budgets from docs/BASELINE.md."""

import json
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path

from odoo_ai.core.workspace import Workspace
from odoo_ai.excalidraw import Scene
from odoo_ai.mcp.plan import ShotData, SpecPlan, build
from odoo_ai.mcp.shots import Element, Kind

DATA = Path(__file__).parent / "data"
BUDGETS_MS = {"spec_build_layout": 2000, "load_scene": 150, "save_scene": 150}
EMPTY = (
    '{"type":"excalidraw","version":2,"source":"x","elements":[],'
    '"appState":{"viewBackgroundColor":"#ffffff"},"files":{}}'
)
SECTIONS = 12
SCREENSHOT_BYTES = 300_000
PROJECTS, SESSIONS_PER_PROJECT = 30, 20
ENTRIES_PER_SESSION, BIG_SESSION_ENTRIES = 120, 3000
MULTIPLIER, INCREMENT, MASK = 6_364_136_223_846_793_005, 1, (1 << 64) - 1


class Rng:
    """The baseline's generator, so the screenshots hold the very same bytes."""

    def __init__(self, seed: int) -> None:
        self.state = seed

    def next(self) -> int:
        self.state = (self.state * MULTIPLIER + INCREMENT) & MASK
        return self.state >> 33

    def skip(self, count: int) -> None:
        """Advance as `count` calls to `next` would (an affine map, squared)."""
        mul, add = MULTIPLIER, INCREMENT
        while count:
            if count & 1:
                self.state = (self.state * mul + add) & MASK
            mul, add = (mul * mul) & MASK, (add * mul + add) & MASK
            count >>= 1


def dataset_calls() -> int:
    """How many numbers the baseline drew for the workspace before the screenshots."""

    def entries(n: int) -> int:
        return sum(25 if i % 4 == 0 else 0 if i % 4 == 1 else 120 for i in range(n))

    sessions = PROJECTS * SESSIONS_PER_PROJECT
    return (
        sessions * 4 + (sessions - 1) * entries(ENTRIES_PER_SESSION) + entries(BIG_SESSION_ENTRIES)
    )


def png(width: int, height: int, rng: Rng) -> bytes:
    head = bytearray(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR")
    head += width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 6, 0, 0, 0])
    head += bytes(rng.next() & 0xFF for _ in range(SCREENSHOT_BYTES - len(head)))
    return bytes(head)


def el(kind: str, name: str, text: str, *box: float) -> Element:
    x, y, w, h = box
    return Element(Kind(kind), name, text, x, y, w, h)


def shot(name: str, rng: Rng) -> ShotData:
    return ShotData(
        path=f"screenshots/{name}.png",
        png=png(1440, 900, rng),
        map=[
            el("label", "validity_date", "Expiration", 100.0, 300.0, 120.0, 24.0),
            el("field", "validity_date", "12/31/2026", 300.0, 300.0, 200.0, 24.0),
            el("button", "action_confirm", "Confirm", 40.0, 120.0, 90.0, 30.0),
            el("label", "x_deadline", "Deadline", 100.0, 340.0, 140.0, 24.0),
            el("field", "x_deadline", "12/20/2026", 300.0, 340.0, 200.0, 24.0),
        ],
    )


def median_ms(runs: int, work: Callable[[], object]) -> float:
    work()
    timings = []
    for _ in range(runs):
        start = time.perf_counter()
        work()
        timings.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(timings), 3)


def main() -> None:
    plan = SpecPlan.model_validate_json((DATA / "plan.json").read_text())
    rng = Rng(42)
    rng.skip(dataset_calls())
    names = [n for i in range(SECTIONS) for n in (f"today{i}", f"expected{i}")]
    shots = {n: shot(n, rng) for n in names}
    ws = Workspace(DATA / "workspace")
    big = (DATA / "big_session_id.txt").read_text().strip()
    saved = ws.read_scene(big)
    measured = {
        "spec_build_layout": median_ms(20, lambda: build(Scene.parse(EMPTY), plan, shots)),
        "load_scene": median_ms(20, lambda: Scene.parse(ws.read_scene(big))),
        "save_scene": median_ms(20, lambda: ws.write_scene(big, saved)),
        "scene_to_json": median_ms(20, Scene.parse(saved).to_json),
    }
    over = [name for name, ms in measured.items() if ms > BUDGETS_MS.get(name, float("inf"))]
    print(json.dumps({"median_ms": measured, "budget_ms": BUDGETS_MS, "over": over}, indent=2))
    sys.exit(1 if over else 0)


if __name__ == "__main__":
    main()
