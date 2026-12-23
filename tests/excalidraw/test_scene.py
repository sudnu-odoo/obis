import json

import pytest

from odoo_ai.excalidraw import Color, DiagramError, OnImage, Placement, Point, Rect, Scene

EMPTY = (
    '{"type":"excalidraw","version":2,"source":"x","elements":[],'
    '"appState":{"viewBackgroundColor":"#ffffff"},"files":{}}'
)


def empty() -> Scene:
    return Scene.parse(EMPTY)


def doc(scene: Scene) -> dict:
    return json.loads(scene.to_json())


def element(scene: Scene, element_id: str) -> dict:
    return next(e for e in doc(scene)["elements"] if e["id"] == element_id)


def at(x: float, y: float) -> Placement:
    return Placement(x, y)


def png(width: int, height: int) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + bytes([8, 6, 0, 0, 0])
    )


def test_rejects_documents_that_are_not_excalidraw():
    for raw in ["nope", '{"type":"other","elements":[]}', '{"type":"excalidraw"}']:
        with pytest.raises(DiagramError):
            Scene.parse(raw)


def test_keeps_unknown_fields_and_app_state():
    raw = (
        '{"type":"excalidraw","version":2,"source":"x","elements":[{"id":"a","type":"rectangle",'
        '"x":1,"y":2,"width":3,"height":4,"version":7,"isDeleted":false,"custom":"kept"}],'
        '"appState":{"viewBackgroundColor":"#123456"},"files":{}}'
    )
    out = doc(Scene.parse(raw))
    assert out["elements"][0]["custom"] == "kept"
    assert out["appState"]["viewBackgroundColor"] == "#123456"


def test_the_document_is_written_with_sorted_keys_like_the_rust_app():
    s = empty()
    s.add_text("T", at(0, 0))
    raw = s.to_json()
    assert raw.startswith('{"appState":{"viewBackgroundColor":"#ffffff"},"elements":[{"angle":0,')
    assert '"x":0.0' in raw
    assert '"fontSize":20.0' in raw


def test_colors_by_name():
    assert Color.parse("Blue") is Color.BLUE
    assert Color.parse(" green ") is Color.GREEN
    assert Color.parse("grey") is Color.GRAY
    assert Color.parse("chartreuse") is None


def test_box_is_a_rectangle_with_a_bound_centred_label():
    s = empty()
    box = s.add_box("Sales order", at(10.0, 20.0), (200.0, 80.0), Color.BLUE)
    rect = element(s, box)
    assert rect["type"] == "rectangle"
    assert (rect["x"], rect["y"], rect["width"], rect["height"]) == (10.0, 20.0, 200.0, 80.0)
    assert rect["backgroundColor"] == "#a5d8ff"
    assert rect["version"] == 1
    assert rect["isDeleted"] is False
    assert rect["boundElements"][0]["type"] == "text"
    label = element(s, rect["boundElements"][0]["id"])
    assert label["type"] == "text"
    assert label["text"] == "Sales order"
    assert label["containerId"] == box
    assert (label["textAlign"], label["verticalAlign"]) == ("center", "middle")


def test_every_element_has_the_fields_excalidraw_needs():
    s = empty()
    a = s.add_box("A", Placement())
    b = s.add_box("B", Placement())
    s.add_arrow(a, b, "then")
    s.add_text("Title", Placement())
    s.add_frame("Screen", Placement(), (400.0, 300.0))
    s.add_image(png(10, 10), Placement())
    required = [
        "id", "type", "x", "y", "width", "height", "angle", "strokeColor", "backgroundColor",
        "fillStyle", "strokeWidth", "strokeStyle", "roughness", "opacity", "groupIds", "seed",
        "version", "versionNonce", "isDeleted", "updated", "locked",
    ]  # fmt: skip
    for e in doc(s)["elements"]:
        for field in required:
            assert e.get(field) is not None, f"{e['type']} lacks {field}"
        assert {"frameId", "boundElements", "link"} <= e.keys()


def test_new_elements_without_position_go_below_everything():
    s = empty()
    first = s.add_box("A", at(100.0, 50.0), (200.0, 80.0))
    second = s.add_box("B", Placement())
    a, b = element(s, first), element(s, second)
    assert b["x"] == a["x"]
    assert b["y"] >= 50.0 + 80.0 + 20.0
    fresh = empty()
    text = fresh.add_text("T", Placement())
    assert (element(fresh, text)["x"], element(fresh, text)["y"]) == (0.0, 0.0)


def test_box_grows_to_fit_long_labels():
    s = empty()
    rect = element(s, s.add_box("word " * 30, Placement()))
    assert rect["width"] <= 400.0
    assert rect["height"] > 80.0, "multi-line label needs a taller box"


