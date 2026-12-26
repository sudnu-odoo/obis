"""Records the README and website clips from the real app, on a workspace of made-up companies.

Start the app on that workspace first, never on a real one:

    OBIS_WORKSPACE=<demo workspace> .venv/bin/obis --server-only --port 1470
    .venv/bin/python scripts/marketing/record.py [clip ... | themes]

The conversations, drawings and sheet are real output saved in the workspace; the wait for
the assistant is cut. Nothing is sent to an assistant while recording.
"""

import argparse
import asyncio
import math
import subprocess
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

from playwright.async_api import Browser, FloatRect, Page, async_playwright

ASSETS = Path(__file__).resolve().parents[2] / "docs/assets"
FPS = 12
WIDTH, HEIGHT = 1440, 900
# Reading clips use a smaller window, so the text stays readable in half a README column.
WINDOWS = {"versions": (1120, 700), "howto": (1120, 700), "score": (1120, 700)}
# The website is dark, so its clips are too.
CLIP_THEME = "dark"
THEMES = ("light", "dark", "plum", "sand", "plum-dark")

# The plan usage in the corner is the recording person's own account.
PREPARE = """
const style = document.createElement('style');
style.textContent = `
  [aria-label="AI usage"], [aria-label="Refresh usage"] { visibility: hidden }
  :has(> [aria-label="AI usage"]) { visibility: hidden }
  #demo-cursor { position: fixed; z-index: 99999; width: 22px; height: 22px;
    pointer-events: none }`;
document.head.append(style);
document.body.insertAdjacentHTML('beforeend', `<svg id="demo-cursor" viewBox="0 0 24 24">
  <path d="M4 2l15 11-7 1.2L8.5 21z" fill="#111" stroke="#fff" stroke-width="1.5"/></svg>`);
"""

FIND_DRAWING = """
for (const node of document.querySelectorAll('.excalidraw, .excalidraw *')) {
  const key = Object.keys(node).find((name) => name.startsWith('__reactFiber'));
  for (let fiber = key && node[key]; fiber; fiber = fiber.return) {
    const part = fiber.stateNode;
    if (part?.state?.zoom && part.setState) window.__drawing = part;
  }
}
"""
PLACE_DRAWING = """([x, y, zoom]) =>
  window.__drawing.setState({ zoom: { value: zoom }, scrollX: x, scrollY: y })"""
READ_DRAWING = """() => {
  const { scrollX, scrollY, zoom, offsetLeft, offsetTop } = window.__drawing.state;
  return [scrollX, scrollY, zoom.value, offsetLeft, offsetTop];
}"""


