"""MCP server giving the assistant tools to edit one session's diagram
(`<session>/spec.excalidraw`). The assistant starts it per chat turn:
`obis-mcp --session-dir <folder> [--runtime-dir <folder>] [--no-demo-data]`."""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import mcp.types as mcp_types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from pydantic import BaseModel, ValidationError

from obis.core.fsutil import write_atomic
from obis.excalidraw import COLOR_NAMES, Color, OnImage, Placement, Point, Rect, Scene, Target
from obis.runtime.runtime import Runtime
from obis.spreadsheet import RfpGapChange

from . import anchors, compare, graph, look_up, plan, proto, rfp_gap, scenario, tools, views
from .customizations import Customizations
from .errors import ToolError, error_text
from .knowledge import Index, Search
from .odoo_session import OdooAccess, Page, Taken, latest_request, session_version
from .options import parse_args
from .proto_views import list_width
from .schema import tool_schema
from .shots import ClickFailed, Element, Prepare, Viewport, elements_from_json

NAME = "odoo-dev-specs"
VERSION = "0.1.0"
INSTRUCTIONS = (
    "Tools to build the spec diagram of the current session. Elements are referenced by the "
    "ids these tools return; call diagram_summary to see what is already there."
)
SCENE_FILE = "spec.excalidraw"
PLAN_FILE = "spec-plan.json"
"""The plan built last, as the assistant wrote it: `spec_change` corrects it."""

_NEW_FORM_HEIGHT = 1600
"""A new model's form is shown whole; the picture stops at its last field."""

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    description: str
    input: type[BaseModel]
    run: Callable[["DiagramServer", Any], Awaitable[str]]

    def listing(self) -> mcp_types.Tool:
        schema = (
            {"properties": {}, "type": "object"}
            if self.input is tools.Empty
            else tool_schema(self.input)
        )
        return mcp_types.Tool(name=self.name, description=self.description, input_schema=schema)


@dataclass(frozen=True, slots=True)
class _ShotKey:
    """What a plan's screenshot depends on."""

    version: str
    prototype: str
    page: Page


