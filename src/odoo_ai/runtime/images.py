"""The container images the runtime uses: one Odoo runtime image per Odoo series
(Python, Odoo's libraries and wkhtmltopdf, no Odoo code) and PostgreSQL.

Containers always run the local name (`odoo-ai-runtime:<series>-r<revision>`). It comes from the
published image when `RUNTIME_IMAGE_REPOSITORY` names one and it can be downloaded,
otherwise it is built on this computer from the recipe in `image/` and the series'
own `requirements.txt`.
"""

from pathlib import Path

from odoo_ai.runtime.version import OdooVersion

RUNTIME_IMAGE_REPOSITORY = "ghcr.io/sudnu-odoo/odoo-ai-runtime"
"""Where `.github/workflows/runtime-images.yml` publishes. Empty: every computer builds
its own image."""

LOCAL_REPOSITORY = "odoo-ai-runtime"
RECIPE_DIR = Path(__file__).parent / "image"
POSTGRES_IMAGE = "postgres:16"
REVISION = (RECIPE_DIR / "REVISION").read_text().strip()
"""Bumped with every change to the recipe, so computers holding an older image fetch
the new one instead of reusing it."""


# SaaS lines that still need their own series' libraries: 19.0 dropped `decorator`,
# which saas-18.x imports. Checked by installing sale_management on each SaaS branch.
SAAS_ON_OWN_SERIES = {18}


def series(version: str) -> str:
    """The stable series an Odoo version runs on. A SaaS version usually runs on the
    next one, whose requirements it already follows (saas-19.4 needs 20.0's `h11`)."""
    parsed = OdooVersion.parse(version)
    if parsed.saas and parsed.major not in SAAS_ON_OWN_SERIES:
        return f"{parsed.major + 1}.0"
    return f"{parsed.major}.0"


def image_tag(version: str) -> str:
    return f"{series(version)}-r{REVISION}"


def runtime_image(version: str) -> str:
    return f"{LOCAL_REPOSITORY}:{image_tag(version)}"


def published_image(version: str) -> str | None:
    if not RUNTIME_IMAGE_REPOSITORY:
        return None
    return f"{RUNTIME_IMAGE_REPOSITORY}:{image_tag(version)}"


def ubuntu_release(version: str) -> str:
    """The Ubuntu Odoo builds the series on: its Python is the one Odoo expects."""
    return "jammy" if OdooVersion.parse(series(version)).major <= 17 else "noble"