class Film:
    """A clip made one picture at a time, so its speed never depends on the computer."""

    def __init__(self, page: Page, folder: Path) -> None:
        self.page = page
        self._folder = folder
        self._count = 0
        size = page.viewport_size or {"width": WIDTH, "height": HEIGHT}
        self.view: FloatRect = {"x": 0, "y": 0, **size}
        self._at = (size["width"] * 0.6, size["height"] * 0.6)

    async def hold(self, seconds: float) -> None:
        shown = await self._shoot()
        for _ in range(round(seconds * FPS)):
            self._save(shown)

    async def _frame(self) -> None:
        self._save(await self._shoot())

    async def _shoot(self) -> bytes:
        return await self.page.screenshot(type="jpeg", quality=95, clip=self.view)

    async def still(self, name: str) -> None:
        (ASSETS / f"obis-spec-{name}.jpg").write_bytes(await self._shoot())

    def _save(self, picture: bytes) -> None:
        (self._folder / f"{self._count:05}.jpg").write_bytes(picture)
        self._count += 1

    async def look(
        self,
        seconds: float,
        view: FloatRect | None = None,
        drawing: tuple[float, float, float] | None = None,
    ) -> None:
        """Move the camera to a part of the window, and the drawing so that the given place
        (left, top, width) fills it."""
        view0, view1 = self.view, view or self.view
        if drawing:
            await self.page.evaluate(FIND_DRAWING)
            x0, y0, zoom0, left, top = await self.page.evaluate(READ_DRAWING)
            zoom1 = view1["width"] / drawing[2]
            # The point in the middle of the picture travels straight; the rest follows.
            middle0 = _middle(view0, left, top)
            middle1 = _middle(view1, left, top)
            from_x, from_y = middle0[0] / zoom0 - x0, middle0[1] / zoom0 - y0
            to_x = drawing[0] + drawing[2] / 2
            to_y = drawing[1] + drawing[2] * view1["height"] / view1["width"] / 2
        steps = max(round(seconds * FPS), 1)
        for step in range(1, steps + 1):
            part = _eased(step / steps)
            self.view = _between(view0, view1, part)
            if drawing:
                zoom = math.exp(math.log(zoom0) + (math.log(zoom1) - math.log(zoom0)) * part)
                middle_x = middle0[0] + (middle1[0] - middle0[0]) * part
                middle_y = middle0[1] + (middle1[1] - middle0[1]) * part
                x = middle_x / zoom - (from_x + (to_x - from_x) * part)
                y = middle_y / zoom - (from_y + (to_y - from_y) * part)
                await self.page.evaluate(PLACE_DRAWING, [x, y, zoom])
                await self.page.wait_for_timeout(40)
            await self._frame()
        # The drawing sharpens its pictures shortly after it stops moving.
        await self.page.wait_for_timeout(700)

    async def move(self, x: float, y: float, seconds: float = 0.6) -> None:
        x0, y0 = self._at
        steps = max(round(seconds * FPS), 1)
        for step in range(1, steps + 1):
            part = _eased(step / steps)
            await self._point(x0 + (x - x0) * part, y0 + (y - y0) * part)
            await self._frame()

    async def _point(self, x: float, y: float) -> None:
        self._at = (x, y)
        await self.page.mouse.move(x, y)
        place = "([x, y]) => { const c = document.getElementById('demo-cursor'); "
        place += "c.style.left = x + 'px'; c.style.top = y + 'px' }"
        await self.page.evaluate(place, [x, y])

    async def click(self, name: str, exact: bool = True) -> None:
        target = self.page.get_by_text(name, exact=exact).last
        box = await target.bounding_box()
        assert box is not None, name
        await self.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        await target.click()

    async def write(self, text: str) -> None:
        await self.page.get_by_placeholder("Ask anything about Odoo").click()
        for start in range(0, len(text), 3):
            await self.page.keyboard.insert_text(text[start : start + 3])
            await self._frame()

    async def wheel(self, y: float, seconds: float) -> None:
        steps = max(round(seconds * FPS), 1)
        done = 0.0
        for step in range(1, steps + 1):
            part = _eased(step / steps)
            await self.page.mouse.wheel(0, y * (part - done))
            done = part
            await self.page.wait_for_timeout(30)
            await self._frame()

    async def open(self, project: str, session: str) -> None:
        """Go to a saved session, out of the picture."""
        await self.page.get_by_text(project, exact=True).last.click()
        await self.page.wait_for_timeout(600)
        await self.page.get_by_text(session).last.click()
        await self.page.wait_for_timeout(2000)

    async def read_from_top(self) -> None:
        """The conversation from its first message."""
        await self.page.evaluate("document.querySelector('.chat-messages').scrollTop = 0")
        await self.page.wait_for_timeout(300)


def _eased(part: float) -> float:
    return part * part * (3 - 2 * part)


def _between(start: FloatRect, end: FloatRect, part: float) -> FloatRect:
    def mix(a: float, b: float) -> float:
        return a + (b - a) * part

    return {
        "x": mix(start["x"], end["x"]),
        "y": mix(start["y"], end["y"]),
        "width": mix(start["width"], end["width"]),
        "height": mix(start["height"], end["height"]),
    }


def _middle(view: FloatRect, left: float, top: float) -> tuple[float, float]:
    return view["x"] + view["width"] / 2 - left, view["y"] + view["height"] / 2 - top


async def _widen_panel(film: Film) -> None:
    bar = await film.page.locator(".resize-handle").bounding_box()
    assert bar is not None
    mouse = film.page.mouse
    await mouse.move(bar["x"] + 2, 450)
    await mouse.down()
    await mouse.move(400, 450, steps=6)
    await mouse.up()
    # Away from the bar, which is coloured while the mouse is on it.
    await mouse.move(1000, 60)
    await film.page.wait_for_timeout(600)