class DiagramServer(OdooAccess):
    def __init__(
        self,
        session_dir: Path,
        runtime: Runtime | None = None,
        demo_data: bool = True,
    ) -> None:
        self.session_dir = Path(session_dir)
        self.runtime = runtime
        """Local Odoo for screenshots; `None` when screenshots are not enabled."""
        self.demo_data = demo_data
        """Create screenshot databases with Odoo demo data (realistic records)."""
        self.lock = asyncio.Lock()
        """One edit at a time: each tool reads, changes and writes the whole file."""
        self.graphs = graph.Cache()
        """Parsed knowledge graphs: each is large and slow to read."""
        self.indexes: dict[str, Index] = {}
        self.customizations: Customizations | None = None
        self.look_ups = 0
        """Of the message being answered: each message starts its own server."""
        """The session database's own setup, read once per turn."""
        self.builds: tuple[str, int] = ("", 0)
        """The title of the last plan built and how many times in a row: from its second
        build, small issues are listed without asking for another build (each one
        re-takes every screenshot). Another plan starts again at one."""
        self.shots: dict[_ShotKey, plan.ShotData] = {}
        """Screens taken for the plans of this turn, to take only what changed."""
        self.shots_source: str | None = None

    async def call(
        self, name: str, arguments: Mapping[str, Any] | None
    ) -> mcp_types.CallToolResult:
        """Run tool `name`; a failure is the tool's answer, never the server's."""
        tool = TOOLS.get(name)
        try:
            if tool is None:
                raise ToolError(f"Unknown tool {name}.")
            params = tool.input.model_validate(dict(arguments or {}))
            return _reply(await tool.run(self, params), error=False)
        except ValidationError as e:
            return _reply(f"Invalid arguments for {name}: {e}", error=True)
        except Exception as e:
            return _reply(error_text(e), error=True)

    async def diagram_summary(self, _: tools.Empty) -> str:
        def summary() -> str:
            items = [e.to_json() for e in self.load().summary()]
            return json.dumps(items, indent=2, ensure_ascii=False)

        return await self.locked(summary)

    async def diagram_add_box(self, p: tools.AddBox) -> str:
        def change(scene: Scene) -> str:
            color = _color(p.color)
            if (p.width is None) != (p.height is None):
                raise ToolError("Give both width and height, or neither.")
            size = (p.width, p.height) if p.width is not None and p.height is not None else None
            element_id = scene.add_box(
                unescape(p.label), Placement(p.x, p.y), size, color, p.frame_id
            )
            w, h = scene.size_of(element_id) or (0.0, 0.0)
            return f"Added box {element_id} ({_num(w)}x{_num(h)}).{overlap_note(scene, element_id)}"

        return await self.edit(change)

    async def diagram_add_text(self, p: tools.AddText) -> str:
        def change(scene: Scene) -> str:
            color = _color(p.color)
            at = self._text_spot(scene, p)
            element_id = scene.add_text(unescape(p.text), at, p.font_size, color)
            spot = next(
                (f" at ({_num(e.x)}, {_num(e.y)})" for e in scene.summary() if e.id == element_id),
                "",
            )
            return f"Added text {element_id}{spot}.{overlap_note(scene, element_id)}"

        return await self.edit(change)

    def _text_spot(self, scene: Scene, p: tools.AddText) -> Placement:
        if p.image_id is None:
            self.anchor_spot(scene, None, p.anchor)
            return Placement(p.x, p.y)
        area = self.anchor_spot(scene, p.image_id, p.anchor)
        if area is not None:
            x, y = _beside(area, p.place or "below")
        elif p.x is not None and p.y is not None:
            x, y = p.x, p.y
        else:
            raise ToolError("Give an anchor, or x and y, with image_id.")
        return Placement(*scene.resolve(target(p.image_id, x, y)))

    async def diagram_add_pointer(self, p: tools.AddPointer) -> str:
        def change(scene: Scene) -> str:
            color = _color(p.color)
            area = self.anchor_spot(scene, p.image_id, p.anchor)
            if area is not None:
                x, y = area.x + area.w, area.y + area.h / 2.0
            elif p.x is not None and p.y is not None:
                x, y = p.x, p.y
            else:
                raise ToolError("Give an anchor (with image_id), or x and y.")
            element_id = scene.add_pointer(p.from_id, target(p.image_id, x, y), color)
            return f"Added pointer {element_id}."

        return await self.edit(change)

    async def diagram_add_highlight(self, p: tools.AddHighlight) -> str:
        def change(scene: Scene) -> str:
            color = _color(p.color)
            area = self.anchor_spot(scene, p.image_id, p.anchor)
            if area is not None:
                x, y, w, h = area.x - 4.0, area.y - 4.0, area.w + 8.0, area.h + 8.0
            elif None not in (p.x, p.y, p.width, p.height):
                x, y, w, h = p.x, p.y, p.width, p.height  # type: ignore[assignment]
            else:
                raise ToolError("Give an anchor (with image_id), or x, y, width and height.")
            element_id = scene.add_highlight(target(p.image_id, x, y), (w, h), color)
            return f"Added highlight {element_id}."

        return await self.edit(change)

    async def diagram_add_arrow(self, p: tools.AddArrow) -> str:
        def change(scene: Scene) -> str:
            label = unescape(p.label) if p.label is not None else None
            return f"Added arrow {scene.add_arrow(p.from_id, p.to_id, label)}."

        return await self.edit(change)

    async def diagram_add_frame(self, p: tools.AddFrame) -> str:
        def change(scene: Scene) -> str:
            element_id = scene.add_frame(unescape(p.name), Placement(p.x, p.y), (p.width, p.height))
            return f"Added frame {element_id}."

        return await self.edit(change)

    async def diagram_add_image(self, p: tools.AddImage) -> str:
        def change(scene: Scene) -> str:
            path = self.session_file(p.path)
            try:
                png = path.read_bytes()
            except OSError as e:
                raise ToolError(f"Could not read {p.path}.") from e
            element_id = scene.add_image(png, Placement(p.x, p.y), p.width)
            scene.set_source(element_id, p.path)
            return f"Added image {element_id}."

        return await self.edit(change)

    async def diagram_set_text(self, p: tools.SetText) -> str:
        def change(scene: Scene) -> str:
            scene.set_text(p.id, unescape(p.text))
            return f"Changed the text of {p.id}.{overlap_note(scene, p.id)}"

        return await self.edit(change)

    async def diagram_move(self, p: tools.MoveElement) -> str:
        def change(scene: Scene) -> str:
            scene.move_to(p.id, p.x, p.y)
            return f"Moved {p.id}.{overlap_note(scene, p.id)}"

        return await self.edit(change)

    async def diagram_delete(self, p: tools.DeleteElements) -> str:
        def change(scene: Scene) -> str:
            return f"Deleted {scene.delete(p.ids)} elements."

        return await self.edit(change)

    async def odoo_screenshots(self, p: tools.Screenshots) -> str:
        pages = [Page(s.page, s.name, s.width, s.height) for s in p.pages]
        shooting = await self.shoot(p.version, p.modules, pages, None)
        answer = (
            f"{shooting.source()}. Place each with diagram_add_image; point at what is on it "
            "with `anchor`.\n"
        )
        for failure in shooting.failures():
            answer += f"\nNo picture of {failure}\n"
        for taken in (t for t in shooting.taken if t.capture.failed is None):
            v = taken.shot.viewport
            answer += (
                f"\nscreenshots/{taken.stem}.png ({v.width}x{v.height}) of {taken.shot.page}:\n"
                f"{describe(taken.capture.map)}\n"
            )
            for problem in taken.capture.problems:
                answer += f"  Not shown: {problem}\n"
        return answer

    async def odoo_views(self, p: tools.OdooViews) -> str:
        if not p.models:
            raise ToolError("Give at least one model.")
        asked = p.version or session_version(self.session_dir) or "19.0"
        running, version, _ = await self.odoo(asked, p.modules)

        def read() -> str:
            rpc = views.Rpc.login(running.url(), running.database)
            return "\n\n".join(_views_of(rpc, m, version) for m in p.models)

        return await asyncio.to_thread(read)

    async def odoo_model(self, p: tools.OdooModel) -> str:
        return graph.model_text(await self.graph(p.version), p.model, p.fields)

    async def odoo_look_up(self, p: tools.LookUp) -> str:
        searches = [Search(s.words, tuple(s.modules)) for s in p.code]
        wanted = look_up.Wanted(p.screen_words, searches, p.uses[:3])
        versions = p.versions or [self.asked_version(None)]
        own = await asyncio.to_thread(self.customizations_text, wanted)
        budget = look_up.answer_budget(p.depth, len(versions)) - len(own)
        found = [look_up.version_text(v, await self.knowledge(v), wanted, budget) for v in versions]
        self.look_ups += 1
        step = look_up.next_step(p.depth, self.look_ups)
        shown = look_up.cut("\n\n".join(part for part in (own, *found) if part))
        return f"{shown}\n\n{step}"

    async def odoo_compare(self, p: tools.CompareVersions) -> str:
        old = (p.from_version, await self.graph(p.from_version))
        new = (p.to_version, await self.graph(p.to_version))
        changes = compare.compare_text(old, new, p.modules, p.models)
        if not p.modules:
            return changes
        before, after = [await self.knowledge(v) for v in (p.from_version, p.to_version)]
        return look_up.cut(f"{look_up.screen_changes(before, after, p.modules)}\n{changes}")

    async def odoo_where_used(self, p: tools.WhereUsed) -> str:
        return graph.uses_text(await self.graph(p.version), p.name, p.model)

    async def rfp_gap_read(self, p: tools.ReadRfpGap) -> str:
        return await self.locked(lambda: rfp_gap.read(self.session_dir, p.refs))

    async def rfp_gap_write(self, p: RfpGapChange) -> str:
        async with self.lock:
            return await rfp_gap.write(self.session_dir, p)

    async def spec_build(self, p: plan.SpecPlan) -> str:
        """Take every screen of the plan in one go, then lay the whole spec out."""
        written = p.model_dump_json(by_alias=True, exclude_defaults=True)
        await self.locked(lambda: write_atomic(self.session_dir / PLAN_FILE, written))
        try:
            return await self._build(p)
        except ToolError as e:
            raise ToolError(
                f"{error_text(e)}\nThe plan is kept: correct only what is wrong with spec_change."
            ) from e

    async def spec_change(self, p: plan.SpecChange) -> str:
        """Correct the plan built last and build it again."""

        def corrected() -> dict[str, Any]:
            try:
                kept = json.loads((self.session_dir / PLAN_FILE).read_text())
            except (OSError, ValueError) as e:
                raise ToolError("No plan was built in this session yet: use spec_build.") from e
            plan.apply_changes(kept, p.changes)
            return kept

        try:
            changed = plan.SpecPlan.model_validate(await self.locked(corrected))
        except ValidationError as e:
            raise ToolError(f"Nothing was changed, the plan would no longer be valid: {e}") from e
        return await self.spec_build(changed)

    async def _build(self, p: plan.SpecPlan) -> str:
        plan.heal(p)
        plan.auto_prototype(p)
        plan.validate(p)
        plan.hide_absent_buttons(p)
        plan.tell_new_models(p)
        shots, source = await self.shoot_plan(p)
        moved = plan.place_in_sight(p, shots)
        if moved:
            shots, source = await self.shoot_plan(p)

        # What was asked before was checked when its drawing was made.
        request = latest_request(self.session_dir) if self.builds[0] != p.title else ""

        def lay_out() -> plan.Report:
            scene = self.load()
            report = plan.build(scene, p, shots)
            report.warnings = [
                *shot_warnings(shots),
                *(w for w in report.warnings if not about_missed_click(w, shots)),
                *moved,
            ]
            report.warnings.extend(plan.contradictions(p, shots))
            drawn = [e.text for e in scene.summary() if e.text]
            report.warnings.extend(plan.forgotten(p, shots, drawn, request))
            write_atomic(self.scene_path(), scene.to_json())
            return report

        report = await self.locked(lay_out)
        title, count = self.builds
        self.builds = (p.title, count + 1 if title == p.title else 1)
        return build_answer(report, source, self.builds[1])

    async def shoot_plan(self, p: plan.SpecPlan) -> tuple[dict[str, plan.ShotData], str | None]:
        """Every screen of the plan, taken in one go with its prototype: the shots by
        screen name, and where they come from (`None` for a plan without screens). A
        screen that did not change since an earlier build is not taken again."""
        screens = plan.screens(p)
        if not screens:
            return {}, None
        prepare = None
        if p.prototype is not None and not p.prototype.is_empty():
            prepare = Prepare(setup=proto.setup_js(p.prototype), undo=proto.undo_js)
        kept = plan.values_so_far(p)
        pages = {s.name: _page_of(p, s, kept[s.name]) for s in screens}
        setup = prepare.setup if prepare is not None else ""
        keys = {name: _ShotKey(p.version, setup, page) for name, page in pages.items()}
        changed = [name for name, key in keys.items() if key not in self.shots]
        if changed:
            shooting = await self.shoot(p.version, p.modules, [pages[n] for n in changed], prepare)
            self.shots_source = shooting.source()
            for name, taken in zip(changed, shooting.taken, strict=True):
                if taken.capture.failed is None:
                    self.shots[keys[name]] = await asyncio.to_thread(_shot_data, taken)
            if failures := shooting.failures():
                raise ToolError(
                    f"No picture of {' '.join(failures)} The other pictures are kept: "
                    "correct only these screens."
                )
        return {name: self.shots[key] for name, key in keys.items()}, self.shots_source

    def anchor_spot(self, scene: Scene, image: str | None, anchor: str | None) -> Rect | None:
        """Where a tool's `anchor` is on its `image_id` screenshot; `None` without an
        anchor."""
        if anchor is None:
            return None
        if image is None:
            raise ToolError("Give image_id with anchor.")
        return self.anchor_area(scene, image, anchor)

    def anchor_area(self, scene: Scene, image: str, anchor: str) -> Rect:
        """Where `anchor` is on the screenshot shown by `image`, from the map saved with
        it."""
        source = scene.source_of(image)
        if source is None:
            raise ToolError(f"Element {image} is not a screenshot placed with diagram_add_image.")
        try:
            map_path = self.session_file(source.replace(".png", ".json"))
        except ToolError as e:
            raise ToolError(
                f"There is no map of what is on {source}: take it with odoo_screenshots."
            ) from e
        raw = map_path.read_text()
        try:
            shot_map = elements_from_json(raw)
        except (ValueError, KeyError, TypeError) as e:
            raise ToolError("The screenshot's map is unreadable.") from e
        return anchors.locate(shot_map, anchors.parse_anchor(anchor))

    def scene_path(self) -> Path:
        return self.session_dir / SCENE_FILE

    def load(self) -> Scene:
        try:
            raw = self.scene_path().read_text()
        except OSError as e:
            raise ToolError("The session has no diagram file.") from e
        return Scene.parse(raw)

    async def edit(self, change: Callable[[Scene], str]) -> str:
        """Load, change and save the diagram as one step; nothing is written when the
        change fails."""

        def work() -> str:
            scene = self.load()
            message = change(scene)
            write_atomic(self.scene_path(), scene.to_json())
            return message

        return await self.locked(work)

    async def locked(self, work: Callable[[], T]) -> T:
        """Run `work` on the diagram file alone (one tool at a time), off the event loop:
        reading, laying out and writing a diagram is slow file and CPU work."""
        async with self.lock:
            return await asyncio.to_thread(work)

    def session_file(self, relative: str) -> Path:
        """A file inside the session folder; anything else is refused."""
        if Path(relative).is_absolute():
            raise ToolError("Use a path inside the session folder, like screenshots/x.png.")
        try:
            root = self.session_dir.resolve(strict=True)
        except OSError as e:
            raise ToolError("The session folder is missing.") from e
        try:
            path = (root / relative).resolve(strict=True)
        except OSError as e:
            raise ToolError(f"{relative} does not exist.") from e
        if not path.is_relative_to(root):
            raise ToolError("Only files inside the session folder can be used.")
        return path


