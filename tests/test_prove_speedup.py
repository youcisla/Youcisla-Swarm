"""The prove-the-speedup script only says "faster" when the runs show it."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "optional" / "prove-the-speedup" / "scripts" / "prove_speedup.py"

spec = importlib.util.spec_from_file_location("prove_speedup", SCRIPT)
prove = importlib.util.module_from_spec(spec)
sys.modules["prove_speedup"] = prove
spec.loader.exec_module(prove)

STEADY = [1.00, 1.01, 0.99, 1.00, 1.02, 0.98, 1.00, 1.01, 0.99, 1.00, 1.01]


def runs(seconds, output="same", peak=100, exit_code=0):
    return [prove.Run(value, exit_code, output, peak) for value in seconds]


def arms(new, old=None, control=None):
    return {
        "old": old or runs(STEADY),
        "new": new,
        "control": control or runs(STEADY[::-1]),
    }


def scaled(factor):
    return [value * factor for value in STEADY]


def test_a_clear_saving_is_faster():
    verdict = prove.judge(arms(runs(scaled(0.7))))
    assert verdict.status == prove.FASTER
    assert verdict.saved_percent == pytest.approx(30, abs=2)
    assert verdict.memory_change_percent == 0


def test_the_same_code_is_not_proven():
    verdict = prove.judge(arms(runs(STEADY)))
    assert verdict.status == prove.NOT_PROVEN
    assert "noise" in verdict.reason


def test_a_saving_smaller_than_the_noise_is_not_proven():
    noisy = [1.0, 1.4, 0.7, 1.3, 0.8, 1.0, 1.5, 0.7, 1.2, 0.9, 1.0]
    verdict = prove.judge(arms(runs(scaled(0.85)), control=runs(noisy)))
    assert verdict.status == prove.NOT_PROVEN
    assert "noise" in verdict.reason


def test_a_slower_version_is_named():
    verdict = prove.judge(arms(runs(scaled(1.5))))
    assert verdict.status == prove.NOT_PROVEN
    assert "slower" in verdict.reason


def test_a_saving_under_the_asked_gain_is_not_proven():
    verdict = prove.judge(arms(runs(scaled(0.7))), min_gain=50)
    assert verdict.status == prove.NOT_PROVEN
    assert "50%" in verdict.reason


def test_a_saving_too_small_to_notice_is_not_proven():
    tiny = {
        arm: runs([r.seconds / 1000 for r in rs]) for arm, rs in arms(runs(scaled(0.7))).items()
    }
    verdict = prove.judge(tiny)
    assert verdict.status == prove.NOT_PROVEN
    assert "0.8 ms" in verdict.reason


def test_extra_memory_blocks_a_faster_version():
    new = runs(scaled(0.5), peak=150)
    assert prove.judge(arms(new)).status == prove.NOT_PROVEN
    allowed = prove.judge(arms(new), max_memory=60)
    assert allowed.status == prove.FASTER
    assert allowed.memory_change_percent == 50


def test_missing_memory_is_reported_as_not_measured():
    verdict = prove.judge(arms(runs(scaled(0.5), peak=None)))
    assert verdict.memory_change_percent is None
    assert "not measured" in prove.report(verdict, [])


def test_a_different_output_is_rejected_however_fast():
    verdict = prove.judge(arms(runs(scaled(0.1), output="other")))
    assert verdict.status == prove.REJECTED


def test_one_different_output_is_enough_to_reject():
    new = runs(scaled(0.5)[:-1]) + runs([0.5], output="other")
    assert prove.judge(arms(new)).status == prove.REJECTED


def test_an_old_version_that_varies_cannot_be_compared():
    verdict = prove.judge(arms(runs(scaled(0.5)), control=runs(STEADY, output="other")))
    assert verdict.status == prove.CANNOT_COMPARE


def test_failures_come_before_everything_else():
    failed = runs([0.1], exit_code=3)
    assert prove.judge({"old": [], "new": failed, "control": []}).status == prove.REJECTED
    assert prove.judge({"old": failed, "new": [], "control": []}).status == prove.CANNOT_COMPARE


def test_the_range_needs_six_rounds():
    with pytest.raises(ValueError):
        prove.median_range([1, 2, 3, 4, 5])
    assert prove.median_range([3, 1, 2, 6, 5, 4]) == (1, 6)
    assert prove.median_range(list(range(1, 12))) == (2, 10)


# --- Real runs ---


@pytest.fixture
def copies(tmp_path):
    def write(old, new):
        for name, code in (("old", old), ("new", new)):
            (tmp_path / name).mkdir()
            (tmp_path / name / "bench.py").write_text(code, encoding="utf-8")
        return ["--old", str(tmp_path / "old"), "--new", str(tmp_path / "new"), "--runs", "6"]

    return write


COMMAND = ["--", sys.executable, "bench.py"]


def test_a_real_speedup_is_found(copies, capsys):
    options = copies("import time; time.sleep(0.6); print(1)", "print(1)")
    assert prove.main([*options, "--json", *COMMAND]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "faster"
    assert [len(result["runs"][arm]) for arm in prove.ARMS] == [6, 6, 6]


def test_memory_belongs_to_one_run_and_not_to_earlier_ones(copies):
    # Linux counts the memory of the process that starts a command as the
    # command's own, so this starts the script by itself and not from pytest.
    options = copies("data = b'x' * 200_000_000; print(1)", "print(1)")
    done = subprocess.run(
        [sys.executable, str(SCRIPT), *options, "--json", *COMMAND], capture_output=True, text=True
    )
    peaks = {
        arm: [run["peak_bytes"] for run in runs]
        for arm, runs in json.loads(done.stdout)["runs"].items()
    }
    assert min(peaks["old"] + peaks["control"]) - max(peaks["new"]) > 100_000_000


def test_result_files_are_compared_and_must_be_written(copies, capsys):
    write = "open('out.txt', 'w').write({!r})"
    options = copies(write.format("a"), write.format("b"))
    assert prove.main([*options, "--file", "out.txt", *COMMAND]) == 1
    assert "different output" in capsys.readouterr().out
    assert prove.main([*options, "--file", "missing.txt", *COMMAND]) == 2
    assert "did not write missing.txt" in capsys.readouterr().out


def test_a_varying_output_needs_an_ignore_that_the_report_shows(copies, capsys):
    varies = "import time; print('took', time.time_ns())"
    options = copies(varies, varies)
    assert prove.main([*options, *COMMAND]) == 2
    capsys.readouterr()
    assert prove.main([*options, "--ignore", r"took \d+", *COMMAND]) in (0, 1)
    assert "Ignored: output matching" in capsys.readouterr().out


def test_a_command_that_hangs_is_stopped(copies, capsys):
    options = copies("print(1)", "import time; time.sleep(60)")
    assert prove.main([*options, "--timeout", "3", *COMMAND]) == 1
    assert "no result within 3 seconds" in capsys.readouterr().out


def test_mistakes_that_would_time_the_wrong_code_are_refused(copies, tmp_path, capsys):
    options = copies("print(1)", "print(1)")
    into_old = str(tmp_path / "old" / "bench.py")
    same = ["--old", str(tmp_path / "old"), "--new", str(tmp_path / "old")]
    for argv in (
        [*options, "--", sys.executable, into_old],
        [*same, *COMMAND],
        [*options, "--runs", "3", *COMMAND],
        options,
        [*options, "--", "no-such-program-here"],
    ):
        with pytest.raises(SystemExit) as stopped:
            prove.main(argv)
        assert stopped.value.code == 2
    assert "both would run the same code" in capsys.readouterr().err
