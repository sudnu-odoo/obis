"""Capture the real React UI with isolated, public-safe documentation fixtures.

Start Vite first, then run `.venv/bin/python scripts/marketing/capture.py`.
No backend, AI account, client workspace or benchmark output is used.
"""

import argparse
import asyncio
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs/assets"


async def capture(url: str) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="obis-demo-video-") as video_dir:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(channel="chrome", headless=True)
            context = await browser.new_context(
                viewport={"width": 1440, "height": 900},
                device_scale_factor=1,
                color_scheme="dark",
                record_video_dir=video_dir,
                record_video_size={"width": 1440, "height": 900},
            )
            page = await context.new_page()
            origin = urlparse(url).netloc
            await page.route(
                "**/*",
                lambda route: (
                    route.abort()
                    if "/api/" in route.request.url
                    or urlparse(route.request.url).netloc not in (origin, "")
                    else route.continue_()
                ),
            )
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(url)
            await page.wait_for_function("document.documentElement.dataset.theme === 'dark'")
            await page.get_by_role("button", name="Ask about Odoo", exact=True).click()
            await page.get_by_text("Bring the current sales process", exact=False).wait_for()
            await page.screenshot(path=str(OUTPUT / "obis-questions.png"))
            await page.wait_for_timeout(2200)
            await page.get_by_role("button", name="Review requirements", exact=True).click()
            await page.get_by_role("table").wait_for()
            await page.screenshot(path=str(OUTPUT / "obis-requirements.png"))
            await page.wait_for_timeout(2600)
            await page.get_by_role("button", name="Quotation workflow", exact=True).click()
            await page.get_by_role("button", name="Open drawing", exact=True).click()
            await page.locator(".excalidraw canvas").first.wait_for()
            await page.wait_for_timeout(1800)
            await page.screenshot(path=str(OUTPUT / "obis-overview.png"))
            await page.wait_for_timeout(4200)
            await page.get_by_role("button", name="Databases", exact=True).click()
            await page.get_by_text("Sales demo", exact=True).wait_for()
            await page.screenshot(path=str(OUTPUT / "obis-databases.png"))
            await page.wait_for_timeout(2200)
            video = page.video
            await context.close()
            assert video is not None
            recording = await video.path()
            await browser.close()
        if errors:
            raise RuntimeError("Documentation fixture errors: " + "; ".join(errors))
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                recording,
                "-vf",
                "fps=20,scale=1280:-2",
                "-c:v",
                "libx264",
                "-crf",
                "25",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-an",
                str(OUTPUT / "obis-tour.mp4"),
            ],
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                recording,
                "-filter_complex",
                "fps=6,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer",
                "-loop",
                "0",
                str(OUTPUT / "obis-tour.gif"),
            ],
            check=True,
        )
    print("Captured four screenshots and a silent tour using sample data only.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:4175/demo.html")
    asyncio.run(capture(parser.parse_args().url))
