"""Effects, prerequisites, maturity, exclusions, similar skills and earlier versions."""

import dataclasses
import json
import multiprocessing
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from youcisla_swarm import skill_facts, skill_versions
from youcisla_swarm.cli import cli
from youcisla_swarm.composition import compose, problems
from youcisla_swarm.config import Config, LayersConfig, PlannerConfig
from youcisla_swarm.indexer import build_index, invalidate_cache, read_index, write_index
from youcisla_swarm.layers import load_index
from youcisla_swarm.models import SkillManifest
from youcisla_swarm.planner import rank_skills
from youcisla_swarm.similarity import oversized, similar

ROOT = Path(__file__).resolve().parent.parent


def write_skill(root: Path, name: str, description: str, extra: str = "", body: str = "Body."):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(
        f'---\nname: {name}\ndescription: "{description}"\n{extra}---\n\n# {name}\n\n{body}\n',
        encoding="utf-8",
    )
    return folder


class _Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(invalidate_cache)
        self.root = Path(temp.name)
        self.skills = self.root / "skills"

    def _ranked(self, prompt):
        index = build_index(self.skills)
        return index, rank_skills(prompt, index, PlannerConfig())

    def _ids(self, prompt):
        return [result.skill_id for result in self._ranked(prompt)[1]]


class ExclusionTests(_Folder):
    def test_a_phrase_rules_a_skill_out_unless_it_is_named(self):
        write_skill(
            self.skills, "recall", "Use when an agent needs memory.", "avoid_when: [memory leak]\n"
        )
        self.assertEqual(self._ids("give the agent memory"), ["recall"])
        self.assertEqual(self._ids("the agent has memory leaks"), [])
        self.assertEqual(self._ids("use recall on this memory leak"), ["recall"])
        index, ranked = self._ranked("the agent has memory leaks")
        chosen = compose("the agent has memory leaks", index, ranked)
        self.assertEqual(chosen["skipped"], {"recall": "not meant for 'memory leak'"})

    def test_a_skill_can_need_a_combination(self):
        write_skill(
            self.skills,
            "migrate",
            "Use when writing a migration.",
            "only_with: [migration + sql, schema change]\n",
        )
        self.assertEqual(self._ids("write the bird migration report"), [])
        self.assertEqual(self._ids("write a migration in SQL"), ["migrate"])

    def test_words_of_a_phrase_must_stand_together(self):
        self.assertTrue(skill_facts.phrase_matches("memory leak", "Fix the memory leaks!"))
        self.assertFalse(skill_facts.phrase_matches("memory leak", "a leak in memory"))
        self.assertFalse(skill_facts.phrase_matches("art", "start here"))
        self.assertFalse(skill_facts.phrase_matches("!", "anything!"))

    def test_deprecated_and_draft_skills_give_way(self):
        write_skill(self.skills, "invoice", "Use when writing an invoice.")
        write_skill(
            self.skills,
            "bill",
            "Use when writing an invoice.",
            "status: deprecated\nreplaced_by: invoice\n",
        )
        write_skill(self.skills, "idea", "Use when writing an invoice.", "status: draft\n")
        self.assertEqual(self._ids("write an invoice"), ["invoice"])
        self.assertIn("bill", self._ids("use the bill skill to write an invoice"))

    def test_a_deprecated_skill_without_its_replacement_still_works(self):
        write_skill(
            self.skills,
            "bill",
            "Use when writing an invoice.",
            "status: deprecated\nreplaced_by: gone\n",
        )
        self.assertEqual(self._ids("write an invoice"), ["bill"])
        self.assertEqual(
            problems(build_index(self.skills)), ["bill: replaced by unknown skill 'gone'"]
        )

    def test_shipped_exclusions_stop_other_meanings_only(self):
        index = build_index(ROOT / "skills")
        path = ROOT / "evals" / "routing" / "exclusions.jsonl"
        for row in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
            with self.subTest(row["prompt"]):
                out = skill_facts.left_out(row["prompt"], index.skills)
                self.assertEqual(row["skill"] in out, row["excluded"])


