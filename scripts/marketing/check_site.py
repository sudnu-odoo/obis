"""Exercise the prepared website's download states and mobile interactions."""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from playwright.async_api import Browser, Page, async_playwright

API = "https://api.github.com/repos/sudnu-odoo/obis/releases/latest"


async def release_page(browser: Browser, url: str, status: int, payload: dict[str, Any]) -> Page:
    page = await browser.new_page(reduced_motion="reduce")
    await page.route(API, lambda route: route.fulfill(status=status, json=payload))
    await page.goto(url)
    return page


async def check_mobile(page: Page) -> list[str]:
    results: list[str] = []
    await page.set_viewport_size({"width": 390, "height": 844})
    await page.get_by_role("button", name="Open navigation").click()
    assert await page.get_by_role("link", name="More features").is_visible()
    await page.keyboard.press("Escape")
    assert await page.get_by_role("button", name="Open navigation").evaluate(
        "e => document.activeElement === e"
    )
    await page.locator(".hero .button").first.click()
    await page.locator("#release-download").wait_for(state="visible")
    await page.get_by_text("Can the team edit the drawings?", exact=True).click()
    assert await page.locator("details[open]").count() == 1
    results.append("Mobile menu, Escape focus, download anchor and FAQ work")
    assert (
        await page.locator(".tagline span").first.evaluate("e => getComputedStyle(e).opacity")
        == "1"
    )
    results.append("Reduced motion leaves content fully visible")
    return results


async def check_tour(page: Page) -> list[str]:
    results: list[str] = []
    tour = page.locator("#product-tour")
    assert await tour.evaluate("video => video.paused")
    await page.get_by_role("button", name="Play the product tour").click()
    await page.wait_for_function("!document.querySelector('video').paused")
    await page.get_by_role("button", name="Pause the product tour").click()
    assert await tour.evaluate("video => video.paused")
    results.append("Reduced motion starts with a poster; tour can be played and paused")
    for clip, name in (
        ("score", "Standard or development?"),
        ("versions", "What changed?"),
        ("sheet", "What will it take?"),
        ("spec", "What do we build?"),
        ("howto", "How do we do it?"),
    ):
        tab = page.get_by_role("tab", name=name)
        await tab.click()
        assert await tab.get_attribute("aria-selected") == "true"
        await page.wait_for_function("document.querySelector('video').readyState >= 1")
        assert await tour.evaluate(
            "(video, clip) => video.currentSrc.endsWith(`obis-${clip}.mp4`)"
            " && video.videoWidth === 1280 && video.paused",
            clip,
        )
    await page.keyboard.press("ArrowDown")
    assert await page.locator("#tab-score").evaluate("e => document.activeElement === e")
    results.append("Each tab opens its clip, also with the arrow keys")
    await page.emulate_media(reduced_motion="no-preference")
    await page.reload()
    await page.wait_for_function("!document.querySelector('video').paused")
    assert await tour.evaluate("video => video.muted")
    await tour.evaluate("video => { video.playbackRate = 16 }")
    await page.locator('#tab-score[aria-selected="true"]').wait_for()
    results.append("Tour starts muted and moves on to the next clip by itself")
    return results


async def check_pictures(page: Page) -> list[str]:
    results: list[str] = []
    assert await page.locator(".spec-parts a img").count() == 3
    address = page.url
    await page.locator("a.zoom").last.click()
    viewer = page.locator("dialog.viewer")
    await viewer.wait_for(state="visible")
    assert page.url == address
    assert await viewer.locator("img").evaluate("image => image.src.endsWith('spec-tests.webp')")
    await page.keyboard.press("Escape")
    await viewer.wait_for(state="hidden")
    results.append("A screenshot opens over the page and Escape closes it")
    # Fetched while the page was idle: each theme shows on the click, from the cache.
    await page.wait_for_function(
        "performance.getEntriesByType('resource')"
        ".filter(entry => entry.name.includes('obis-theme-')).length >= 5"
    )
    picture = page.locator("#theme-picture")
    for theme in ("light", "plum", "plum-dark", "sand", "dark"):
        await page.locator(f'.theme-picker input[value="{theme}"]').check()
        assert (await picture.get_attribute("src") or "").endswith(f"obis-theme-{theme}.webp")
        assert await picture.evaluate("image => image.decode().then(() => image.naturalWidth > 0)")
    results.append("Theme pictures are fetched ahead and each theme shows on the click")
    return results


