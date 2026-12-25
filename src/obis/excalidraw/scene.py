"""Reading and editing `.excalidraw` documents, for the assistant's diagram tools.

Elements are kept as JSON so fields this module does not know survive untouched. Every
change bumps the element's `version`, and deletions only set `isDeleted`, so the UI can
merge the assistant's edits with the user's by version.
"""

import base64
import binascii
import json
import math
import random
import time
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from . import text
from .color import Color
from .errors import DiagramError
from .geometry import OnImage, Placement, Point, Rect, Target
from .png import png_size

Element = dict[str, Any]
Path = Sequence[tuple[float, float]]

# Space left between an automatically placed element and the content above it.
GAP = 40.0
MIN_BOX = (160.0, 80.0)
MAX_BOX_WIDTH = 400.0
BOX_PADDING = 20.0
# Least space above and below a label before its box must grow (Excalidraw's own value).
LABEL_PADDING_Y = 5.0
MAX_IMAGE_WIDTH = 800.0
# Space between an arrow end and the element it is attached to.
ARROW_GAP = 8.0
INK = "#1e1e1e"
NOTE_GAP = 12.0
# How long a deleted element is kept, so that an open window learns it is gone.
TOMBSTONE_MS = 10 * 60 * 1000


@dataclass(frozen=True, slots=True)
class ElementSummary:
    """What the assistant sees of one element of the diagram."""

    id: str
    kind: str
    # Label of a box or arrow, text of a text element, name of a frame.
    text: str | None
    x: float
    y: float
    width: float
    height: float
    frame: str | None
    # For arrows and pointers: where the tip is. Then x and y are where it starts.
    end: tuple[float, float] | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "text": self.text,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "frame": self.frame,
        }
        if self.end is not None:
            out["end"] = list(self.end)
        return out


