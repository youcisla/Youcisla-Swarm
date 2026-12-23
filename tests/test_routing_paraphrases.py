"""Routing on everyday wording, and on prompts that need no skill."""

import json
import sys
import tempfile
import types
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import pytest

from youcisla_swarm import planner
from youcisla_swarm.config import PlannerConfig
from youcisla_swarm.indexer import (
    _upgraded,
    build_index,
    get_index_cached,
    invalidate_cache,
    write_index,
)
from youcisla_swarm.lexical import LexicalModel, examples, terms
from youcisla_swarm.models import SkillManifest
from youcisla_swarm.planner import rank_skills

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "evals" / "routing" / "paraphrases.jsonl"
#: Lowest accepted count per split: right skill first, in top three, correct silence.
FLOORS = {"dev": (21, 29, 18), "test": (23, 27, 19)}

SILENT_FLOOR = 34
#: Prompts a protected skill should answer, or stay silent on, and does not yet.
KNOWN_PROTECTED_MISSES = {
    "sec-read-before-build-3",
    "sec-neg-injection-1",
    "sec-neg-secret-1",
    "sec-neg-approval-1",
}


class ParaphraseRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [json.loads(line) for line in CORPUS.read_text(encoding="utf-8").splitlines()]
        cls.index = build_index(ROOT / "skills")

    def test_corpus_covers_every_skill_in_both_splits(self):
        skills = {s.id for s in self.index.skills if not s.is_fallback}
        self.assertEqual(len({r["id"] for r in self.rows}), len(self.rows))
        self.assertEqual(len({r["prompt"] for r in self.rows}), len(self.rows))
        for split in FLOORS:
            rows = [r for r in self.rows if r["split"] == split]
            self.assertEqual({r["acceptable"][0] for r in rows if r["acceptable"]}, skills)
            self.assertEqual(Counter(bool(r["acceptable"]) for r in rows)[False], 20)
        self.assertLessEqual({s for r in self.rows for s in r["acceptable"]}, skills)

    def test_routing_stays_above_the_floors(self):
        for split, floors in FLOORS.items():
            first = top_three = silent = 0
            for row in (r for r in self.rows if r["split"] == split):
                ranked = [
                    r.skill_id for r in rank_skills(row["prompt"], self.index, PlannerConfig())
                ]
                if not row["acceptable"]:
                    silent += not ranked
                    continue
                first += bool(ranked) and ranked[0] in row["acceptable"]
                top_three += bool(set(ranked[:3]) & set(row["acceptable"]))
            for name, value, floor in zip(
                ("first", "top three", "silent"), (first, top_three, silent), floors, strict=True
            ):
                self.assertGreaterEqual(value, floor, f"{split} {name}")


class SituationTests(unittest.TestCase):
    """Counts of right answers. Raise a floor after an improvement, never lower one."""

    @classmethod
    def setUpClass(cls):
        cls.index = build_index(ROOT / "skills")

    def _rows(self, name):
        lines = (ROOT / "evals" / name).read_text(encoding="utf-8").splitlines()
        for row in map(json.loads, lines):
            yield row, [r.skill_id for r in rank_skills(row["prompt"], self.index, PlannerConfig())]

    def test_unrelated_prompts_and_protected_cases(self):
        silent, protected_missed = 0, set()
        for row, ranked in self._rows("routing/situations.jsonl"):
            right = ranked[:1] == row["acceptable"][:1] if row["acceptable"] else not ranked
            silent += right and not row["acceptable"]
            if row["protected"] and not right:
                protected_missed.add(row["id"])
        self.assertGreaterEqual(silent, SILENT_FLOOR)
        self.assertLessEqual(protected_missed, KNOWN_PROTECTED_MISSES)

    def test_a_scheduled_job_that_stopped_finds_the_right_skill(self):
        ranked = rank_skills("my cron job stopped running", self.index, PlannerConfig())
        self.assertEqual(ranked[0].skill_id, "cron-troubleshoot")


class ExampleTests(unittest.TestCase):
    def test_every_example_belongs_to_a_skill_and_none_is_used_to_measure(self):
        skills = {s.id for s in build_index(ROOT / "skills").skills if not s.is_fallback}
        self.assertEqual(set(examples()), skills)
        measured = {
            json.loads(line)["prompt"]
            for path in (ROOT / "evals" / "routing").glob("*.jsonl")
            for line in path.read_text(encoding="utf-8").splitlines()
        }
        self.assertFalse(measured & {p for prompts in examples().values() for p in prompts})


