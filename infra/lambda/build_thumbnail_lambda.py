"""Build the thumbnail Lambda zip: backend/app/services/thumbnails.py + Pillow for Linux x86_64.

    python infra/lambda/build_thumbnail_lambda.py        # -> infra/lambda/dist/thumbnail.zip

The handler is ``thumbnails.lambda_handler`` (python3.12). boto3 is provided by the Lambda runtime, so only
Pillow is bundled, as manylinux wheels (works from Windows/macOS too: pip downloads the Linux build).
Terraform (infra/terraform) uploads the zip. Standard library + pip only.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "backend" / "app" / "services" / "thumbnails.py"
DIST = Path(__file__).resolve().parent / "dist"
PILLOW = "Pillow>=10.4,<12"


def main() -> int:
    DIST.mkdir(exist_ok=True)
    target = DIST / "thumbnail.zip"
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        subprocess.run(  # noqa: S603 - fixed arguments, no shell
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--quiet",
                PILLOW,
                "--platform",
                "manylinux2014_x86_64",
                "--implementation",
                "cp",
                "--python-version",
                "3.12",
                "--only-binary=:all:",
                "--target",
                str(build),
            ],
            check=True,
        )
        shutil.copyfile(SOURCE, build / "thumbnails.py")
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted(build.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    z.write(path, path.relative_to(build).as_posix())
    print(f"wrote {target} ({target.stat().st_size // 1024} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