PRINTED_WIDTH = 1000
"""A printed document in pixels: wider, its lines are longer than on paper."""


def _page_of(p: plan.SpecPlan, screen: plan.Screen, kept: Mapping[str, str]) -> Page:
    return Page(
        page=screen.page,
        name=screen.name,
        width=screen.width or _width_of(p, screen),
        height=screen.height or (_NEW_FORM_HEIGHT if screen.page.startswith("model:") else None),
        scenario=scenario.for_screen(screen, plan.example_values(screen), kept),
        hide_chatter=not plan.needs_chatter(p, screen),
        want=tuple(plan.wanted_fields(screen)),
        look_at=tuple(plan.noted_names(screen)),
        tab=screen.tab,
        model=screen.model,
    )


def _width_of(p: plan.SpecPlan, screen: plan.Screen) -> int | None:
    """A new model's list with many columns needs more than the usual window."""
    if screen.page.startswith("/report/"):
        return PRINTED_WIDTH
    model = screen.page.removeprefix("model:")
    if p.prototype is None or all(m.model != model for m in p.prototype.models):
        return None
    return max(list_width(p.prototype, model), Viewport().width)


def _shot_data(taken: Taken) -> plan.ShotData:
    try:
        png = taken.shot.out.read_bytes()
    except OSError as e:
        raise ToolError("The screenshot was not saved.") from e
    return plan.ShotData(
        path=f"screenshots/{taken.stem}.png",
        png=png,
        map=taken.capture.map,
        problems=taken.capture.problems,
    )