def test_arrow_is_bound_to_both_ends_and_registered_on_them():
    s = empty()
    a = s.add_box("A", at(0.0, 0.0), (100.0, 50.0))
    b = s.add_box("B", at(0.0, 200.0), (100.0, 50.0))
    arrow_id = s.add_arrow(a, b, "creates")
    arrow = element(s, arrow_id)
    assert arrow["type"] == "arrow"
    assert arrow["startBinding"]["elementId"] == a
    assert arrow["endBinding"]["elementId"] == b
    assert arrow["endArrowhead"] == "arrow"
    assert arrow["points"][0] == [0.0, 0.0]
    assert arrow["points"][1][1] > 0.0, "points down towards B"
    for end in (a, b):
        assert any(x["id"] == arrow_id for x in element(s, end)["boundElements"])
    summary = next(e for e in s.summary() if e.id == arrow_id)
    assert summary.text == "creates"
    with pytest.raises(DiagramError):
        s.add_arrow(a, "missing")


def test_boxes_can_be_placed_in_a_frame():
    s = empty()
    frame = s.add_frame("Sales order form", at(0.0, 0.0), (800.0, 600.0))
    box = s.add_box("Field", at(20.0, 40.0), frame=frame)
    assert element(s, box)["frameId"] == frame
    assert element(s, frame)["name"] == "Sales order form"
    with pytest.raises(DiagramError):
        s.add_box("x", Placement(), frame="missing")


def test_images_are_embedded_with_their_proportions():
    s = empty()
    img = element(s, s.add_image(png(1200, 600), at(0.0, 0.0), 600.0))
    assert img["type"] == "image"
    assert (img["width"], img["height"]) == (600.0, 300.0)
    file = doc(s)["files"][img["fileId"]]
    assert file["mimeType"] == "image/png"
    assert file["dataURL"].startswith("data:image/png;base64,iVBORw0KGgo")
    with pytest.raises(DiagramError):
        s.add_image(b"not a png", Placement())


def test_summary_lists_live_elements_with_box_labels():
    s = empty()
    frame = s.add_frame("Screen", at(0.0, 0.0), (500.0, 400.0))
    box = s.add_box("Customer", at(10.0, 10.0), (120.0, 60.0), frame=frame)
    s.add_text("Note", at(0.0, 500.0))
    summary = s.summary()
    assert len(summary) == 3, "the box label is folded into the box"
    boxed = next(e for e in summary if e.id == box)
    assert (boxed.kind, boxed.text, boxed.frame) == ("rectangle", "Customer", frame)


def test_set_text_and_move_bump_versions():
    s = empty()
    box = s.add_box("Old", at(0.0, 0.0))
    s.set_text(box, "New label")
    label_id = element(s, box)["boundElements"][0]["id"]
    assert element(s, label_id)["text"] == "New label"
    assert element(s, label_id)["version"] == 2
    s.move_to(box, 300.0, 400.0)
    rect = element(s, box)
    assert (rect["x"], rect["y"]) == (300.0, 400.0)
    assert rect["version"] == 2
    assert element(s, label_id)["x"] >= 300.0, "label moves with its box"
    with pytest.raises(DiagramError):
        s.set_text("missing", "x")


def test_delete_marks_elements_with_labels_and_arrows():
    s = empty()
    a = s.add_box("A", Placement())
    b = s.add_box("B", Placement())
    arrow = s.add_arrow(a, b)
    version_before = element(s, a)["version"]
    assert s.delete([a]) == 3, "box, its label and the arrow"
    assert element(s, a)["isDeleted"] is True
    assert element(s, a)["version"] == version_before + 1
    assert not any(x["id"] == arrow for x in element(s, b)["boundElements"]), "B forgets it"
    assert element(s, arrow)["isDeleted"] is True
    assert [e.id for e in s.summary()] == [b]
    with pytest.raises(DiagramError):
        s.delete(["missing"])


def test_explicit_box_size_grows_to_fit_its_label():
    s = empty()
    label = (
        "Order lines: Product | Quantity | Unit price | Taxes | Subtotal (sections & notes) - Total"
    )
    rect = element(s, s.add_box(label, at(0.0, 0.0), (180.0, 40.0)))
    text = element(s, rect["boundElements"][0]["id"])
    assert rect["width"] == 180.0, "the requested width is kept"
    assert text["width"] <= rect["width"], "label wrapped inside the box"
    assert rect["height"] >= text["height"] + 10.0, "box grew to fit the label"
    assert abs(text["y"] + text["height"] / 2.0 - rect["height"] / 2.0) < 1.0


def test_a_button_sized_box_with_one_line_keeps_its_height():
    s = empty()
    assert element(s, s.add_box("Confirm", at(0.0, 0.0), (120.0, 40.0)))["height"] == 40.0