class DeclarationTests(_Folder):
    def test_every_shipped_skill_declares_its_effects(self):
        for skill in build_index(ROOT / "skills").skills:
            if not skill.is_fallback:
                self.assertTrue(skill.effects, skill.id)

    def test_prerequisites(self):
        with patch.dict(os.environ, {"SWARM_TEST_SET": "1"}):
            for entry, state in (
                ("env:SWARM_TEST_SET", "met"),
                ("env:SWARM_TEST_UNSET", "missing"),
                ("command:no-such-program-here", "missing"),
                ("os:linux|macos|windows", "met"),
                ("runtime:0.1", "met"),
                ("runtime:999.0", "missing"),
                ("mcp:browser", "unknown"),
                ("a paid account", "unknown"),
            ):
                self.assertEqual(skill_facts.check_prerequisite(entry), state, entry)

    def test_compose_reports_effects_and_skips_what_cannot_work_here(self):
        write_skill(
            self.skills, "invoice", "Use when writing an invoice.", "effects: [run, read]\n"
        )
        index, ranked = self._ranked("write an invoice")
        self.assertEqual(compose("write an invoice", index, ranked)["effects"], ["read", "run"])
        write_skill(
            self.skills,
            "invoice",
            "Use when writing an invoice.",
            "prerequisites: [runtime:999]\n",
        )
        index, ranked = self._ranked("write an invoice")
        chosen = compose("write an invoice", index, ranked)
        self.assertEqual(chosen["skills"], [])
        self.assertIn("runtime:999", chosen["skipped"]["invoice"])

    def test_an_older_index_gains_the_declarations(self):
        write_skill(self.skills, "a", "Use when a.", "effects: [read]\navoid_when: [b c]\n")
        index = build_index(self.skills)
        old = [s.model_copy(update={"effects": [], "avoid_when": []}) for s in index.skills]
        path = self.root / "index.json"
        write_index(index.model_copy(update={"version": "3", "skills": old}), path)
        cfg = dataclasses.replace(Config().core, index_path=str(path))
        loaded = load_index(dataclasses.replace(Config(), core=cfg))
        self.assertEqual(
            (loaded.skills[0].effects, loaded.skills[0].avoid_when), (["read"], ["b c"])
        )


class MaturityTests(_Folder):
    def test_a_level_belongs_to_one_exact_text(self):
        skill = next(s for s in build_index(ROOT / "skills").skills if s.id == "verify-first")
        self.assertEqual(skill_facts.maturity(skill), "core")
        edited = skill.model_copy(update={"sha256": "0" * 64})
        self.assertEqual(skill_facts.maturity(edited), "experimental")
        retired = skill.model_copy(update={"status": "deprecated"})
        self.assertEqual(skill_facts.maturity(retired), "deprecated")

    def test_only_a_won_run_with_a_real_model_verifies_a_skill(self):
        from tests.test_skill_evidence import EVIDENCE

        won = {"verdict": "skill_better", "provider_stub": False}
        level = EVIDENCE.compute_maturity
        self.assertEqual(level(3, "optional", won), "verified")
        self.assertEqual(level(3, "core", {**won, "verdict": "skill_worse"}), "core")
        self.assertEqual(level(3, "optional", {**won, "provider_stub": True}), "experimental")
        self.assertEqual(level(1, "core", None), "experimental")


class QualifiedNameTests(_Folder):
    def test_a_name_can_insist_on_its_layer(self):
        write_skill(self.skills, "a", "Use when a.")
        write_skill(self.root / "mine", "a", "Use when a, my way.")
        path = self.root / "index.json"
        write_index(build_index(self.skills), path)
        cfg = dataclasses.replace(
            Config(),
            core=dataclasses.replace(Config().core, index_path=str(path)),
            layers=LayersConfig(user_skills_dir=str(self.root / "mine")),
        )
        index = load_index(cfg)
        self.assertEqual(skill_facts.qualified_id(skill_facts.find(index, "a")), "user:a")
        self.assertEqual(skill_facts.find(index, "user:a").layer, "user")
        for name in ("installed:a", "b", "generic-reasoning"):
            with self.assertRaises(LookupError):
                skill_facts.find(index, name)


class SimilarityTests(unittest.TestCase):
    def _skill(self, sid, description, body, **fields):
        return SkillManifest(
            id=sid, name=sid, description=description, location=sid, body_terms=body, **fields
        )

    def test_twins_are_reported_and_strangers_are_not(self):
        body = {"ledger": 3, "total": 2}
        skills = [
            self._skill("one", "Reconcile the bank ledger", body),
            self._skill("two", "Reconcile a bank ledger", body),
            self._skill("three", "Draw a flower", {"petal": 4}),
            self._skill("four", "Bake bread", {"oven": 2}),
        ]
        pairs = similar(skills)
        self.assertEqual([pair["skills"] for pair in pairs], [["one", "two"]])
        self.assertIn("merge", pairs[0]["advice"])
        apart = [s.model_copy(update={"conflicts": ["two"]}) for s in skills[:1]] + skills[1:]
        self.assertEqual(similar(apart), [])

    def test_a_long_body_is_reported(self):
        rows = oversized([self._skill("big", "Big", {"word": 5000}), self._skill("s", "S", {})])
        self.assertEqual([row["skill"] for row in rows], ["big"])


