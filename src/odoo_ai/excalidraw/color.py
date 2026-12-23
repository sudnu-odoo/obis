"""Named colours, so the assistant does not have to pick hex codes."""

from enum import Enum


class Color(Enum):
    """Excalidraw's own palette: a light fill and a strong stroke per colour."""

    GRAY = ("#e9ecef", "#495057")
    BLUE = ("#a5d8ff", "#1971c2")
    GREEN = ("#b2f2bb", "#2f9e44")
    YELLOW = ("#ffec99", "#f08c00")
    RED = ("#ffc9c9", "#e03131")
    PURPLE = ("#d0bfff", "#6741d9")

    @property
    def fill(self) -> str:
        return self.value[0]

    @property
    def stroke(self) -> str:
        return self.value[1]

    @classmethod
    def parse(cls, name: str) -> "Color | None":
        key = name.strip().lower()
        return _BY_NAME.get("gray" if key == "grey" else key)


NAMES = ("gray", "blue", "green", "yellow", "red", "purple")

_BY_NAME = {name: Color[name.upper()] for name in NAMES}