def test_size_of_reports_the_final_box_size():
    s = empty()
    box = s.add_box("Confirm", at(0.0, 0.0), (120.0, 40.0))
    assert s.size_of(box) == (120.0, 40.0)
    assert s.size_of("missing") is None


def test_notes_can_be_red():
    s = empty()
    assert element(s, s.add_text("New field", at(0.0, 0.0), None, Color.RED))["strokeColor"] == (
        "#e03131"
    )
    assert element(s, s.add_text("Title", at(0.0, 100.0)))["strokeColor"] == "#1e1e1e"


def scene_with_screenshot() -> tuple[Scene, str]:
    """A 1000x500 screenshot shown at half size (500x250) at (100, 200)."""
    s = empty()
    return s, s.add_image(png(1000, 500), at(100.0, 200.0), 500.0)


def test_a_point_on_a_screenshot_is_given_in_the_screenshots_own_pixels():
    s, img = scene_with_screenshot()
    assert s.resolve(OnImage(img, 400.0, 100.0)) == (300.0, 250.0)
    assert s.resolve(Point(5.0, 6.0)) == (5.0, 6.0)


def test_a_pointer_goes_from_a_note_to_a_spot_on_the_screenshot():
    s, img = scene_with_screenshot()
    note = s.add_text("New: Delivery date", at(700.0, 0.0), None, Color.RED)
    arrow_id = s.add_pointer(note, OnImage(img, 400.0, 100.0))
    a = element(s, arrow_id)
    assert a["type"] == "arrow"
    assert a["strokeColor"] == "#e03131", "pointers are red by default"
    assert a["startBinding"]["elementId"] == note
    assert a["endBinding"] is None
    tip = a["points"][-1]
    assert abs(a["x"] + tip[0] - 300.0) < 0.01
    assert abs(a["y"] + tip[1] - 250.0) < 0.01
    assert any(b["id"] == arrow_id for b in element(s, note)["boundElements"])


def test_a_pointer_needs_an_existing_note_and_screenshot():
    s, _ = scene_with_screenshot()
    with pytest.raises(DiagramError):
        s.add_pointer("nope", Point(0.0, 0.0))
    note = s.add_text("n", at(0.0, 0.0))
    with pytest.raises(DiagramError):
        s.add_pointer(note, OnImage(note, 1.0, 1.0))


def test_a_highlight_outlines_part_of_a_screenshot():
    s, img = scene_with_screenshot()
    h = element(s, s.add_highlight(OnImage(img, 200.0, 100.0), (300.0, 50.0)))
    assert h["type"] == "rectangle"
    assert h["backgroundColor"] == "transparent"
    assert h["strokeColor"] == "#e03131"
    assert (h["x"], h["y"], h["width"], h["height"]) == (200.0, 250.0, 150.0, 25.0)
    assert h["boundElements"] is None, "no label inside a highlight"


def test_the_summary_gives_a_pointers_start_and_tip():
    s, img = scene_with_screenshot()
    note = s.add_text("Note", at(700.0, 0.0), None, Color.RED)
    arrow = s.add_pointer(note, OnImage(img, 400.0, 100.0))
    assert next(e for e in s.summary() if e.id == arrow).end == (300.0, 250.0)
    assert next(e for e in s.summary() if e.id == note).end is None


def test_a_note_placed_on_another_note_moves_below_it():
    s = empty()
    first = s.add_text("Line one\nLine two\nLine three", at(900.0, 100.0), None, Color.RED)
    one = next(e for e in s.summary() if e.id == first)
    second = s.add_text("Second note", at(900.0, 120.0), None, Color.RED)
    two = next(e for e in s.summary() if e.id == second)
    assert two.y >= one.y + one.height
    assert two.x == 900.0, "stays in its column"
    apart = s.add_text("Apart", at(0.0, 120.0))
    e = next(e for e in s.summary() if e.id == apart)
    assert (e.x, e.y) == (0.0, 120.0)


def test_overlaps_between_texts_and_boxes_are_reported():
    s, img = scene_with_screenshot()
    title = s.add_text("A long title line", at(0.0, -100.0), 28.0)
    boxed = s.add_box("Mockup", at(10.0, -95.0), (200.0, 80.0))
    on_shot = s.add_text("New Field", at(150.0, 250.0))
    s.add_highlight(OnImage(img, 100.0, 100.0), (200.0, 50.0))
    assert s.overlapping(boxed) == [title]
    assert s.overlapping(title) == [boxed]
    assert s.overlapping(on_shot) == []


