"""A drawing built again and again does not keep what nobody sees."""

import json
import struct
import zlib

from obis.excalidraw import Placement, Scene


def png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
    pixels = zlib.compress(b"\0\0")
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        (chunk(b"IHDR", header), chunk(b"IDAT", pixels), chunk(b"IEND", b""))
    )


def test_unused_pictures_and_long_deleted_elements_are_forgotten() -> None:
    scene = Scene.parse('{"type":"excalidraw","elements":[],"files":{}}')
    old = scene.add_image(png(), Placement(0, 0))
    kept = scene.add_image(png(), Placement(0, 0))
    scene.delete([old])
    scene.prune()
    doc = json.loads(scene.to_json())
    assert len(doc["files"]) == 1
    # An open window still has to learn that it is gone.
    assert {e["id"] for e in doc["elements"]} == {old, kept}

    for e in doc["elements"]:
        e["updated"] = 1
    later = Scene.parse(json.dumps(doc))
    later.prune()
    assert [e["id"] for e in json.loads(later.to_json())["elements"]] == [kept]
