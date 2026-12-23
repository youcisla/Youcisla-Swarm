"""Routing on everyday wording, and on prompts that need no skill."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from agent_foundry.config import PlannerConfig
from agent_foundry.indexer import (
    build_index,
    get_index_cached,
    invalidate_cache,
    write_index,
)
from agent_foundry.lexical import LexicalModel, terms
from agent_foundry.models import SkillManifest
from agent_foundry.planner import rank_skills

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "evals" / "routing" / "paraphrases.jsonl"
#: Lowest accepted count per split: right skill first, in top three, correct silence.
FLOORS = {"dev": (13, 20, 17), "test": (16, 18, 16)}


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


class IndexUpgradeTests(unittest.TestCase):
    def test_an_older_index_gains_terms_but_never_a_new_hash(self):
        index = build_index(ROOT / "skills")
        old = [s.model_copy(update={"body_terms": {}}) for s in index.skills]
        old[0] = old[0].model_copy(update={"sha256": "0" * 64})
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "index.json"
            write_index(index.model_copy(update={"version": "1", "skills": old}), path)
            invalidate_cache(path)
            loaded = get_index_cached(path)
        self.assertEqual(loaded.skills[1].body_terms, index.skills[1].body_terms)
        self.assertEqual((loaded.skills[0].sha256, loaded.skills[0].body_terms), ("0" * 64, {}))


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