def _views_of(rpc: views.Rpc, model: str, version: str) -> str:
    try:
        return views.read(rpc, model, version)
    except Exception as e:
        return f"{model}: could not read its views ({error_text(e)})."


def _beside(area: Rect, place: str) -> tuple[float, float]:
    match place:
        case "below":
            return area.x, area.y + area.h + 8.0
        case "right":
            return area.x + area.w + 12.0, area.y
        case "above":
            return area.x, area.y - 30.0
    raise ToolError(f'place must be below, right or above, not "{place}".')


BLANK_EXAMPLE = "Example record: no "
"""How the prototype's setup script starts telling that a value was not found."""


def shot_warnings(shots: dict[str, plan.ShotData]) -> list[str]:
    """What the pictures could not show, each problem once."""
    return list(dict.fromkeys(str(problem) for shot in shots.values() for problem in shot.problems))


def about_missed_click(warning: str, shots: dict[str, plan.ShotData]) -> bool:
    """Whether the note finds nothing only because its screen was never reached: the click
    is what to correct, and a list of what the wrong page shows hides that."""
    return any(
        warning.startswith(f"{name}: Nothing called")
        and any(isinstance(problem, ClickFailed) for problem in shot.problems)
        for name, shot in shots.items()
    )


def build_answer(report: plan.Report, source: str | None, builds: int) -> str:
    """The answer to spec_build. From the second build of the same plan, warnings are
    listed as done; before, they are to fix. A blank value in an example record is never
    worth taking every screen again."""
    answer = f"Built the spec: {report.elements} elements."
    if source is not None:
        answer += f" Screens from {source}."
    if not report.warnings:
        return answer + " Nothing overlaps and every note found its target."
    if builds >= 2 or all(w.startswith(BLANK_EXAMPLE) for w in report.warnings):
        answer += (
            "\nDone: no need to build again. Small things left, for your answer to mention if "
            "they matter:\n"
        )
    else:
        answer += "\nFix these in one spec_change call (only what changes, never the whole plan):\n"
    return answer + "".join(f"- {w}\n" for w in report.warnings)


