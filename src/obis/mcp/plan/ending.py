"""The parts of a spec without screenshots: its title and big picture on top, access
rights and test cases at the end."""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from obis.excalidraw import Color, Rect, measure, wrap

from .geometry import Point
from .schema import AccessRule, FlowStep, SpecPlan
from .style import BODY, HEAD_COLOR, HEADING, LABEL, LINE_GAP, SECTION_GAP, TITLE, at

if TYPE_CHECKING:
    from .layout import Builder

_STEP_WIDTH = 330.0
_STEP_GAP = 90.0
_CELL_PADDING = 16.0
_COLUMNS = (240.0, 560.0, 560.0)
_TEST_WIDTH = 1100.0


class EndingBlocks:
    """The part of the layout `Builder` that draws them."""

    def opening(self: "Builder", plan: SpecPlan) -> float:
        """Title, need, context and flow; returns the y where the columns start."""
        y = self.text(plan.title, 0.0, 0.0, TITLE, HEAD_COLOR) + LINE_GAP
        y = self.text(plan.need, 0.0, y, LABEL, None) + LINE_GAP
        if plan.context:
            lines = [f"- {line}" for line in plan.context]
            y = self.text("\n".join(lines), 0.0, y, BODY, None) + LINE_GAP
        if plan.flow:
            y = self._flow(plan.flow, y + 30.0)
        return y + SECTION_GAP / 2.0

    def _flow(self: "Builder", steps: Sequence[FlowStep], y: float) -> float:
        """The documents in a row, an arrow from each to the next."""
        texts = [_step_text(step) for step in steps]
        height = max(measure(t, BODY)[1] for t in texts) + LABEL * 1.25 + 60.0
        boxes = []
        for n, (step, text) in enumerate(zip(steps, texts, strict=True)):
            color = self.next_color()
            x = n * (_STEP_WIDTH + _STEP_GAP)
            box = self.scene.add_mark(Rect(x, y, _STEP_WIDTH, height), color, True)
            title = wrap(f"{n + 1}. {step.title}", _STEP_WIDTH - 2 * _CELL_PADDING, LABEL)
            self.made.append(box)
            below = self.text(title, x + _CELL_PADDING, y + _CELL_PADDING, LABEL, color)
            if text:
                self.text(text, x + _CELL_PADDING, below + 10.0, BODY, None)
            if boxes:
                middle = y + height / 2.0
                path = [(x - _STEP_GAP + 6.0, middle), (x - 6.0, middle)]
                self.made.append(self.scene.add_connector(boxes[-1], path, box, Color.GRAY))
            boxes.append(box)
        return y + height

    def ending(self: "Builder", plan: SpecPlan, corner: Point) -> None:
        x, y = corner
        if plan.access:
            y = self._access(plan.access, x, y) + SECTION_GAP
        if plan.tests:
            y = self.text("Test cases", x, y, HEADING, HEAD_COLOR) + LINE_GAP
            for n, test in enumerate(plan.tests, start=1):
                line = wrap(f"[ ] {n}. {test.strip()}", _TEST_WIDTH, BODY)
                y = self.text(line, x, y, BODY, None) + 8.0

    def _access(self: "Builder", rules: Sequence[AccessRule], x: float, y: float) -> float:
        """A table: who, what they can do, what they cannot."""
        y = self.text("Access rights", x, y, HEADING, HEAD_COLOR) + LINE_GAP
        y = self._row(("Role", "Can", "Cannot"), (x, y), (None, Color.GREEN, Color.RED))
        for rule in rules:
            cells = (rule.role, _listed(rule.can), _listed(rule.cannot))
            y = self._row(cells, (x, y), (HEAD_COLOR, None, None))
        return y

    def _row(
        self: "Builder",
        cells: tuple[str, str, str],
        corner: Point,
        colors: tuple[Color | None, Color | None, Color | None],
    ) -> float:
        x, y = corner
        wrapped = [
            wrap(c, w - 2 * _CELL_PADDING, BODY) for c, w in zip(cells, _COLUMNS, strict=True)
        ]
        height = max(measure(t, BODY)[1] for t in wrapped) + 2 * _CELL_PADDING
        for text, width, color in zip(wrapped, _COLUMNS, colors, strict=True):
            self.made.append(self.scene.add_mark(Rect(x, y, width, height), Color.GRAY, True))
            if text:
                spot = at(x + _CELL_PADDING, y + _CELL_PADDING)
                self.made.append(self.scene.add_text(text, spot, BODY, color))
            x += width
        return y + height


def _step_text(step: FlowStep) -> str:
    return wrap(_listed(step.lines), _STEP_WIDTH - 2 * _CELL_PADDING, BODY)


def _listed(lines: Sequence[str]) -> str:
    return "\n".join(f"- {line}" for line in lines)
