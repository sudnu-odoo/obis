"""The container images the runtime uses: one Odoo runtime image per Odoo series
(Python, Odoo's libraries and wkhtmltopdf, no Odoo code) and PostgreSQL.

Containers always run the local name (`odoo-ai-runtime:<series>`). It comes from the
published image when `RUNTIME_IMAGE_REPOSITORY` names one and it can be downloaded,
otherwise it is built on this computer from the recipe in `image/` and the series'
own `requirements.txt`.
"""

from pathlib import Path

from odoo_ai.runtime.version import OdooVersion

RUNTIME_IMAGE_REPOSITORY = ""
"""Where `.github/workflows/runtime-images.yml` publishes, e.g. "ghcr.io/odoo/odoo-ai-runtime".
Empty until the images are published: every computer builds its own."""

LOCAL_REPOSITORY = "odoo-ai-runtime"
RECIPE_DIR = Path(__file__).parent / "image"
POSTGRES_IMAGE = "postgres:16"


def series(version: str) -> str:
    """The stable series an Odoo version runs on. A SaaS version runs on the next one,
    whose requirements it already follows."""
    parsed = OdooVersion.parse(version)
    return f"{parsed.major + 1}.0" if parsed.saas else f"{parsed.major}.0"


def runtime_image(version: str) -> str:
    return f"{LOCAL_REPOSITORY}:{series(version)}"


def published_image(version: str) -> str | None:
    if not RUNTIME_IMAGE_REPOSITORY:
        return None
    return f"{RUNTIME_IMAGE_REPOSITORY}:{series(version)}"


def ubuntu_release(version: str) -> str:
    """The Ubuntu Odoo builds the series on: its Python is the one Odoo expects."""
    return "jammy" if OdooVersion.parse(series(version)).major <= 17 else "noble"
