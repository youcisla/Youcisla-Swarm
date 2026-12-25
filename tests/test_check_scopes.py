"""A larger run of scripts/check.py must hold the fast gates too, as the docs promise."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_gates", ROOT / "scripts" / "check.py")
CHECK = importlib.util.module_from_spec(_spec)
sys.modules["check_gates"] = CHECK
_spec.loader.exec_module(CHECK)


def _names(scope: str) -> set[str]:
    return {gate.name for gate in CHECK.build_gates() if scope in gate.scopes}


def test_larger_runs_hold_every_fast_gate():
    fast = _names(CHECK.FAST)
    assert fast
    assert fast <= _names(CHECK.ALL)
    assert fast | {"pytest"} == _names(CHECK.CONTRIBUTOR)
