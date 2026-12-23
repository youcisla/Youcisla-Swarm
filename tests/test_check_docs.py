"""README.md links to repository files by full address; the docs gate must still check them."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_docs", ROOT / "scripts" / "check-docs.py")
CHECK_DOCS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CHECK_DOCS)


def _problems(text: str) -> list[str]:
    problems: list[str] = []
    CHECK_DOCS.check_links(ROOT / "docs" / "testing.md", text, problems)
    return problems


def test_full_address_of_a_missing_file_is_a_broken_link():
    url = CHECK_DOCS.REPO_FILE_URL + "docs/no-such-page.md"
    assert _problems(f"[page]({url})") == ["docs/testing.md:1: broken link: docs/no-such-page.md"]


def test_full_address_resolves_from_the_repository_root():
    url = CHECK_DOCS.REPO_FILE_URL
    assert _problems(f"[a]({url}docs/safety.md#keys) [b]({url}LICENSE)") == []


def test_other_addresses_are_not_checked():
    assert _problems("[site](https://example.com/docs/no-such-page.md)") == []