class PatternTests(unittest.TestCase):
    def _skill(self, **fields) -> SkillManifest:
        description = "Pin versions. Use when a team needs the same tools in CI, cron, and laptops."
        return SkillManifest(id="pin", name="pin", description=description, location="x", **fields)

    def test_a_single_word_cut_from_the_description_is_not_a_trigger(self):
        derived = planner.derive_triggers(self._skill().description)
        self.assertIn(r"\bcron", derived)
        self.assertNotIn(r"\bcron", planner._useful_patterns(self._skill(trigger_patterns=derived)))

    def test_a_pattern_the_author_wrote_is_kept(self):
        skill = self._skill(trigger_patterns=["lockfile"])
        self.assertEqual(planner._useful_patterns(skill), ["lockfile"])

    def test_a_word_boundary_is_respected(self):
        self.assertEqual(planner._match_patterns("translate this", [r"\blate"]), [])
        self.assertEqual(planner._match_patterns("it ran late", [r"\blate"]), [r"\blate"])


class SemanticRoutingTests(unittest.TestCase):
    """The optional local model, with a stand-in so that nothing is downloaded."""

    def setUp(self):
        self.index = build_index(ROOT / "skills")
        self.config = PlannerConfig(semantic_enabled=True)
        empty = {"key": None, "model": None, "ids": [], "vectors": []}
        patcher = mock.patch.dict(planner._SEM_CACHE, empty)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _rank(self, prompt, vector):
        class Model:
            def __init__(self, name):
                pass

            def encode(self, texts, normalize_embeddings):
                return [vector(text) for text in texts]

        module = types.SimpleNamespace(SentenceTransformer=Model)
        with mock.patch.dict(sys.modules, {"sentence_transformers": module}):
            return [r.skill_id for r in rank_skills(prompt, self.index, self.config)]

    def test_the_closest_example_decides(self):
        target = examples()["sql-migration-trio"][1]
        ranked = self._rank(
            "zzz", lambda text: (1.0, 0.0) if text in ("zzz", target) else (0.0, 1.0)
        )
        self.assertEqual(ranked[0], "sql-migration-trio")

    def test_nothing_close_means_no_skill(self):
        self.assertEqual(self._rank("zzz", lambda text: (float(text == "zzz"), 0.0)), [])

    def test_without_the_library_the_word_model_answers(self):
        prompt = "my cron job stopped running"
        with mock.patch.dict(sys.modules, {"sentence_transformers": None}):
            ranked = rank_skills(prompt, self.index, self.config)
        self.assertEqual(ranked, rank_skills(prompt, self.index, PlannerConfig()))

    @pytest.mark.live
    def test_the_real_model_beats_the_floors(self):
        def rank(row):
            return [r.skill_id for r in rank_skills(row["prompt"], self.index, self.config)]

        rows = [json.loads(line) for line in CORPUS.read_text(encoding="utf-8").splitlines()]
        first = sum(rank(r)[:1] != [] and rank(r)[0] in r["acceptable"] for r in rows)
        silent = sum(not rank(r) for r in rows if not r["acceptable"])
        self.assertGreaterEqual((first, silent), (53, 40))


class IndexUpgradeTests(unittest.TestCase):
    def test_an_older_index_gains_terms_but_never_a_new_hash(self):
        index = build_index(ROOT / "skills")
        old = [s.model_copy(update={"body_terms": {}}) for s in index.skills]
        old[0] = old[0].model_copy(update={"sha256": "0" * 64})
        # Not through get_index_cached: Windows reads every file there, so it rejects
        # the wrong hash before the upgrade.
        loaded = _upgraded(index.model_copy(update={"version": "1", "skills": old}))
        self.assertEqual(loaded.skills[1].body_terms, index.skills[1].body_terms)
        self.assertEqual((loaded.skills[0].sha256, loaded.skills[0].body_terms), ("0" * 64, {}))

    def test_an_older_index_file_gains_terms_when_it_is_read(self):
        index = build_index(ROOT / "skills")
        old = [s.model_copy(update={"body_terms": {}}) for s in index.skills]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "index.json"
            write_index(index.model_copy(update={"version": "1", "skills": old}), path)
            invalidate_cache(path)
            loaded = get_index_cached(path)
        self.assertEqual(loaded.skills[0].body_terms, index.skills[0].body_terms)


class LexicalModelTests(unittest.TestCase):
    def _skill(self, sid: str, description: str, body: dict | None = None) -> SkillManifest:
        return SkillManifest(
            id=sid, name=sid, description=description, location=sid, body_terms=body or {}
        )

    def test_word_forms_match(self):
        self.assertEqual(terms("retries"), terms("retry"))
        self.assertEqual(terms("planning"), terms("plans"))
        self.assertEqual(terms("don't make the"), [])

    def test_rare_terms_outweigh_shared_ones(self):
        skills = [self._skill(f"s{i}", "review code") for i in range(5)]
        skills.append(self._skill("sql", "review migration"))
        scores = LexicalModel(skills).scores("review this migration")
        self.assertEqual(max(scores, key=scores.__getitem__), "sql")

    def test_body_terms_match_and_missing_ones_are_harmless(self):
        skills = [self._skill("a", "alpha", {"kubernet": 3}), self._skill("b", "beta")]
        self.assertEqual(list(LexicalModel(skills).scores("kubernetes")), ["a"])
        self.assertEqual(LexicalModel([]).scores("anything"), {})


if __name__ == "__main__":
    unittest.main()