async def check_answers_slide(page: Page) -> list[str]:
    await page.emulate_media(reduced_motion="no-preference")
    await page.reload()
    question = page.get_by_text("Do I need Odoo Enterprise?", exact=True)
    details = page.locator("details", has=question)
    await question.click()
    assert await details.evaluate("d => d.getAnimations().length === 1")
    await page.wait_for_function(
        "d => !d.getAnimations().length", arg=await details.element_handle()
    )
    assert await details.evaluate("d => d.open")
    await question.click()
    await page.wait_for_function(
        "d => !d.getAnimations().length", arg=await details.element_handle()
    )
    assert not await details.evaluate("d => d.open")
    return ["An answer slides open and closed"]


async def check(url: str, output: Path) -> None:
    results: list[str] = []
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="chrome", headless=True)
        page = await release_page(browser, url, 404, {})
        await page.get_by_text("First installer release pending", exact=True).wait_for()
        assert (
            await page.locator("#release-download").get_attribute("href")
        ) == "https://github.com/sudnu-odoo/obis/releases"
        results.append("Unpublished release has a clear status and a working release-list link")
        await page.evaluate(
            "document.querySelectorAll('img').forEach(image => image.loading = 'eager')"
        )
        await page.wait_for_function(
            "Array.from(document.images).filter(image => image.getAttribute('src'))"
            ".every(image => image.complete && image.naturalWidth > 0)"
        )
        for width in (390, 768, 1440):
            await page.set_viewport_size({"width": width, "height": 900})
            await page.screenshot(path=str(output / f"site-{width}.png"), full_page=True)
            await page.screenshot(path=str(output / f"site-{width}-hero.png"))
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            results.append(f"No horizontal overflow at {width}px")
        results.extend(await check_mobile(page))
        for target in ("privacy.html", "terms.html", "404.html"):
            response = await page.goto(url + target)
            assert response and response.status == 200
        await page.close()
        asset_url = (
            "https://github.com/sudnu-odoo/obis/releases/download/v0.1.0/obis_0.1.0_amd64.deb"
        )
        page = await release_page(
            browser,
            url,
            200,
            {
                "tag_name": "v0.1.0",
                "assets": [
                    {
                        "name": "obis_0.1.0_amd64.deb",
                        "size": 10485760,
                        "browser_download_url": asset_url,
                    }
                ],
            },
        )
        await page.get_by_text("Obis v0.1.0", exact=True).wait_for()
        assert await page.locator("#release-download").get_attribute("href") == asset_url
        assert "10 MB" in (await page.locator("#release-detail").inner_text())
        results.append("Published Ubuntu asset becomes the direct download, with version and size")
        results.extend(await check_pictures(page))
        results.extend(await check_answers_slide(page))
        await page.emulate_media(reduced_motion="reduce")
        await page.reload()
        results.extend(await check_tour(page))
        await page.close()
        page = await release_page(browser, url, 200, {"assets": []})
        await page.get_by_text("Ubuntu installer not attached yet", exact=True).wait_for()
        results.append("Release without an installer has a truthful fallback")
        await page.close()
        page = await release_page(browser, url, 503, {})
        await page.get_by_text("Check the release page for the installer", exact=True).wait_for()
        results.append("Unavailable API keeps the release-list link usable")
        await page.close()
        page = await release_page(
            browser,
            url,
            200,
            {
                "assets": [
                    {"name": "unsafe_amd64.deb", "browser_download_url": "javascript:alert(1)"}
                ]
            },
        )
        await page.get_by_text("Ubuntu installer not attached yet", exact=True).wait_for()
        results.append("Non-GitHub installer URL is rejected")
        await page.close()
        await browser.close()
    (output / "site-checks.json").write_text(json.dumps(results, indent=2))
    print("\n".join(results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:4176/site/")
    parser.add_argument("--output", type=Path, default=Path("/tmp/obis-marketing"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    asyncio.run(check(args.url, args.output))