def describe(shot_map: Sequence[Element]) -> str:
    """One line per thing on a screenshot, ready to be used as an anchor."""
    if not shot_map:
        return "  (nothing recognised: use pixel positions)"
    lines = []
    for e in shot_map[:120]:
        text = f' "{e.text}"' if e.name and e.text else ""
        lines.append(
            f"  {e.anchor_text()}{text} at {_num(e.x)},{_num(e.y)} {_num(e.w)}x{_num(e.h)}"
        )
    return "\n".join(lines)


def overlap_note(scene: Scene, element_id: str) -> str:
    """Tells the assistant right away when what it placed covers other text or boxes, so
    it fixes the layout itself (e.g. with diagram_move) instead of leaving it."""
    others = scene.overlapping(element_id)
    if not others:
        return ""
    return f" Warning: it overlaps {', '.join(others)}; move one of them so both stay readable."


def target(image: str | None, x: float, y: float) -> Target:
    """A spot given in a screenshot's own pixels, or on the canvas."""
    return OnImage(image, x, y) if image is not None else Point(x, y)


def _color(name: str | None) -> Color | None:
    if name is None:
        return None
    color = Color.parse(name)
    if color is None:
        raise ToolError(f'Unknown colour "{name}". Use one of: {", ".join(COLOR_NAMES)}.')
    return color