class Scene:
    """One Excalidraw document, edited in place."""

    def __init__(self, doc: dict[str, Any]) -> None:
        self._doc = doc
        self._elements: list[Element] = doc["elements"]
        self._by_id: dict[str, Element] = {}
        for e in self._elements:
            self._index(e)

    @classmethod
    def parse(cls, raw: str | bytes) -> "Scene":
        try:
            doc = json.loads(raw)
        except ValueError as e:
            raise DiagramError("The diagram is not valid JSON.") from e
        if not isinstance(doc, dict) or doc.get("type") != "excalidraw":
            raise DiagramError("The diagram is not an Excalidraw document.")
        if not isinstance(doc.get("elements"), list):
            raise DiagramError("The diagram has no element list.")
        doc["elements"] = [e for e in doc["elements"] if isinstance(e, dict)]
        if not isinstance(doc.get("files"), dict):
            doc["files"] = {}
        return cls(doc)

    def to_json(self) -> str:
        return json.dumps(self._doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def copy(self) -> "Scene":
        """An independent copy; the (large, immutable) image data is shared."""
        doc = dict(self._doc)
        doc["files"] = dict(self._doc["files"])
        doc["elements"] = [_copy_element(e) for e in self._elements]
        return Scene(doc)

    def summary(self) -> list[ElementSummary]:
        """Live (not deleted) elements; a label is reported on its box or arrow."""
        out = []
        for e in self._live():
            if _is_label(e):
                continue
            r = rect_of(e)
            kind = e.get("type")
            if kind == "text":
                label = _str_or_none(e.get("text"))
            elif kind == "frame":
                label = _str_or_none(e.get("name"))
            else:
                found = self._label_of(_str(e, "id"))
                label = _str(found, "originalText") if found is not None else None
            out.append(
                ElementSummary(
                    id=_str(e, "id"),
                    kind=_str(e, "type"),
                    text=label,
                    x=r.x,
                    y=r.y,
                    width=r.w,
                    height=r.h,
                    frame=_str_or_none(e.get("frameId")),
                    end=_arrow_tip(e),
                )
            )
        return out

    def add_box(
        self,
        label: str,
        at: Placement,
        size: tuple[float, float] | None = None,
        color: Color | None = None,
        frame: str | None = None,
    ) -> str:
        """Rectangle with a centred label. Returns the box id."""
        if frame is not None:
            found = self._find_live(frame)
            if found is None or found.get("type") != "frame":
                raise DiagramError(f"There is no frame with id {frame}.")
        max_text_width = (size[0] if size else MAX_BOX_WIDTH) - 2.0 * BOX_PADDING
        wrapped = text.wrap(label, max_text_width, text.FONT_SIZE)
        tw, th = text.measure(wrapped, text.FONT_SIZE)
        if size is not None:
            w, h = float(size[0]), max(float(size[1]), th + 2.0 * LABEL_PADDING_Y)
        else:
            w = min(max(tw + 2.0 * BOX_PADDING, MIN_BOX[0]), MAX_BOX_WIDTH)
            h = max(th + 2.0 * BOX_PADDING, MIN_BOX[1])
        x, y = self._position(at)
        rect = _base("rectangle", x, y, w, h)
        rect["roundness"] = {"type": 3}
        rect["frameId"] = frame
        if color is not None:
            rect["backgroundColor"] = color.fill
            rect["strokeColor"] = color.stroke
        box_id = rect["id"]
        label_element = _label_element(wrapped, label, box_id, Rect(x, y, w, h), frame)
        rect["boundElements"] = [{"type": "text", "id": label_element["id"]}]
        self._push(rect)
        self._push(label_element)
        return box_id

    def add_text(
        self,
        content: str,
        at: Placement,
        font_size: float | None = None,
        color: Color | None = None,
    ) -> str:
        """Free text (titles, notes); `color` makes it e.g. a red annotation. A text that
        would cover another free text is moved down below it, keeping its x. Returns the
        text id."""
        size = text.FONT_SIZE if font_size is None else float(font_size)
        w, h = text.measure(content, size)
        x, y = self._position(at)
        y = self._below_overlapping_text(Rect(x, y, w, h))
        e = _base("text", x, y, w, h)
        if color is not None:
            e["strokeColor"] = color.stroke
        _set_text_fields(e, content, content, size, align="left", valign="top", container=None)
        self._push(e)
        return e["id"]

    def add_arrow(self, start: str, end: str, label: str | None = None) -> str:
        """Arrow bound to two elements, optionally labelled. Returns the arrow id."""
        for element in (start, end):
            if self._find_live(element) is None:
                raise DiagramError(f"There is no element with id {element}.")
        arrow = _arrow_element([(0.0, 0.0), (0.0, 0.0)], INK, rounded=True)
        arrow["startBinding"] = _binding(start)
        arrow["endBinding"] = _binding(end)
        arrow_id = arrow["id"]
        self._push(arrow)
        self._route_arrow(arrow_id)
        if label is not None:
            label_element = _label_element(label, label, arrow_id, rect_of(arrow), None)
            self._push(label_element)
            arrow["boundElements"] = [{"type": "text", "id": label_element["id"]}]
        for element in (start, end):
            self._bind(element, arrow_id)
        return arrow_id

    def overlapping(self, element_id: str) -> list[str]:
        """Texts and labelled boxes that cover element `element_id` (also a text or
        labelled box). Images, frames, arrows and outlines are left out: writing on a
        screenshot or outlining part of it is meant to overlap it."""
        me = self._find_live(element_id)
        if me is None:
            return []
        labelled = self._labelled_containers()
        if not _is_readable_block(me, labelled):
            return []
        r = rect_of(me)
        return [
            _str(e, "id")
            for e in self._live()
            if _str(e, "id") != element_id
            and _is_readable_block(e, labelled)
            and r.intersects(rect_of(e))
        ]

    def resolve(self, target: Target) -> tuple[float, float]:
        """Canvas coordinates of a target. A screenshot pixel is scaled by how large the
        image is shown compared to the PNG itself."""
        if isinstance(target, Point):
            return (target.x, target.y)
        r, scale = self._image_scale(target.image)
        return (r.x + target.x * scale, r.y + target.y * scale)

    def add_pointer(self, start: str, to: Target, color: Color | None = None) -> str:
        """Annotation arrow from a note (or any element) to a spot, e.g. a field on a
        screenshot. Red unless another colour is given. Returns the arrow id."""
        return self.add_pointer_via(start, [], to, color)

    def add_pointer_via(self, start: str, via: Path, to: Target, color: Color | None = None) -> str:
        """Like `add_pointer`, through these corners on the way (canvas points), so it
        can go round other notes."""
        note = self._find_live(start)
        if note is None:
            raise DiagramError(f"There is no element with id {start}.")
        tip = self.resolve(to)
        begin = _edge_towards(rect_of(note), via[0] if via else tip)
        arrow = _arrow_element([begin, *via, tip], (color or Color.RED).stroke, rounded=not via)
        arrow["startBinding"] = _binding(start)
        self._push(arrow)
        self._bind(start, arrow["id"])
        return arrow["id"]

    def add_connector(self, start: str, path: Path, end: str, color: Color) -> str:
        """An arrow along `path` (canvas points), attached to an element at each end, so
        it follows when either is moved. Returns the arrow id."""
        for element in (start, end):
            self._find_live_or_fail(element)
        arrow = _arrow_element(path, color.stroke, rounded=len(path) > 2)
        arrow["startBinding"] = _binding(start)
        arrow["endBinding"] = _binding(end)
        self._push(arrow)
        for element in (start, end):
            self._bind(element, arrow["id"])
        return arrow["id"]

    def add_highlight(
        self, top_left: Target, size: tuple[float, float], color: Color | None = None
    ) -> str:
        """Outline (no fill, no label) around part of the canvas or of a screenshot, to
        mark what is new or changes. `size` is in the same units as `top_left`. Red
        unless another colour is given. Returns its id."""
        x, y = self.resolve(top_left)
        scale = self._image_scale(top_left.image)[1] if isinstance(top_left, OnImage) else 1.0
        e = _base("rectangle", x, y, size[0] * scale, size[1] * scale)
        e["strokeColor"] = (color or Color.RED).stroke
        e["roundness"] = {"type": 3}
        self._push(e)
        return e["id"]

    def add_mark(self, r: Rect, color: Color, visible: bool) -> str:
        """A thin sharp-cornered outline around part of the canvas, for an arrow to start
        from; an invisible one only holds the arrow. Returns its id."""
        e = _base("rectangle", r.x, r.y, r.w, r.h)
        e["strokeColor"] = color.stroke if visible else "transparent"
        e["roughness"] = 0
        self._push(e)
        return e["id"]

    def add_frame(self, name: str, at: Placement, size: tuple[float, float]) -> str:
        """Named frame (e.g. one screen of the spec). Returns the frame id."""
        x, y = self._position(at)
        e = _base("frame", x, y, size[0], size[1])
        e["name"] = name
        self._push(e)
        return e["id"]

    def add_image(self, png: bytes, at: Placement, width: float | None = None) -> str:
        """PNG image embedded in the document. `width` scales it, keeping proportions."""
        pw, ph = png_size(png)
        w = float(width) if width is not None else min(float(pw), MAX_IMAGE_WIDTH)
        h = _round(w * ph / pw)
        x, y = self._position(at)
        file_id = uuid.uuid4().hex
        data = base64.b64encode(png).decode("ascii")
        self._doc["files"][file_id] = {
            "mimeType": "image/png",
            "id": file_id,
            "dataURL": f"data:image/png;base64,{data}",
            "created": _now_ms(),
            "lastRetrieved": _now_ms(),
        }
        e = _base("image", x, y, w, h)
        e["strokeColor"] = "transparent"
        e["fileId"] = file_id
        e["status"] = "saved"
        e["scale"] = [1, 1]
        e["crop"] = None
        self._push(e)
        return e["id"]

    def set_source(self, element_id: str, source: str) -> None:
        """Remember which screenshot file an image shows (Excalidraw's `customData`)."""
        e = self._find_live_or_fail(element_id)
        _custom_data(e)["source"] = source
        _bump(e)

    def source_of(self, element_id: str) -> str | None:
        """The screenshot file an image shows, when known."""
        e = self._find_live(element_id)
        if e is None:
            return None
        return _str_or_none(_nested(e, "customData", "source"))

    def size_of(self, element_id: str) -> tuple[float, float] | None:
        e = self._find_live(element_id)
        if e is None:
            return None
        r = rect_of(e)
        return (r.w, r.h)

    def set_text(self, element_id: str, content: str) -> None:
        """Change the text of a text element, a box or arrow label, or a frame name."""
        e = self._find_live(element_id)
        if e is None:
            raise DiagramError(f"There is no element with id {element_id}.")
        kind = e.get("type")
        if kind == "frame":
            e["name"] = content
            _bump(e)
        elif kind == "text":
            self._replace_text(e, content)
        else:
            label = self._label_of(element_id)
            if label is None:
                raise DiagramError(f"Element {element_id} has no text to change.")
            self._replace_text(label, content)

    def move_to(self, element_id: str, x: float, y: float) -> None:
        """Move an element (with its label, frame content and attached arrows)."""
        e = self._find_live(element_id)
        if e is None:
            raise DiagramError(f"There is no element with id {element_id}.")
        r = rect_of(e)
        dx, dy = x - r.x, y - r.y
        moved = [e] + [
            c
            for c in self._live()
            if c.get("containerId") == element_id or c.get("frameId") == element_id
        ]
        for m in moved:
            m["x"] = _num(m.get("x")) + dx
            m["y"] = _num(m.get("y")) + dy
            _bump(m)
        moved_ids = {_str(m, "id") for m in moved}
        arrows = [
            _str(a, "id")
            for a in self._live()
            if a.get("type") == "arrow" and any(_bound_to(a, m) for m in moved_ids)
        ]
        for arrow in arrows:
            self._route_arrow(arrow)

    def delete(self, ids: Sequence[str]) -> int:
        """Delete elements (with their labels and attached arrows). Returns how many
        were removed."""
        for element_id in ids:
            if self._find_live(element_id) is None:
                raise DiagramError(f"There is no element with id {element_id}.")
        doomed = set(ids)
        doomed.update(
            _str(a, "id")
            for a in self._live()
            if a.get("type") == "arrow" and any(_bound_to(a, i) for i in ids)
        )
        doomed.update(
            _str(t, "id") for t in self._live() if _str_or_none(t.get("containerId")) in doomed
        )
        for e in self._elements:
            if _str(e, "id") in doomed:
                e["isDeleted"] = True
                _bump(e)
            else:
                _forget(e, doomed)
        return len(doomed)

    def prune(self) -> None:
        """Forget what nobody can need any more: pictures no element shows, and elements
        deleted long enough ago for every open window to have seen it. Without this, each
        rebuild of a drawing leaves all its old pictures in the file."""
        shown = {_str(e, "fileId") for e in self._live()}
        files = self._doc["files"]
        self._doc["files"] = {key: file for key, file in files.items() if key in shown}
        oldest = _now_ms() - TOMBSTONE_MS
        self._elements[:] = [
            e
            for e in self._elements
            if e.get("isDeleted") is not True or _num(e.get("updated")) > oldest
        ]
        self._by_id.clear()
        for e in self._elements:
            self._index(e)

    def add_outline(self, r: Rect) -> str:
        """A plain outline around one requirement of a spec, drawn behind everything."""
        e = _base("rectangle", r.x, r.y, r.w, r.h)
        e["strokeColor"] = "#868e96"
        e["backgroundColor"] = "transparent"
        e["strokeWidth"] = 1
        e["roundness"] = {"type": 3}
        e["customData"] = {"frame": True}
        self._elements.insert(0, e)
        self._index(e)
        return e["id"]

    def style_line(self, element_id: str, color: Color, dashed: bool) -> None:
        """Colour an arrow or outline, solid or dashed."""
        e = self._find_live_or_fail(element_id)
        e["strokeColor"] = color.stroke
        e["strokeStyle"] = "dashed" if dashed else "solid"
        _bump(e)

    def tag(self, element_id: str, tag: str) -> None:
        """Mark an element as made by `tag` (e.g. the spec builder), to find it again."""
        e = self._find_live_or_fail(element_id)
        _custom_data(e)["made_by"] = tag
        _bump(e)

    def tagged(self, tag: str) -> list[str]:
        """Live elements marked with `tag`."""
        return [_str(e, "id") for e in self._live() if _nested(e, "customData", "made_by") == tag]

    def is_text(self, element_id: str) -> bool:
        e = self._find_live(element_id)
        return e is not None and e.get("type") == "text"

    def bounds(self, ids: Sequence[str]) -> Rect | None:
        """The box around the given live elements."""
        rects = [rect_of(e) for e in map(self._find_live, ids) if e is not None]
        if not rects:
            return None
        x = min(r.x for r in rects)
        y = min(r.y for r in rects)
        right = max(r.x + r.w for r in rects)
        bottom = max(r.y + r.h for r in rects)
        return Rect(x, y, right - x, bottom - y)

    def live_elements(self) -> Iterator[Element]:
        """Live elements as stored; read only."""
        return self._live()

    def _index(self, e: Element) -> None:
        element_id = e.get("id")
        if isinstance(element_id, str):
            self._by_id.setdefault(element_id, e)

    def _push(self, e: Element) -> None:
        self._elements.append(e)
        self._index(e)

    def _live(self) -> Iterator[Element]:
        return (e for e in self._elements if e.get("isDeleted") is not True)

    def _find(self, element_id: str) -> Element | None:
        return self._by_id.get(element_id)

    def _find_live(self, element_id: str) -> Element | None:
        e = self._by_id.get(element_id)
        if e is None:
            return None
        if e.get("isDeleted") is not True:
            return e
        return next((c for c in self._live() if c.get("id") == element_id), None)

    def _find_live_or_fail(self, element_id: str) -> Element:
        e = self._find(element_id)
        if e is None or e.get("isDeleted") is True:
            raise DiagramError(f"There is no element with id {element_id}.")
        return e

    def _label_of(self, container: str) -> Element | None:
        return next(
            (
                t
                for t in self._live()
                if t.get("type") == "text" and t.get("containerId") == container
            ),
            None,
        )

    def _labelled_containers(self) -> set[str]:
        return {
            t["containerId"]
            for t in self._live()
            if t.get("type") == "text" and isinstance(t.get("containerId"), str)
        }

    def _bind(self, element_id: str, arrow_id: str) -> None:
        """Record on the element that the arrow is attached to it, so it follows moves."""
        e = self._find(element_id)
        if e is None:
            return
        bound = e.get("boundElements")
        e["boundElements"] = [
            *(bound if isinstance(bound, list) else []),
            {"type": "arrow", "id": arrow_id},
        ]
        _bump(e)

    def _below_overlapping_text(self, r: Rect) -> float:
        """A free text must not cover another one (e.g. two notes beside a screenshot):
        push it down below every free text it would overlap, keeping its column."""
        notes = [rect_of(e) for e in self._live() if e.get("type") == "text" and not _is_label(e)]
        y = r.y
        while True:
            moved = Rect(r.x, y, r.w, r.h)
            hit = next((o for o in notes if moved.intersects(o)), None)
            if hit is None:
                return y
            y = hit.y + hit.h + NOTE_GAP

    def _image_scale(self, image: str) -> tuple[Rect, float]:
        """Where an image is shown, and canvas pixels per PNG pixel."""
        e = self._find_live(image)
        if e is None or e.get("type") != "image":
            raise DiagramError(f"There is no screenshot with id {image}.")
        file = self._doc["files"].get(_str(e, "fileId"))
        url = _str(file, "dataURL") if isinstance(file, dict) else ""
        if "," not in url:
            raise DiagramError("The screenshot has no image data.")
        data = url.split(",", 1)[1]
        # The size is in the first 24 bytes, the first 32 base64 characters: the rest of
        # a screenshot is megabytes not worth decoding here.
        try:
            header = base64.b64decode(data[:32], validate=True)
        except (binascii.Error, ValueError) as err:
            raise DiagramError("The screenshot data is not valid.") from err
        pw, _ = png_size(header)
        r = rect_of(e)
        return r, r.w / pw

    def _position(self, at: Placement) -> tuple[float, float]:
        """Requested position, with missing coordinates filled in below the content."""
        if at.x is not None and at.y is not None:
            return (float(at.x), float(at.y))
        placed = [rect_of(e) for e in self._live() if not _is_label(e)]
        if placed:
            default = (min(r.x for r in placed), max(r.y + r.h for r in placed) + GAP)
        else:
            default = (0.0, 0.0)
        return (
            default[0] if at.x is None else float(at.x),
            default[1] if at.y is None else float(at.y),
        )

    def _replace_text(self, e: Element, content: str) -> None:
        container_id = _str_or_none(e.get("containerId"))
        container = self._find(container_id) if container_id is not None else None
        # An arrow's bounding box is no width to wrap to: a vertical one is a few pixels
        # wide, which would put every word on its own line.
        is_box = container is not None and container.get("type") != "arrow"
        size = _num(e.get("fontSize"), text.FONT_SIZE)
        r = rect_of(container) if container is not None else None
        wrapped = text.wrap(content, r.w - 2.0 * BOX_PADDING, size) if r and is_box else content
        w, h = text.measure(wrapped, size)
        e["text"] = wrapped
        e["originalText"] = content
        e["width"] = w
        e["height"] = h
        _bump(e)
        if container is None or r is None:
            return
        if is_box and r.h < h + 2.0 * LABEL_PADDING_Y:
            r = Rect(r.x, r.y, r.w, h + 2.0 * LABEL_PADDING_Y)
            container["height"] = r.h
            _bump(container)
        cx, cy = r.center()
        e["x"] = cx - w / 2.0
        e["y"] = cy - h / 2.0

    def _route_arrow(self, arrow_id: str) -> None:
        """Straight arrow between the facing edges of its two bound elements; a pointer
        (bound at its start only) leaves its note's edge and keeps its tip."""
        arrow = self._find(arrow_id)
        if arrow is None:
            return
        if arrow.get("endBinding") is None:
            self._route_pointer(arrow)
            return
        a = self._bound_rect(arrow, "startBinding")
        b = self._bound_rect(arrow, "endBinding")
        if a is None or b is None:
            return
        start, finish = _facing_edges(a, b)
        dx, dy = finish[0] - start[0], finish[1] - start[1]
        label = self._label_of(arrow_id)
        arrow["x"] = start[0]
        arrow["y"] = start[1]
        arrow["points"] = [[0.0, 0.0], [dx, dy]]
        arrow["width"] = abs(dx)
        arrow["height"] = abs(dy)
        _bump(arrow)
        if label is not None:
            lw, lh = _num(label.get("width")), _num(label.get("height"))
            label["x"] = start[0] + dx / 2.0 - lw / 2.0
            label["y"] = start[1] + dy / 2.0 - lh / 2.0
            _bump(label)

    def _route_pointer(self, arrow: Element) -> None:
        note = self._bound_rect(arrow, "startBinding")
        if note is None:
            return
        x, y = _num(arrow.get("x")), _num(arrow.get("y"))
        points = arrow.get("points")
        rest = [
            (x + _num(_at(p, 0)), y + _num(_at(p, 1)))
            for p in (points[1:] if isinstance(points, list) else [])
        ]
        if not rest:
            return
        _set_path(arrow, [_edge_towards(note, rest[0]), *rest])
        _bump(arrow)

    def _bound_rect(self, arrow: Element, key: str) -> Rect | None:
        element_id = _str_or_none(_nested(arrow, key, "elementId"))
        found = self._find(element_id) if element_id is not None else None
        return rect_of(found) if found is not None else None


def rect_of(e: Element) -> Rect:
    return Rect(_num(e.get("x")), _num(e.get("y")), _num(e.get("width")), _num(e.get("height")))


def _base(kind: str, x: float, y: float, width: float, height: float) -> Element:
    """Fields every Excalidraw element needs, with the editor's defaults."""
    return {
        "id": uuid.uuid4().hex[:20],
        "type": kind,
        "x": float(x),
        "y": float(y),
        "width": float(width),
        "height": float(height),
        "angle": 0,
        "strokeColor": INK,
        "backgroundColor": "transparent",
        "fillStyle": "solid",
        "strokeWidth": 2,
        "strokeStyle": "solid",
        "roughness": 1,
        "opacity": 100,
        "groupIds": [],
        "frameId": None,
        "roundness": None,
        "seed": _random_u31(),
        "version": 1,
        "versionNonce": _random_u31(),
        "isDeleted": False,
        "boundElements": None,
        "updated": _now_ms(),
        "link": None,
        "locked": False,
    }


def _arrow_element(path: Path, stroke: str, rounded: bool) -> Element:
    """An unbound arrow along `path` (canvas points, at least two), rounded or with sharp
    corners."""
    arrow = _base("arrow", 0.0, 0.0, 0.0, 0.0)
    _set_path(arrow, path)
    arrow["strokeColor"] = stroke
    arrow["roundness"] = {"type": 2} if rounded else None
    arrow["startBinding"] = None
    arrow["endBinding"] = None
    arrow["startArrowhead"] = None
    arrow["endArrowhead"] = "arrow"
    arrow["lastCommittedPoint"] = None
    arrow["elbowed"] = False
    return arrow


def _set_path(e: Element, path: Path) -> None:
    """Put a line through `path`: it starts at the first point, its points are relative
    to it, and its size is the box around them."""
    sx, sy = path[0]
    xs = [float(p[0]) for p in path]
    ys = [float(p[1]) for p in path]
    e["x"] = float(sx)
    e["y"] = float(sy)
    e["points"] = [[float(x - sx), float(y - sy)] for x, y in path]
    e["width"] = max(xs) - min(xs)
    e["height"] = max(ys) - min(ys)


def _binding(element_id: str) -> dict[str, Any]:
    return {"elementId": element_id, "focus": 0, "gap": ARROW_GAP}


def _label_element(
    wrapped: str, original: str, container: str, r: Rect, frame: str | None
) -> Element:
    """Text centred in `container` (a box or an arrow's bounding box)."""
    w, h = text.measure(wrapped, text.FONT_SIZE)
    cx, cy = r.center()
    e = _base("text", cx - w / 2.0, cy - h / 2.0, w, h)
    _set_text_fields(
        e, wrapped, original, text.FONT_SIZE, align="center", valign="middle", container=container
    )
    e["frameId"] = frame
    return e


def _set_text_fields(
    e: Element,
    wrapped: str,
    original: str,
    font_size: float,
    *,
    align: str,
    valign: str,
    container: str | None,
) -> None:
    e.update(
        {
            "text": wrapped,
            "originalText": original,
            "fontSize": float(font_size),
            "fontFamily": text.FONT_FAMILY,
            "textAlign": align,
            "verticalAlign": valign,
            "containerId": container,
            "autoResize": True,
            "lineHeight": text.LINE_HEIGHT,
        }
    )


def _edge_towards(r: Rect, target: tuple[float, float]) -> tuple[float, float]:
    """Where the line from the centre of `r` towards `target` leaves `r`, plus the usual
    arrow gap, so a pointer starts at the edge of its note."""
    cx, cy = r.center()
    dx, dy = target[0] - cx, target[1] - cy
    if dx == 0.0 and dy == 0.0:
        return (cx, cy)
    half_w = r.w / 2.0 + ARROW_GAP
    half_h = r.h / 2.0 + ARROW_GAP
    t = min(_div(half_w, abs(dx)), _div(half_h, abs(dy)), 1.0)
    return (cx + dx * t, cy + dy * t)


def _facing_edges(a: Rect, b: Rect) -> tuple[tuple[float, float], tuple[float, float]]:
    (ax, ay), (bx, by) = a.center(), b.center()
    if abs(by - ay) >= abs(bx - ax):
        s = _signum(by - ay)
        return (ax, ay + s * (a.h / 2.0 + ARROW_GAP)), (bx, by - s * (b.h / 2.0 + ARROW_GAP))
    s = _signum(bx - ax)
    return (ax + s * (a.w / 2.0 + ARROW_GAP), ay), (bx - s * (b.w / 2.0 + ARROW_GAP), by)


def _arrow_tip(e: Element) -> tuple[float, float] | None:
    """Absolute position of an arrow's last point."""
    if e.get("type") != "arrow":
        return None
    points = e.get("points")
    if not isinstance(points, list) or not points:
        return None
    last = points[-1]
    values = (e.get("x"), e.get("y"), _at(last, 0), _at(last, 1))
    if not all(_is_number(v) for v in values):
        return None
    x, y, px, py = (float(v) for v in values)
    return (x + px, y + py)


def _is_label(e: Element) -> bool:
    return e.get("type") == "text" and isinstance(e.get("containerId"), str)


def _is_readable_block(e: Element, labelled: set[str]) -> bool:
    """A free text, or a box with a label: what must stay readable."""
    kind = e.get("type")
    if kind == "text":
        return not _is_label(e)
    return kind == "rectangle" and _str(e, "id") in labelled


def _bound_to(arrow: Element, element_id: str) -> bool:
    return (
        _nested(arrow, "startBinding", "elementId") == element_id
        or _nested(arrow, "endBinding", "elementId") == element_id
    )


def _forget(e: Element, doomed: set[str]) -> None:
    """Drop references to deleted elements; children of a deleted frame stay, outside
    any frame."""
    changed = False
    bound = e.get("boundElements")
    if isinstance(bound, list):
        kept = [b for b in bound if not (isinstance(b, dict) and b.get("id") in doomed)]
        if len(kept) != len(bound):
            e["boundElements"] = kept
            changed = True
    if _str_or_none(e.get("frameId")) in doomed:
        e["frameId"] = None
        changed = True
    if changed:
        _bump(e)


def _bump(e: Element) -> None:
    version = e.get("version")
    e["version"] = (version if _is_count(version) else 0) + 1
    e["versionNonce"] = _random_u31()
    e["updated"] = _now_ms()


def _copy_element(e: Element) -> Element:
    return {k: (v.copy() if isinstance(v, dict | list) else v) for k, v in e.items()}


def _custom_data(e: Element) -> dict[str, Any]:
    data = e.get("customData")
    if not isinstance(data, dict):
        data = e["customData"] = {}
    return data


def _nested(e: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(e, dict):
            return None
        e = e.get(key)
    return e


def _at(value: Any, index: int) -> Any:
    return value[index] if isinstance(value, list) and len(value) > index else None


def _str(e: Any, key: str) -> str:
    value = e.get(key) if isinstance(e, dict) else None
    return value if isinstance(value, str) else ""


def _str_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _num(value: Any, default: float = 0.0) -> float:
    return float(value) if _is_number(value) else default


def _div(a: float, b: float) -> float:
    if b == 0.0:
        return math.inf
    return a / b


def _signum(v: float) -> float:
    return math.copysign(1.0, v)


def _round(v: float) -> float:
    """Half away from zero, like Rust's `f64::round`."""
    return float(math.floor(abs(v) + 0.5)) * (1.0 if v >= 0 else -1.0)


def _random_u31() -> int:
    return random.getrandbits(31)


def _now_ms() -> int:
    return int(time.time() * 1000)
