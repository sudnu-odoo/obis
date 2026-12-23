"""Boxes and spots on the canvas."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Rect:
    """A box: left, top, width and height, on the canvas or in a screenshot's pixels."""

    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0

    def right(self) -> float:
        return self.x + self.w

    def bottom(self) -> float:
        return self.y + self.h

    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2.0, self.y + self.h / 2.0)

    def intersects(self, o: "Rect") -> bool:
        """Whether the two share some area (touching edges do not)."""
        return (
            self.x < o.x + o.w
            and o.x < self.x + self.w
            and self.y < o.y + o.h
            and o.y < self.y + self.h
        )

    def contains(self, o: "Rect", slack: float) -> bool:
        """Whether `o` lies inside this box, give or take `slack` on each side."""
        return (
            o.x >= self.x - slack
            and o.y >= self.y - slack
            and o.x + o.w <= self.x + self.w + slack
            and o.y + o.h <= self.y + self.h + slack
        )

    def has_point(self, point: tuple[float, float], margin: float) -> bool:
        """Whether the point is strictly inside the box grown by `margin` (a negative
        margin shrinks it)."""
        x, y = point
        return (
            self.x - margin < x < self.x + self.w + margin
            and self.y - margin < y < self.y + self.h + margin
        )

    def grow(self, margin: float) -> "Rect":
        return Rect(self.x - margin, self.y - margin, self.w + 2.0 * margin, self.h + 2.0 * margin)

    def union(self, o: "Rect") -> "Rect":
        """The smallest box around both."""
        x, y = min(self.x, o.x), min(self.y, o.y)
        return Rect(x, y, max(self.right(), o.right()) - x, max(self.bottom(), o.bottom()) - y)


@dataclass(frozen=True, slots=True)
class Placement:
    """Where to put a new element. Missing coordinates mean "below everything"."""

    x: float | None = None
    y: float | None = None


@dataclass(frozen=True, slots=True)
class Point:
    """A spot in canvas coordinates."""

    x: float
    y: float


@dataclass(frozen=True, slots=True)
class OnImage:
    """A pixel of a screenshot as the assistant sees it in the PNG file, scaled to where
    the image is shown."""

    image: str
    x: float
    y: float


Target = Point | OnImage