class VersionTests(_Folder):
    def setUp(self):
        super().setUp()
        self.folder = write_skill(self.skills, "a", "Use when a.", "version: 1.0.0\n", "First.")
        (self.folder / "references").mkdir()
        (self.folder / "references" / "more.md").write_text("one", encoding="utf-8")
        self.config = self.root / "config.toml"
        self.config.write_text(
            f"[core]\nskills_dir = '{self.skills.as_posix()}'\n"
            f"index_path = '{(self.root / 'index.json').as_posix()}'\n",
            encoding="utf-8",
        )
        self.store = skill_versions.store_for(self.root / "index.json")

    def _run(self, *args, code=0):
        result = CliRunner().invoke(cli, ["--config", str(self.config), *args])
        self.assertEqual(result.exit_code == 0, code == 0, result.output)
        return result.output

    def _update(self):
        self._run("index")
        write_skill(self.skills, "a", "Use when a.", "version: 2.0.0\n", "Second.")
        (self.folder / "references" / "more.md").write_text("two", encoding="utf-8")
        self._run("index")

    def test_an_update_can_be_undone_and_redone(self):
        self._update()
        self._run("skills", "restore", "a")
        self.assertIn("First.", (self.folder / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual((self.folder / "references/more.md").read_text(encoding="utf-8"), "one")
        self.assertEqual(read_index(self.root / "index.json").skills[0].version, "1.0.0")
        rows = json.loads(self._run("skills", "versions", "a", "--json"))
        self.assertEqual(
            [(r["declared"], r["current"]) for r in rows], [("1.0.0", True), ("2.0.0", False)]
        )
        self._run("skills", "restore", "a")
        self.assertIn("Second.", (self.folder / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in self.skills.iterdir()], ["a"])

    def test_edits_that_were_never_indexed_survive_a_restore(self):
        self._update()
        write_skill(self.skills, "a", "Use when a.", body="Unsaved.")
        self._run("skills", "restore", "a")
        kept = [p.read_text(encoding="utf-8") for p in self.store.glob("a/*/SKILL.md")]
        self.assertTrue(any("Unsaved." in text for text in kept))

    def test_a_changed_copy_or_nothing_to_restore_is_refused(self):
        self._run("index")
        self.assertIn("no single match", self._run("skills", "restore", "a", code=1))
        self._update()
        for path in self.store.glob("a/*/SKILL.md"):
            path.write_text("changed", encoding="utf-8")
        self.assertIn("damaged", self._run("skills", "restore", "a", code=1))
        self.assertIn("Second.", (self.folder / "SKILL.md").read_text(encoding="utf-8"))

    def test_a_linked_skill_is_left_alone(self):
        self._update()
        outside = self.root / "checkout"
        shutil.move(self.folder, outside)
        try:
            self.folder.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("links are not available")
        self.assertIn("is a link", self._run("skills", "restore", "a", code=1))

    def test_only_the_newest_copies_stay(self):
        for number in range(4):
            write_skill(self.skills, "a", "Use when a.", body=f"Text {number}.")
            skill_versions.save(self.store, "a", self.folder, keep=2)
        kept = [p.read_text(encoding="utf-8")[-8:-1] for p in self.store.glob("a/*/SKILL.md")]
        self.assertEqual(sorted(kept), ["Text 2.", "Text 3."])

    def test_the_other_commands_answer(self):
        write_skill(
            self.skills, "b", "Use when b.", "effects: [run]\nprerequisites: [env:NOPE_X]\n"
        )
        self._run("index")
        self.assertIn("1 of 2 skills", self._run("skills", "list", "--effect", "run"))
        self.assertIn("experimental", self._run("skills", "show", "b"))
        self.assertIn("b needs env:NOPE_X", self._run("skills", "check"))
        self.assertIn("compares words", self._run("skills", "similar"))
        self.assertIn("no skill is called", self._run("skills", "show", "zzz", code=1))
        write_skill(self.skills, "b", "Use when b.", "requires: [gone]\n")
        self._run("index")
        self.assertIn("unknown skill 'gone'", self._run("skills", "check", code=1))


def _write_many(skills: str, target: str) -> None:
    index = build_index(Path(skills))
    for _ in range(15):
        write_index(index, Path(target))


class ConcurrentIndexTests(_Folder):
    def test_several_writers_never_leave_a_broken_index(self):
        for number in range(20):
            write_skill(self.skills, f"s{number}", f"Use when {number}.")
        target = self.root / "index.json"
        write_index(build_index(self.skills), target)
        context = multiprocessing.get_context("spawn")
        writers = [
            context.Process(target=_write_many, args=(str(self.skills), str(target)))
            for _ in range(4)
        ]
        for writer in writers:
            writer.start()
        while any(writer.is_alive() for writer in writers):
            found = read_index(target)
            if os.name != "nt":  # Windows may refuse a read during the swap
                self.assertIsNotNone(found)
        self.assertEqual([writer.exitcode for writer in writers], [0] * 4)
        self.assertEqual([p.name for p in self.root.glob("index.json*")], ["index.json"])


if __name__ == "__main__":
    unittest.main()
