"""Writes a diagram using every kind of element this package makes. The UI test
`ui/src/diagram/compat.test.ts` loads it with Excalidraw's own `restore`, to prove the
editor accepts what the assistant's tools write. `make test` runs Python first."""

from pathlib import Path

from odoo_ai.excalidraw import Color, OnImage, Placement, Rect, Scene

EMPTY = '{"type":"excalidraw","version":2,"source":"x","elements":[],"files":{}}'


def png(width: int, height: int) -> bytes:
    size = width.to_bytes(4, "big") + height.to_bytes(4, "big")
    return b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" + size + bytes([8, 6, 0, 0, 0])


FIXTURE = Path(__file__).resolve().parents[2] / "target/test-fixtures/generated.excalidraw"


def test_write_sample_for_the_ui_compatibility_test():
    s = Scene.parse(EMPTY)
    frame = s.add_frame("Sales order form", Placement(0.0, 0.0), (900.0, 500.0))
    order = s.add_box("Sales order", Placement(40.0, 60.0), None, Color.BLUE, frame)
    delivery = s.add_box(
        "Delivery window\n(new field)", Placement(400.0, 60.0), None, Color.GREEN, frame
    )
    adds = s.add_arrow(order, delivery, "adds")
    s.style_line(adds, Color.RED, dashed=True)
    s.tag(adds, "spec_build")
    s.add_outline(Rect(-30.0, -30.0, 960.0, 560.0))
    s.add_text("Spec: delivery window", Placement(), 28.0)
    shot = s.add_image(png(1280, 720), Placement(), 640.0)
    note = s.add_text("New: delivery window", Placement(700.0, None), None, Color.RED)
    s.add_pointer(note, OnImage(shot, 600.0, 300.0))
    s.add_highlight(OnImage(shot, 500.0, 250.0), (300.0, 100.0))
    temp = s.add_box("To delete", Placement(), None, Color.RED)
    s.delete([temp])
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(s.to_json())
