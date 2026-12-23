"""The commands added in 0.8, through the real command line."""

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from youcisla_swarm import config
from youcisla_swarm.cli import cli
from youcisla_swarm.config import Config, MemoryConfig, ScopeConfig
from youcisla_swarm.indexer import build_index, invalidate_cache, write_index

ROOT = Path(__file__).resolve().parent.parent


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(invalidate_cache)
        self.root = Path(temp.name)
        write_index(build_index(ROOT / "skills"), self.root / "index.json")
        base = Config()
        self.cfg = dataclasses.replace(
            base,
            core=dataclasses.replace(
                base.core,
                default_llm="test/model",
                fallback_llms=[],
                index_path=str(self.root / "index.json"),
                skills_dir=str(ROOT / "skills"),
                spill_enabled=False,
            ),
            memory=MemoryConfig(enabled=True, min_confidence=0.4),
            scope=ScopeConfig(audit=True),
        )
        database = patch.object(config, "LOG_DB_PATH", self.root / "executions.db")
        database.start()
        self.addCleanup(database.stop)

    def run_cli(self, *args, code=0):
        path = self.root / "config.toml"
        self.cfg.save(path)
        result = CliRunner().invoke(cli, ["--config", str(path), *map(str, args)])
        self.assertEqual(result.exit_code, code, result.output + repr(result.exception))
        return result.output

    def test_information_commands(self):
        self.assertIn("claude-code", self.run_cli("hosts"))
        self.assertIn("Not tested", self.run_cli("hosts", "zed"))
        self.run_cli("hosts", "nothing", code=4)
        self.assertGreater(json.loads(self.run_cli("overhead", "--json"))["skills"], 30)
        self.assertIn("skills in use", self.run_cli("layers"))
        self.assertIn("planner.py", self.run_cli("repo-map", "planner", "--path", str(ROOT)))

    def test_memory_from_note_to_prompt(self):
        note = self.run_cli("memory", "add", "deploys need a tag", "--source", "team")
        self.assertIn("candidate", note)
        self.run_cli("memory", "approve", "1")
        self.assertIn("active", self.run_cli("memory", "list"))
        self.run_cli("memory", "outcome", "1", "success", "--event", "x")
        self.assertIn('"history"', self.run_cli("memory", "show", "1"))
        self.assertIn("1 entries", self.run_cli("audit", "verify"))
        self.assertIn("approved", self.run_cli("audit", "export"))
        self.assertIn("Deleted 1", self.run_cli("memory", "forget", "1"))
        self.run_cli("memory", "show", "1", code=4)

    def test_memory_from_session_file_to_skill_draft(self):
        session = self.root / "s.jsonl"
        said = {"role": "user", "content": "Always tag a release"}
        session.write_text(json.dumps({"type": "user", "message": said}), encoding="utf-8")
        self.assertIn("Nothing new", self.run_cli("memory", "propose"))
        self.assertIn("Nothing was stored", self.run_cli("memory", "propose", "--from", session))
        self.assertIn("No notes", self.run_cli("memory", "list"))
        self.run_cli("memory", "propose", "--from", session, "--save")
        self.assertIn("Nothing new", self.run_cli("memory", "propose", "--from", session))
        self.assertIn("Always tag", self.run_cli("memory", "summary", "--from", session))
        self.assertIn("Nothing was recorded", self.run_cli("memory", "summary"))
        self.run_cli("memory", "approve", "1")
        self.assertIn(
            "contradict", self.run_cli("memory", "add", "Never tag a release", "--source", "x")
        )
        self.run_cli("memory", "approve", "2", code=6)
        self.run_cli("memory", "approve", "2", "--replace", "1")
        self.assertIn("Undone: approve", self.run_cli("memory", "undo", "2"))
        self.assertIn("contradict", self.run_cli("memory", "check"))
        self.assertIn("rejected", self.run_cli("memory", "reject", "2"))
        self.run_cli("memory", "add", "Always tag each release", "--source", "x")
        self.assertIn("active", self.run_cli("memory", "merge", "1", "3"))
        self.assertIn("candidate", self.run_cli("memory", "edit", "1", "Tag every release"))
        self.run_cli("memory", "approve", "1")
        exported = self.root / "notes.json"
        self.run_cli("memory", "export", "--out", exported)
        self.run_cli("memory", "export", "--out", exported, code=5)
        self.assertIn("Added 0", self.run_cli("memory", "import", exported))
        draft = ("memory", "draft-skill", "tag-it", "--when", "releasing", "--out")
        self.assertIn("draft", self.run_cli(*draft, self.root / "drafts"))
        self.run_cli(*draft, ROOT / "skills", code=6)
        self.assertFalse((ROOT / "skills" / "tag-it").exists())
        self.assertIn("ok", self.run_cli("audit", "verify", "--json"))

    def test_a_workflow_from_file_to_trace(self):
        path = self.root / "job.json"
        path.write_text(
            json.dumps(
                {"version": 1, "name": "job", "steps": [{"id": "only", "prompt": "say hi"}]}
            ),
            encoding="utf-8",
        )
        self.assertEqual(json.loads(self.run_cli("workflow", "validate", str(path)))["calls"], 1)
        reply = ("hi there", 10, 0.01, {"prompt_tokens": 5, "completion_tokens": 5})
        with patch("youcisla_swarm.executor.complete", return_value=reply):
            self.assertIn("job: done", self.run_cli("workflow", "run", str(path)))
        run_id = json.loads(self.run_cli("workflow", "status", "--json"))[0]["id"]
        self.assertEqual(self.run_cli("workflow", "output", run_id, "only").strip(), "hi there")
        self.assertIn("step only", self.run_cli("trace", run_id))
        self.assertIn("model call", self.run_cli("trace", "1"))
        self.assertIn("Same stations", self.run_cli("trace", "1", "--compare", "1"))
        page = self.root / "run.html"
        self.run_cli("trace", "1", "--html", str(page))
        self.assertIn("<table>", page.read_text(encoding="utf-8"))
        self.assertEqual(self.run_cli("workflow", "cancel", run_id).strip(), "done")
        self.run_cli("workflow", "status", "nothing", code=4)
        path.write_text("{", encoding="utf-8")
        self.run_cli("workflow", "validate", str(path), code=6)

    def test_the_gate_uses_the_configured_scope(self):
        self.cfg = dataclasses.replace(self.cfg, scope=ScopeConfig(allowed_hosts=["example.com"]))
        output = self.run_cli(
            "gate", "--kind", "network", "--value", "curl https://example.org", code=1
        )
        self.assertIn("allowed_hosts", output)

    def test_plan_explains_and_composes(self):
        payload = {"results": [], "fallback_used": False}
        from youcisla_swarm.planner import rank_skills

        prompt = "design a REST API endpoint"
        index = build_index(ROOT / "skills")
        payload["results"] = [r.model_dump() for r in rank_skills(prompt, index, self.cfg.planner)]
        with patch("youcisla_swarm.cli._call_or_daemon", return_value=payload):
            output = self.run_cli("plan", prompt, "--explain", "--compose")
        self.assertIn("Advice:", output)
        self.assertIn("Load: api-design", output)
        self.assertIn("why: ", output)

    def test_a_draft_runs_and_its_answers_are_reused(self):
        path = self.root / "draft.json"
        self.assertIn("implementation", self.run_cli("workflow", "templates"))
        self.run_cli("workflow", "draft", "add a button to the page", "--output", str(path))
        self.run_cli("workflow", "draft", "add a button", "--output", str(path), code=5)
        reply = ("fine\nVERDICT: pass", 10, 0.01, {"prompt_tokens": 5, "completion_tokens": 5})
        with patch("youcisla_swarm.executor.complete", return_value=reply) as call:
            self.assertIn(": done", self.run_cli("workflow", "run", str(path)))
            run_id = json.loads(self.run_cli("workflow", "status", "--json"))[0]["id"]
            raw = json.loads(path.read_text(encoding="utf-8"))
            raw["steps"][2]["prompt"] = "Check it again."
            path.write_text(json.dumps(raw), encoding="utf-8")
            self.assertIn(
                "reusable  plan, work", self.run_cli("workflow", "changes", run_id, str(path))
            )
            self.run_cli("workflow", "run", str(path), "--reuse", run_id)
        self.assertEqual(call.call_count, 4)

    def test_strategy_shows_the_decision_without_a_call(self):
        output = self.run_cli("strategy", "show", "migrate the production users table")
        self.assertIn("plan_execute", output)
        self.assertIn("Not in use", output)
        self.assertIn("No adaptive runs", self.run_cli("strategy", "results"))

    def test_run_prints_the_questions_of_an_unclear_task(self):
        reply = {"requires_confirmation": True, "questions": ["Which file?"]}
        with patch("youcisla_swarm.cli._call_or_daemon", return_value=reply):
            output = self.run_cli("run", "fix it")
        self.assertIn("Which file?", output)
        self.assertIn("--force", output)

    def test_run_sends_approved_notes_as_context(self):
        self.run_cli("memory", "add", "deploys need a tag", "--source", "team")
        self.run_cli("memory", "approve", "1")
        with patch("youcisla_swarm.cli._call_or_daemon", side_effect=RuntimeError) as call:
            CliRunner().invoke(
                cli, ["--config", str(self.root / "config.toml"), "run", "how do deploys work"]
            )
        self.assertIn("deploys need a tag", call.call_args.args[3]["context"])


if __name__ == "__main__":
    unittest.main()