WHOLE: FloatRect = {"x": 0, "y": 0, "width": WIDTH, "height": HEIGHT}
# The part of the panel below the drawing tools.
DRAWING: FloatRect = {"x": 764, "y": 176, "width": 640, "height": 400}


async def spec(film: Film) -> None:
    await film.hold(0.6)
    await film.write("Discounts above the customer's limit need the sales manager's approval.")
    await film.hold(0.5)
    await film.open("Nordwind Tools", "Discount approval")
    await film.page.get_by_role("button", name="Open drawing").last.click()
    await _widen_panel(film)
    await film.page.wait_for_timeout(5000)
    await film.move(1430, 890, 0.1)
    await film.hold(1.4)
    await film.look(2.0, DRAWING, (0, 3640, 2380))
    await film.hold(1.6)
    await film.look(1.4, drawing=(20, 3990, 1560))
    await film.hold(2.6)
    await film.still("fields")
    await film.look(1.6, drawing=(20, 4960, 2560))
    await film.hold(1.4)
    await film.look(0.9, drawing=(560, 5060, 1680))
    await film.hold(1.4)
    await film.still("blocked")
    await film.look(1.8, drawing=(150, 8280, 2560))
    await film.hold(2.4)
    await film.look(2.2, drawing=(8880, 960, 1200))
    await film.hold(2.4)
    await film.still("tests")
    await film.look(2.0, WHOLE, (-3240, 2900, 6128))
    await film.hold(2.0)


async def versions(film: Film) -> None:
    await film.hold(0.4)
    await film.write("What changed for quotations and discounts between Odoo 16 and 20?")
    await film.hold(0.5)
    await film.open("Odoo 20 upgrade", "What changed for quotations")
    await film.read_from_top()
    await film.hold(2.0)
    await film.move(700, 350, 0.4)
    await film.wheel(360, 1.8)
    await film.hold(3.0)
    await film.wheel(640, 2.0)
    await film.hold(3.0)


async def howto(film: Film) -> None:
    await film.hold(0.4)
    await film.write("How do we ask for a 30% deposit on a quotation in Odoo 20?")
    await film.hold(0.5)
    await film.open("Atelier Rossi", "How do we ask")
    await film.read_from_top()
    await film.hold(3.0)
    await film.move(700, 350, 0.4)
    await film.wheel(330, 1.8)
    await film.hold(3.4)


async def score(film: Film) -> None:
    await film.hold(0.4)
    await film.write("Which of these needs are standard, configuration or development?")
    await film.hold(0.5)
    await film.open("Bakker Logistics", "Which of these needs")
    await film.read_from_top()
    await film.hold(2.2)
    await film.move(700, 350, 0.4)
    await film.wheel(330, 1.8)
    await film.hold(3.6)
    await film.wheel(460, 1.8)
    await film.hold(2.8)


async def sheet(film: Film) -> None:
    await film.open("Nordwind Trading", "RFP and GAP")
    await film.page.get_by_role("button", name="Artifacts").click()
    await film.page.get_by_text("RFP & GAP.xlsx").last.click()
    await film.page.wait_for_timeout(6000)
    await _widen_panel(film)
    await film.hold(1.6)
    await film.click("RFP")
    await film.page.wait_for_timeout(1200)
    await film.hold(0.8)
    await film.look(1.6, {"x": 764, "y": 180, "width": 672, "height": 420})
    await film.hold(2.2)
    await film.move(1100, 450, 0.4)
    await film.wheel(260, 1.8)
    await film.hold(2.6)


CLIPS: dict[str, Callable[[Film], Awaitable[None]]] = {
    "spec": spec,
    "versions": versions,
    "howto": howto,
    "score": score,
    "sheet": sheet,
}


