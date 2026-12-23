"""Reading 10,000 lines of recorded Claude Code output (budget: 300 ms, docs/BASELINE.md)."""

import statistics
import time
from pathlib import Path

from odoo_ai.core.claude import parse_line

DATA = Path(__file__).parent / "data" / "claude_stream.jsonl"
RUNS = 20
BUDGET_MS = 300


def parse_all(lines: list[str]) -> int:
    return sum(len(parse_line(line)) for line in lines)


def main() -> None:
    lines = DATA.read_text().splitlines()
    timings = []
    for _ in range(RUNS):
        start = time.perf_counter()
        parse_all(lines)
        timings.append((time.perf_counter() - start) * 1000)
    median = statistics.median(timings)
    verdict = "within" if median <= BUDGET_MS else "OVER"
    print(f"parse {len(lines)} lines of Claude output: {median:.1f} ms ({verdict} {BUDGET_MS} ms)")


if __name__ == "__main__":
    main()
