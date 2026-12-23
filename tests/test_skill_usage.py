"""Counting skill use from session files, without showing what is in them."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from click.testing import CliRunner

from youcisla_swarm.cli import cli
from youcisla_swarm.skill_usage import usage


def call(number, name="Bash", model="model-a", **given):
    block = {"type": "tool_use", "id": f"call-{number}", "name": name, "input": given}
    return {
        "type": "assistant",
        "message": {"role": "assistant", "model": model, "content": [block]},
    }


LISTED = {
    "type": "attachment",
    "attachment": {"type": "skill_listing", "content": "- youcisla-swarm:anti-slop: Cut filler."},
}


class UsageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def session(self, name, *rows, folder="project"):
        path = self.root / folder / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def test_counts_per_model(self):
        steps = [call(n) for n in range(5)]
        used = call(9, "Skill", skill="youcisla-swarm:anti-slop")
        self.session("used", LISTED, *steps, used, used)  # the same call, stored twice
        self.session("unused", LISTED, *(call(n, model="model-b") for n in range(5)))
        report = usage(self.root)
        self.assertEqual(report["models"]["model-a"]["with_a_skill"], 1)
        self.assertEqual(report["models"]["model-a"]["skills_loaded"], 1)
        self.assertEqual(report["models"]["model-b"]["with_a_skill"], 0)
        self.assertEqual(report["skills"], {"anti-slop": 1})

    def test_leaves_out_sessions_that_say_nothing(self):
        steps = [call(n) for n in range(5)]
        self.session("no-plugin", *steps)
        self.session("small", LISTED, *steps[:2])
        os.utime(self.session("old", LISTED, *steps), (0, 0))
        self.session("agent", LISTED, *steps, folder="project/used/subagents")
        report = usage(self.root)
        self.assertEqual(report["models"], {})
        self.assertEqual(
            report["left_out"], {"without_the_plugin": 1, "too_small": 1, "unreadable": 0}
        )

    def test_shows_no_private_text(self):
        steps = [call(n, command="cat private-plan.txt") for n in range(5)]
        path = self.session(
            "one",
            LISTED,
            {"type": "user", "message": {"role": "user", "content": "private-question"}},
            *steps,
            call(8, "Skill", skill="private-skill"),
            folder="private-project",
        )
        with path.open("a", encoding="utf-8") as file:
            file.write('{"half a li')
        for extra in ([], ["--json"]):
            result = CliRunner().invoke(
                cli, ["skills", "usage", "--folder", str(self.root), *extra]
            )
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn("model-a", result.output)
            self.assertNotIn("private", result.output)


if __name__ == "__main__":
    unittest.main()
