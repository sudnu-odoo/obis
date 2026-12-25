"""Cut focused looping feature demos from the isolated dark-interface tour."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/assets"
CLIPS = (
    ("questions", 0.2, 3.4),
    ("requirements", 2.7, 3.7),
    ("drawing", 5.4, 6.7),
    ("databases", 11.8, 3.45),
)


def build() -> None:
    for name, start, duration in CLIPS:
        base = [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-ss",
            str(start),
            "-i",
            str(ASSETS / "obis-tour.mp4"),
            "-t",
            str(duration),
            "-an",
        ]
        subprocess.run(
            [
                *base,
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
                str(ASSETS / f"obis-{name}-demo.mp4"),
            ],
            check=True,
        )
        subprocess.run(
            [
                *base,
                "-filter_complex",
                "fps=8,scale=800:-1:flags=lanczos,split[a][b];"
                "[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer",
                "-loop",
                "0",
                str(ASSETS / f"obis-{name}-demo.gif"),
            ],
            check=True,
        )


if __name__ == "__main__":
    build()
