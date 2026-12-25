"""The encoding check repairs garbled characters and leaves correct text alone."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "fix_text_encoding", ROOT / "scripts" / "fix-text-encoding.py"
)
FIX = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(FIX)


@pytest.fixture(params=["with ftfy", "without ftfy"], autouse=True)
def _ftfy(request, monkeypatch):
    """A release installs ftfy, a contributor may not. Both must agree."""
    if request.param == "with ftfy":
        pytest.importorskip("ftfy")
    else:
        monkeypatch.setitem(sys.modules, "ftfy", None)


def test_garbled_text_is_repaired():
    garbled = "Caf\u00e9 \u2713\n".encode().decode("cp1252")
    assert FIX.repair(garbled) == "Caf\u00e9 \u2713\n"


def test_correct_text_is_left_alone():
    text = 'Show \u201cMade with\u201d\ncheck("&lt;script&gt;" in page)\r\n'
    assert FIX.repair(text) == text
