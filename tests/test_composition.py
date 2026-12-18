"""S3-03 deterministic skill composition tests."""

from __future__ import annotations

import unittest
from pathlib import Path

from agent_foundry.composition import (
    SkillCompositionSpec,
    compose_skills,
    spec_from_manifest,
)
from agent_foundry.indexer import build_index

ROOT = Path(__file__).resolve().parent.parent


def _spec(
    skill_id: str,
    *,
    requires: tuple[str, ...] = (),
    excludes: tuple[str, ...] = (),
    provides: tuple[str, ...] = (),
    cost: int = 10,
    after: tuple[str, ...] = (),
    protected: bool = False,
) -> SkillCompositionSpec:
    return SkillCompositionSpec(
        skill_id=skill_id,
        requires=requires,
        excludes=excludes,
        provides=provides,
        context_cost=cost,
        order_after=after,
        protected=protected,
    )


class CompositionTests(unittest.TestCase):
    def test_deterministic_topological_order_and_single_skill_fallback(self):
        specs = [
            _spec("deploy", requires=("build",)),
            _spec("build", requires=("lint",)),
            _spec("lint"),
        ]
        result = compose_skills(["deploy"], specs)
        self.assertTrue(result.complete)
        self.assertEqual(result.ordered_skills, ("lint", "build", "deploy"))
        self.assertEqual(result.total_context_cost, 30)
        self.assertEqual(result.diagnostics, ())
        single = compose_skills(["lint"], specs)
        self.assertEqual(single.ordered_skills, ("lint",))
        self.assertTrue(single.complete)
        # Independent skills preserve deterministic selection order.
        selected_order = compose_skills(["beta", "alpha"], [_spec("beta"), _spec("alpha")])
        self.assertEqual(selected_order.ordered_skills, ("beta", "alpha"))
        # order_after edge is respected when no dependency exists.
        ordered = compose_skills(
            ["first", "second"], [_spec("first", after=("second",)), _spec("second")]
        )
        self.assertEqual(ordered.ordered_skills, ("second", "first"))

    def test_unknown_skill_requirement_and_duplicate_request(self):
        specs = [_spec("alpha", requires=("missing",)), _spec("beta")]
        result = compose_skills(["alpha", "beta", "beta", "ghost"], specs)
        self.assertFalse(result.complete)
        codes = [item.code for item in result.diagnostics]
        self.assertIn("UNKNOWN_SKILL", codes)
        self.assertIn("UNKNOWN_REQUIREMENT", codes)
        self.assertIn("DUPLICATE_REQUEST", codes)
        self.assertEqual(result.ordered_skills, ("beta",))
        self.assertIn("alpha", result.dropped)
        self.assertIn("ghost", result.dropped)

    def test_cycle_detection_is_deterministic(self):
        specs = [
            _spec("alpha", requires=("beta",)),
            _spec("beta", requires=("gamma",)),
            _spec("gamma", requires=("alpha",)),
            _spec("standalone"),
        ]
        result = compose_skills(["alpha", "standalone"], specs)
        self.assertFalse(result.complete)
        cycle = next(item for item in result.diagnostics if item.code == "CYCLIC_DEPENDENCY")
        self.assertTrue(cycle.related)
        self.assertIn("alpha", cycle.related)
        self.assertEqual(result.ordered_skills, ("standalone",))
        self.assertEqual(result.ordered_skills, ("standalone",))

    def test_exclusion_conflict_keeps_protected_or_earlier_skill(self):
        specs = [
            _spec("regular", excludes=("policy-guard",)),
            _spec("policy-guard", protected=True),
        ]
        result = compose_skills(["regular", "policy-guard"], specs)
        self.assertFalse(result.complete)
        self.assertEqual(result.ordered_skills, ("policy-guard",))
        self.assertIn("regular", result.dropped)
        conflict = next(item for item in result.diagnostics if item.code == "EXCLUSION_CONFLICT")
        self.assertEqual(conflict.skill_id, "regular")
        ordered = compose_skills(
            ["first", "second"],
            [_spec("first", excludes=("second",)), _spec("second")],
        )
        self.assertEqual(ordered.ordered_skills, ("first",))

    def test_duplicate_capability_keeps_protected_or_higher_priority(self):
        specs = [
            _spec("one", provides=("api-review",)),
            _spec("two", provides=("api-review",)),
            _spec("policy-two", provides=("api-review",), protected=True),
        ]
        result = compose_skills(["one", "two", "policy-two"], specs)
        self.assertFalse(result.complete)
        self.assertEqual(result.ordered_skills, ("policy-two",))
        self.assertTrue(any(item.code == "DUPLICATE_CAPABILITY" for item in result.diagnostics))
        regular = compose_skills(
            ["one", "two"],
            [
                _spec("one", provides=("api-review",)),
                _spec("two", provides=("api-review",)),
            ],
        )
        self.assertEqual(regular.ordered_skills, ("one",))

    def test_budget_and_max_skills_drop_non_protected_deterministically(self):
        specs = [
            _spec("first", cost=50),
            _spec("second", cost=50),
            _spec("policy-core", cost=30, protected=True),
        ]
        budget = compose_skills(["first", "second", "policy-core"], specs, budget=90)
        self.assertFalse(budget.complete)
        self.assertEqual(budget.ordered_skills, ("policy-core", "first"))
        self.assertLessEqual(budget.total_context_cost, 90)
        self.assertIn("second", budget.dropped)
        self.assertTrue(any(item.code == "BUDGET_DROP" for item in budget.diagnostics))
        exhausted = compose_skills(["first", "policy-core"], specs, budget=20)
        self.assertFalse(exhausted.complete)
        self.assertEqual(exhausted.ordered_skills, ())
        self.assertTrue(any(item.code == "BUDGET_EXHAUSTED" for item in exhausted.diagnostics))
        limited = compose_skills(["first", "second", "policy-core"], specs, max_skills=2)
        self.assertFalse(limited.complete)
        self.assertEqual(limited.ordered_skills, ("policy-core", "first"))
        self.assertEqual(len(limited.ordered_skills), 2)
        self.assertTrue(any(item.code == "MAX_SKILLS_DROP" for item in limited.diagnostics))
        with self.assertRaises(ValueError):
            compose_skills(["first"], specs, budget=-1)
        with self.assertRaises(ValueError):
            compose_skills(["first"], specs, max_skills=-1)

    def test_dropped_prerequisite_cascades_to_dependents(self):
        budget = compose_skills(
            ["app"],
            [
                _spec("app", requires=("lib",), cost=10),
                _spec("lib", cost=100),
            ],
            budget=50,
        )
        self.assertFalse(budget.complete)
        self.assertEqual(budget.ordered_skills, ())
        self.assertTrue(any(item.code == "PREREQUISITE_DROPPED" for item in budget.diagnostics))
        excluded = compose_skills(
            ["rival", "app"],
            [
                _spec("rival", excludes=("lib",)),
                _spec("app", requires=("lib",)),
                _spec("lib"),
            ],
        )
        self.assertEqual(excluded.ordered_skills, ("rival",))
        self.assertFalse(excluded.complete)
        self.assertIn("lib", excluded.dropped)
        self.assertIn("app", excluded.dropped)
        self.assertTrue(any(item.code == "PREREQUISITE_DROPPED" for item in excluded.diagnostics))
        duplicate = compose_skills(
            ["other", "app"],
            [
                _spec("other", provides=("cap",)),
                _spec("app", requires=("lib",)),
                _spec("lib", provides=("cap",)),
            ],
        )
        self.assertEqual(duplicate.ordered_skills, ("other",))
        self.assertFalse(duplicate.complete)
        self.assertIn("lib", duplicate.dropped)
        self.assertIn("app", duplicate.dropped)

    def test_protected_prerequisite_unsatisfied_fails_closed(self):
        result = compose_skills(
            ["app", "rival"],
            [
                _spec("app", requires=("lib",), protected=True),
                _spec("lib"),
                _spec("rival", excludes=("lib",)),
            ],
        )
        self.assertEqual(result.ordered_skills, ())
        self.assertFalse(result.complete)

    def test_spec_from_real_catalog_manifest(self):
        index = build_index(ROOT / "skills")
        by_id = {skill.id: skill for skill in index.skills}
        spec = spec_from_manifest(by_id["anti-slop"])
        self.assertEqual(spec.skill_id, "anti-slop")
        self.assertFalse(spec.protected)
        self.assertGreater(spec.context_cost, 0)
        result = compose_skills(["anti-slop"], [spec])
        self.assertTrue(result.complete)
        self.assertEqual(result.ordered_skills, ("anti-slop",))
        policy_spec = spec_from_manifest(by_id["anti-slop"], extra={"protected": True})
        self.assertTrue(policy_spec.protected)


if __name__ == "__main__":
    unittest.main()