def unescape(text: str) -> str:
    """The assistant sometimes writes a backslash followed by "n" where it means a line
    break."""
    return text.replace("\\n", "\n")


def _num(value: float) -> str:
    """A number as Rust prints an f64: no ".0" on whole numbers."""
    if value == int(value) and abs(value) < 1e16:
        return str(int(value))
    return repr(value)


def _reply(text: str, error: bool) -> mcp_types.CallToolResult:
    return mcp_types.CallToolResult(
        content=[mcp_types.TextContent(type="text", text=text)], is_error=error
    )


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool("diagram_add_arrow", tools.ADD_ARROW, tools.AddArrow, DiagramServer.diagram_add_arrow),
        Tool("diagram_add_box", tools.ADD_BOX, tools.AddBox, DiagramServer.diagram_add_box),
        Tool("diagram_add_frame", tools.ADD_FRAME, tools.AddFrame, DiagramServer.diagram_add_frame),
        Tool(
            "diagram_add_highlight",
            tools.ADD_HIGHLIGHT,
            tools.AddHighlight,
            DiagramServer.diagram_add_highlight,
        ),
        Tool("diagram_add_image", tools.ADD_IMAGE, tools.AddImage, DiagramServer.diagram_add_image),
        Tool(
            "diagram_add_pointer",
            tools.ADD_POINTER,
            tools.AddPointer,
            DiagramServer.diagram_add_pointer,
        ),
        Tool("diagram_add_text", tools.ADD_TEXT, tools.AddText, DiagramServer.diagram_add_text),
        Tool("diagram_delete", tools.DELETE, tools.DeleteElements, DiagramServer.diagram_delete),
        Tool("diagram_move", tools.MOVE, tools.MoveElement, DiagramServer.diagram_move),
        Tool("diagram_set_text", tools.SET_TEXT, tools.SetText, DiagramServer.diagram_set_text),
        Tool("diagram_summary", tools.SUMMARY, tools.Empty, DiagramServer.diagram_summary),
        Tool("odoo_compare", tools.COMPARE, tools.CompareVersions, DiagramServer.odoo_compare),
        Tool("odoo_look_up", tools.LOOK_UP, tools.LookUp, DiagramServer.odoo_look_up),
        Tool("odoo_model", tools.MODEL, tools.OdooModel, DiagramServer.odoo_model),
        Tool(
            "odoo_screenshots", tools.SCREENSHOTS, tools.Screenshots, DiagramServer.odoo_screenshots
        ),
        Tool("odoo_views", tools.VIEWS, tools.OdooViews, DiagramServer.odoo_views),
        Tool("odoo_where_used", tools.WHERE_USED, tools.WhereUsed, DiagramServer.odoo_where_used),
        Tool("rfp_gap_read", tools.RFP_GAP_READ, tools.ReadRfpGap, DiagramServer.rfp_gap_read),
        Tool("rfp_gap_write", tools.RFP_GAP_WRITE, RfpGapChange, DiagramServer.rfp_gap_write),
        Tool("spec_build", tools.SPEC_BUILD, plan.SpecBuildParams, DiagramServer.spec_build),
        Tool("spec_change", tools.SPEC_CHANGE, plan.SpecChange, DiagramServer.spec_change),
    )
}


def mcp_server(diagram: DiagramServer) -> Server:
    """The MCP server answering for `diagram`."""

    async def list_tools(_ctx: Any, _params: Any) -> mcp_types.ListToolsResult:
        return mcp_types.ListToolsResult(tools=[t.listing() for t in TOOLS.values()])

    async def call_tool(
        _ctx: Any, params: mcp_types.CallToolRequestParams
    ) -> mcp_types.CallToolResult:
        return await diagram.call(params.name, params.arguments)

    return Server(
        NAME,
        version=VERSION,
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


async def serve(diagram: DiagramServer) -> None:
    server = mcp_server(diagram)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main() -> None:
    try:
        options = parse_args(sys.argv[1:])
    except ToolError as e:
        sys.exit(str(e))
    runtime = None
    if options.runtime_dir is not None:
        runtime = Runtime(options.runtime_dir)
    asyncio.run(serve(DiagramServer(options.session_dir, runtime, options.demo_data)))
