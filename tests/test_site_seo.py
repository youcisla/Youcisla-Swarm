"""What the site tells search engines must match the repository."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


seo = _load("site_seo", "scripts/site_seo.py")


def _guide(version: str, target: str = "codex") -> str:
    facts = seo.guide_facts(ROOT / "docs" / "harness-compatibility.md")
    return seo.guide_main(
        next(g for g in seo.GUIDES if g["target"] == target),
        facts[target],
        skills=[{"id": i, "description": "Text."} for i in seo.STARTERS],
        plugin="/plugin",
        code=lambda text, ident: f"<pre>{text}</pre>",
        inline=str,
        first_sentence=str,
        version=version,
    )


def test_long_descriptions_end_at_a_sentence_or_a_word():
    first = "One sentence that is long enough to stand alone on a page that lists results."
    assert seo.meta_description(first + " " + "word " * 40) == first
    cut = seo.meta_description("word " * 60)
    assert len(cut) <= seo.DESCRIPTION_MAX and cut.endswith("word…")


def test_guides_claim_a_loading_check_only_where_one_was_made():
    facts = seo.guide_facts(ROOT / "docs" / "harness-compatibility.md")
    assert facts["cursor"]["proof"] == ""
    assert "listed all 41" in facts["codex"]["proof"]
    assert "We have not yet checked inside Cursor" in _guide("0.8.0", "cursor")


def test_guides_name_uninstall_only_once_it_is_released():
    assert "--uninstall" not in _guide("0.8.0")
    assert "--uninstall" in _guide("0.8.1")


def test_guide_targets_exist_in_the_installer():
    installer = (ROOT / "scripts" / "install.js").read_text(encoding="utf-8")
    for guide in seo.GUIDES:
        assert re.search(rf"^  '?{guide['target']}'?: \{{", installer, re.M), guide["target"]


def test_no_invented_rating():
    nodes = seo.home_nodes("https://x", description="d", repo_url="r", npm_url="n", version="1")
    assert not re.search(r"\brating|Rating|\"review\"", json.dumps(nodes))


def test_mcp_registry_description_fits():
    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    assert len(server["description"]) <= 100


def test_the_described_film_is_on_the_home_page():
    nodes = seo.home_nodes("", description="d", repo_url="r", npm_url="n", version="1")
    film = next(node for node in nodes if node["@type"] == "VideoObject")
    home = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="film"' in home
    for key in ("contentUrl", "thumbnailUrl"):
        assert (ROOT / "web" / film[key].lstrip("/")).is_file()


def test_only_main_is_deployed():
    """Branch previews used up Vercel's daily limit and blocked the live site.

    ``*`` would miss branches with a slash, so the pattern has to be ``**``.
    """
    config = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert config["git"]["deploymentEnabled"] == {"**": False, "main": True}


def test_google_can_check_who_owns_the_site():
    """Search Console drops the site when the tag goes, so only the home page has it, once."""
    tag = f'<meta name="google-site-verification" content="{seo.GOOGLE_VERIFICATION}">'
    head = (ROOT / "web" / "index.html").read_text(encoding="utf-8").split("</head>")[0]
    assert head.count(tag) == 1
    assert "google-site-verification" not in (ROOT / "web" / "catalog.html").read_text("utf-8")