def test_an_image_remembers_the_screenshot_it_came_from():
    s, img = scene_with_screenshot()
    assert s.source_of(img) is None
    s.set_source(img, "screenshots/form.png")
    assert s.source_of(img) == "screenshots/form.png"
    assert element(s, img)["customData"]["source"] == "screenshots/form.png"
    assert Scene.parse(s.to_json()).source_of(img) == "screenshots/form.png"
    with pytest.raises(DiagramError):
        s.set_source("nope", "x.png")


def test_an_outline_is_plain_and_drawn_behind_everything():
    s = empty()
    text = s.add_text("Hello", at(10.0, 10.0))
    panel = s.add_outline(Rect(0.0, 0.0, 400.0, 200.0))
    elements = doc(s)["elements"]
    assert [elements[0]["id"], elements[1]["id"]] == [panel, text]
    p = element(s, panel)
    assert p["type"] == "rectangle"
    assert p["backgroundColor"] == "transparent"
    assert p["customData"]["frame"] is True
    assert s.overlapping(text) == [], "a frame never counts as an overlap"


def test_an_arrow_can_be_made_red_and_dashed():
    s = empty()
    a = s.add_box("A", at(0.0, 0.0))
    b = s.add_box("B", at(600.0, 0.0))
    arrow = s.add_arrow(a, b, "rule")
    s.style_line(arrow, Color.RED, dashed=True)
    e = element(s, arrow)
    assert (e["strokeStyle"], e["strokeColor"]) == ("dashed", "#e03131")


def test_tagged_elements_are_found_again_and_measured_together():
    s = empty()
    one = s.add_text("One", at(0.0, 0.0))
    two = s.add_text("Two", at(100.0, 300.0))
    mine = s.add_text("Mine", at(0.0, 900.0))
    s.tag(one, "spec")
    s.tag(two, "spec")
    assert sorted(s.tagged("spec")) == sorted([one, two])
    assert mine not in s.tagged("spec")
    r = s.bounds([one, two])
    assert (r.x, r.y) == (0.0, 0.0)
    assert r.w > 100.0 and r.h > 300.0


def test_texts_are_told_apart_from_other_elements():
    s = empty()
    t = s.add_text("One", at(0.0, 0.0))
    o = s.add_outline(Rect(0.0, 0.0, 10.0, 10.0))
    assert s.is_text(t)
    assert not s.is_text(o)
    assert not s.is_text("nope")


def test_a_pointer_can_turn_corners_on_its_way():
    s, img = scene_with_screenshot()
    note = s.add_text("New", at(700.0, 400.0))
    a = element(
        s, s.add_pointer_via(note, [(650.0, 410.0), (650.0, 250.0)], OnImage(img, 400, 100))
    )
    pts = [(a["x"] + p[0], a["y"] + p[1]) for p in a["points"]]
    assert len(pts) == 4
    assert pts[1] == (650.0, 410.0)
    assert pts[2] == (650.0, 250.0)
    assert abs(pts[3][0] - 300.0) < 0.01 and abs(pts[3][1] - 250.0) < 0.01
    assert a["roundness"] is None, "sharp corners"
    assert a["startBinding"]["elementId"] == note


def test_set_text_on_a_vertical_arrow_keeps_its_label_on_one_line():
    s = empty()
    a = s.add_box("A", at(0.0, 0.0), (100.0, 50.0))
    b = s.add_box("B", at(0.0, 300.0), (100.0, 50.0))
    arrow = s.add_arrow(a, b, "creates")
    s.set_text(arrow, "creates the delivery order")
    label = next(e for e in doc(s)["elements"] if e.get("containerId") == arrow)
    assert label["text"] == "creates the delivery order"


def ends(arrow: dict) -> tuple[tuple[float, float], tuple[float, float]]:
    x, y = arrow["x"], arrow["y"]
    first, last = arrow["points"][0], arrow["points"][-1]
    return (x + first[0], y + first[1]), (x + last[0], y + last[1])


def test_moving_a_note_moves_its_pointer_and_keeps_the_tip():
    s, img = scene_with_screenshot()
    note = s.add_text("New: Delivery date", at(700.0, 0.0), None, Color.RED)
    arrow = s.add_pointer(note, OnImage(img, 400.0, 100.0))
    start, tip = ends(element(s, arrow))
    s.move_to(note, 700.0, 600.0)
    moved_start, moved_tip = ends(element(s, arrow))
    assert abs(moved_tip[0] - tip[0]) < 0.01 and abs(moved_tip[1] - tip[1]) < 0.01
    assert moved_start[1] > start[1] + 300.0, "start follows the note"


def test_a_copy_is_independent_of_its_original():
    s, img = scene_with_screenshot()
    copy = s.copy()
    copy.set_source(img, "screenshots/a.png")
    copy.add_text("Only in the copy", at(0.0, 0.0))
    assert s.source_of(img) is None
    assert len(s.summary()) == 1