def _encode(frames: Path, name: str) -> None:
    ffmpeg = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS)]
    pictures = ["-i", str(frames / "%05d.jpg")]
    # Close-ups are smaller pictures than the whole window.
    video = [
        "-vf",
        f"scale={WIDTH}:{HEIGHT}:flags=lanczos:in_range=full:out_range=tv:out_color_matrix=bt709",
        "-c:v",
        "libx264",
        "-crf",
        "23",
        "-preset",
        "slow",
        "-pix_fmt",
        "yuv420p",
        # Browsers guess these when they are missing, and then show grey as black.
        "-color_range",
        "tv",
        "-colorspace",
        "bt709",
    ]
    target = str(ASSETS / f"obis-{name}")
    subprocess.run(
        [*ffmpeg, *pictures, *video, "-movflags", "+faststart", f"{target}.mp4"], check=True
    )
    # GitHub shows a moving picture in a README, but not a video of the repository.
    wide = 1200 if name == "spec" else 960
    moving = ["-vf", f"scale={wide}:{wide * HEIGHT // WIDTH}:flags=lanczos", "-c:v", "libwebp_anim"]
    quality = ["-q:v", "62", "-compression_level", "5", "-loop", "0"]
    subprocess.run([*ffmpeg, *pictures, *moving, *quality, f"{target}.webp"], check=True)
    last = sorted(frames.glob("*.jpg"))[-1]
    still = ["-i", str(last), "-vf", f"scale={WIDTH}:{HEIGHT}", "-q:v", "3"]
    subprocess.run([*ffmpeg[:4], *still, f"{target}-poster.jpg"], check=True)


async def _app(browser: Browser, url: str, size: tuple[int, int], theme: str) -> Page:
    width, height = size
    context = await browser.new_context(
        viewport={"width": width, "height": height}, device_scale_factor=2, color_scheme="light"
    )
    await context.add_init_script(f"localStorage.setItem('canvasTheme', '{theme}')")
    page = await context.new_page()
    await page.goto(url)
    await page.get_by_text("What do you need?").wait_for()
    await page.evaluate(PREPARE)
    return page


async def themes(browser: Browser, url: str) -> None:
    """The same spec in every theme, as obis-theme-<name>.jpg."""

    async def one(theme: str) -> None:
        page = await _app(browser, url, (WIDTH, HEIGHT), theme)
        with tempfile.TemporaryDirectory(prefix="obis-theme-") as folder:
            film = Film(page, Path(folder))
            await film.open("Nordwind Tools", "Discount approval")
            await page.get_by_role("button", name="Open drawing").last.click()
            await _widen_panel(film)
            await page.wait_for_timeout(5000)
            await film.read_from_top()
            await film.look(0.1, drawing=(-3000, 2950, 5540))
            await page.evaluate("document.getElementById('demo-cursor').remove()")
            shot = await page.screenshot(type="jpeg", quality=72)
            (ASSETS / f"obis-theme-{theme}.jpg").write_bytes(shot)

    await asyncio.gather(*(one(theme) for theme in THEMES))
    pictures = [part for theme in THEMES[:4] for part in ("-i", f"{ASSETS}/obis-theme-{theme}.jpg")]
    # The README has no theme picker, so it shows the first four in one picture.
    grid = "[0][1]hstack[top];[2][3]hstack[bottom];[top][bottom]vstack,scale=1920:-1:flags=lanczos"
    target = ["-filter_complex", grid, "-frames:v", "1", "-q:v", "4", f"{ASSETS}/obis-themes.jpg"]
    await asyncio.to_thread(
        subprocess.run, ["ffmpeg", "-y", "-loglevel", "error", *pictures, *target], check=True
    )
    print("themes recorded")


async def record(url: str, names: list[str]) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="chrome")

        async def one(name: str) -> None:
            page = await _app(browser, url, WINDOWS.get(name, (WIDTH, HEIGHT)), CLIP_THEME)
            with tempfile.TemporaryDirectory(prefix="obis-clip-") as folder:
                await CLIPS[name](Film(page, Path(folder)))
                await asyncio.to_thread(_encode, Path(folder), name)
            print(name, "recorded")

        await asyncio.gather(*(one(name) for name in names if name in CLIPS))
        if "themes" in names:
            await themes(browser, url)
        await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="*", choices=[*CLIPS, "themes", []], default=[])
    parser.add_argument("--url", default="http://127.0.0.1:1470/?token=dev")
    chosen = parser.parse_args()
    asyncio.run(record(chosen.url, chosen.clips or [*CLIPS, "themes"]))
