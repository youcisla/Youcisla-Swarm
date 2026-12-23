#!/usr/bin/env python3
"""Put the film together for HyperFrames: this folder plus the site's own files.

    python film/make.py build/film
    npx hyperframes@0.10.66 render build/film -o web/film.mp4 -q delivery --crf 27
    npx hyperframes@0.10.66 render build/film -c features.html -o build/features.mp4 -q delivery --crf 27

HyperFrames (Apache-2.0, https://github.com/heygen-com/hyperframes) turns the
page into a video. It is only needed to make the film again, never by the site.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = HERE.parent / "web"
SITE_FILES = ("styles.css", "scene.js", "session.js", "clips.js", "finder.js", "finder-data.js")


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    out = Path(sys.argv[1]).resolve()
    site = out / "site"
    site.mkdir(parents=True, exist_ok=True)
    for name in SITE_FILES:
        shutil.copy(WEB / name, site / name)
    for folder in ("workmap", "fonts"):
        shutil.copytree(WEB / folder, site / folder, dirs_exist_ok=True)
    # The site asks for its font from the root of the domain.
    css = (site / "styles.css").read_text(encoding="utf-8").replace("/fonts/", "fonts/")
    (site / "styles.css").write_text(css, encoding="utf-8")

    home = (WEB / "index.html").read_text(encoding="utf-8")
    stage = re.search(
        r'<div class="stage" aria-hidden="true">(.*?)</div>\s*<\w+ class="hud"', home, re.S
    )
    bird = re.search(r'class="brand" href="/">(<svg.*?</svg>)', home, re.S)
    if not stage or not bird:
        print(
            "web/index.html has no 3D scene or logo; run scripts/gen-site-data.py", file=sys.stderr
        )
        return 1
    page = (HERE / "index.html").read_text(encoding="utf-8")
    page = page.replace("<!-- stage -->", stage[1]).replace("<!-- bird -->", bird[1])
    (out / "index.html").write_text(page, encoding="utf-8")
    rows = re.search(
        r'<section class="feature-row".*</section>(?=<div class="runtime")', home, re.S
    )
    if not rows:
        print("web/index.html has no feature scenes; run scripts/gen-site-data.py", file=sys.stderr)
        return 1
    page = (HERE / "features.html").read_text(encoding="utf-8")
    page = page.replace("<!-- rows -->", rows[0]).replace("<!-- bird -->", bird[1])
    (out / "features.html").write_text(page, encoding="utf-8")
    for name in ("film.css", "film.js", "features.js"):
        shutil.copy(HERE / name, out / name)
    print(f"Ready in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
